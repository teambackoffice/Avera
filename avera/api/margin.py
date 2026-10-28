import json

import frappe
from frappe import _
from frappe.utils import bold, cint, flt


def sync_margin_pricing_rule(doc, method=None):
    """Keep one selling Pricing Rule per Item in step with its Margin Percentage."""
    margin = flt(doc.get("custom_margin_percentage"))
    rule_name = doc.get("custom_margin_pricing_rule")
    if rule_name and not frappe.db.exists("Pricing Rule", rule_name):
        rule_name = None

    if not rule_name and not margin:
        return

    rule = frappe.get_doc("Pricing Rule", rule_name) if rule_name else frappe.new_doc("Pricing Rule")
    if not margin:
        # margin removed: stop applying the rule but keep it for reference
        if not rule.disable:
            rule.disable = 1
            rule.save(ignore_permissions=True)
        return

    company = frappe.defaults.get_defaults().get("company") or frappe.db.get_value("Company", {}, "name")
    rule.update(
        {
            "title": _("Margin - {0}").format(doc.name),
            "disable": 0,
            "apply_on": "Item Code",
            "price_or_product_discount": "Price",
            "selling": 1,
            "buying": 0,
            "company": company,
            "currency": frappe.get_cached_value("Company", company, "default_currency"),
            "rate_or_discount": "Discount Percentage",
            "margin_type": "Percentage",
            "margin_rate_or_amount": margin,
        }
    )
    rule.set("items", [{"item_code": doc.name}])
    rule.save(ignore_permissions=True)

    if rule.name != doc.get("custom_margin_pricing_rule"):
        doc.db_set("custom_margin_pricing_rule", rule.name, update_modified=False)


def delete_margin_pricing_rule(doc, method=None):
    # the rule links to the Item, so remove it before the Item is deleted
    rule_name = doc.get("custom_margin_pricing_rule")
    if rule_name and frappe.db.exists("Pricing Rule", rule_name):
        frappe.delete_doc("Pricing Rule", rule_name, ignore_permissions=True)


def keep_manual_rate_above_margin(doc, typed_rates):
    """A row priced above its margin price keeps the typed rate.

    On save ERPNext re-applies every Pricing Rule on the row and resets the rate, so the Item's margin
    rule would force it back to exactly Price List Rate + margin. For rows whose typed rate (taken
    before ERPNext ran, see avera.overrides.selling_margin) is higher, detach only that rule and put the
    typed rate back; lower rates are still rejected by validate_selling_margin.
    """
    from erpnext.accounts.doctype.pricing_rule.utils import get_applied_pricing_rules

    if cint(doc.get("is_return")) or cint(doc.get("ignore_pricing_rule")):
        return

    item_codes = {row.item_code for row in doc.get("items") if row.item_code and row.get("pricing_rules")}
    if not item_codes:
        return

    margin_rules = {
        d.custom_margin_pricing_rule: d
        for d in frappe.get_all(
            "Item",
            filters={"name": ("in", list(item_codes)), "custom_margin_pricing_rule": ("is", "set")},
            fields=["name", "custom_margin_percentage", "custom_margin_pricing_rule"],
        )
    }

    for row in doc.get("items"):
        rules = get_applied_pricing_rules(row.get("pricing_rules"))
        margin_rule = next((r for r in rules if r in margin_rules and margin_rules[r].name == row.item_code), None)
        typed_rate = flt(typed_rates.get(id(row)))
        if not margin_rule or not flt(row.price_list_rate) or not typed_rate:
            continue

        precision = row.precision("rate")
        margin_rate = flt(
            flt(row.price_list_rate) * (1 + flt(margin_rules[margin_rule].custom_margin_percentage) / 100), precision
        )
        if flt(typed_rate, precision) <= margin_rate:
            continue

        rules.remove(margin_rule)
        row.pricing_rules = json.dumps(rules, indent=1) if rules else ""
        row.update(
            {
                "rate": typed_rate,
                "margin_type": "Amount",
                "margin_rate_or_amount": flt(typed_rate - flt(row.price_list_rate), row.precision("margin_rate_or_amount")),
                "rate_with_margin": typed_rate,
                "discount_percentage": 0,
                "discount_amount": 0,
            }
        )


def validate_selling_margin(doc, method=None):
    """Selling rate must not be below Price List Rate plus the Item's Margin Percentage."""
    if cint(doc.get("is_return")) or doc.get("custom_warranty_claim"):
        # returns and free warranty replacements carry no selling price
        return

    item_codes = {row.item_code for row in doc.get("items") if row.item_code}
    if not item_codes:
        return

    margins = dict(
        frappe.get_all(
            "Item",
            filters={"name": ("in", list(item_codes)), "custom_margin_percentage": (">", 0)},
            fields=["name", "custom_margin_percentage"],
            as_list=True,
        )
    )

    for row in doc.get("items"):
        margin = margins.get(row.item_code)
        if not margin or row.get("is_free_item") or not flt(row.price_list_rate):
            continue

        precision = row.precision("rate")
        minimum_rate = flt(flt(row.price_list_rate) * (1 + flt(margin) / 100), precision)
        if flt(row.rate, precision) < minimum_rate:
            frappe.throw(
                _(
                    "Row #{0}: Rate {1} for Item {2} is below its margin price {3} (Price List Rate {4} + {5}% margin)."
                ).format(
                    row.idx,
                    bold(frappe.format_value(row.rate, {"fieldtype": "Currency", "options": doc.currency})),
                    bold(row.item_code),
                    bold(frappe.format_value(minimum_rate, {"fieldtype": "Currency", "options": doc.currency})),
                    frappe.format_value(row.price_list_rate, {"fieldtype": "Currency", "options": doc.currency}),
                    flt(margin),
                ),
                title=_("Margin Not Met"),
            )
