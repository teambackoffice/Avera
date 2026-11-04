import json

import frappe
from frappe import _
from frappe.utils import bold, cint, flt, getdate, nowdate


BELOW_MARGIN_FIELD = "custom_below_margin"
MARGIN_APPROVED_FIELD = "custom_margin_discount_approved"
# documents that may go below the margin price once this role approves the discount
# (avera.patches.sales_invoice_margin_approval, avera.patches.quotation_margin_approval)
MARGIN_APPROVERS = {"Quotation": "Sales Manager", "Sales Invoice": "Accounts Manager"}


def get_margin_price_list():
    return frappe.db.get_single_value("Buying Settings", "buying_price_list")


def get_margin_item_price(item_code):
    """The Item's general buying price in the default buying price list (stock UOM), valid today."""
    price_list = get_margin_price_list()
    if not price_list:
        return 0.0

    stock_uom = frappe.db.get_value("Item", item_code, "stock_uom")
    today = getdate(nowdate())
    prices = frappe.get_all(
        "Item Price",
        filters={"item_code": item_code, "price_list": price_list, "buying": 1},
        fields=["price_list_rate", "uom", "supplier", "valid_from", "valid_upto"],
        order_by="valid_from desc, modified desc",
    )
    for price in prices:
        if price.supplier or (price.uom and price.uom != stock_uom):
            continue
        if (price.valid_from and getdate(price.valid_from) > today) or (
            price.valid_upto and getdate(price.valid_upto) < today
        ):
            continue
        return flt(price.price_list_rate)
    return 0.0


def get_minimum_rate(item_price, margin, conversion_factor=1, conversion_rate=1):
    """Minimum selling rate: buying Item Price (per stock UOM) + Margin Percentage of it,
    per row UOM and in the transaction currency."""
    return flt(item_price) * flt(conversion_factor or 1) * (1 + flt(margin) / 100) / flt(conversion_rate or 1)


def validate_margin_item_price(doc, method=None):
    """doc_events hook: Item -> validate

    Margin Percentage needs an Item Price in the default buying price list to work from.
    """
    if not flt(doc.get("custom_margin_percentage")):
        return
    if doc.is_new() or not get_margin_item_price(doc.name):
        frappe.throw(
            _("Create an Item Price for {0} in Price List {1} before setting the Margin Percentage.").format(
                bold(doc.name), bold(get_margin_price_list() or _("(not set in Selling Settings)"))
            ),
            title=_("Item Price Required"),
        )


def sync_margin_pricing_rule(doc, method=None):
    """Keep one selling Pricing Rule per Item in step with its Margin Percentage and buying Item Price.

    The rule sets the row's base rate to the buying price and adds a margin Amount of
    buying price x Margin Percentage, so the selling rate defaults to buying price + margin.
    """
    margin = flt(doc.get("custom_margin_percentage"))
    item_price = get_margin_item_price(doc.name) if margin else 0.0
    rule_name = doc.get("custom_margin_pricing_rule")
    if rule_name and not frappe.db.exists("Pricing Rule", rule_name):
        rule_name = None

    if not rule_name and not (margin and item_price):
        return

    rule = frappe.get_doc("Pricing Rule", rule_name) if rule_name else frappe.new_doc("Pricing Rule")
    if not (margin and item_price):
        # margin or Item Price removed: stop applying the rule but keep it for reference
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
            "for_price_list": None,
            "rate_or_discount": "Rate",
            "rate": item_price,
            "discount_percentage": 0,
            "margin_type": "Amount",
            "margin_rate_or_amount": flt(item_price * margin / 100, 2),
            # the margin applies to every sale, whatever the quantity or amount
            "min_qty": 0,
            "max_qty": 0,
            "min_amt": 0,
            "max_amt": 0,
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
    typed rate back. On a Quotation or Sales Invoice a lower (discounted) rate is kept too; it then needs
    approval (see validate_selling_margin). Elsewhere lower rates are rejected unless approved on the Quotation.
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

    keep_lower = doc.doctype in MARGIN_APPROVERS
    approved_rates = {} if keep_lower else get_quotation_approved_rates(doc)
    for row in doc.get("items"):
        rules = get_applied_pricing_rules(row.get("pricing_rules"))
        margin_rule = next((r for r in rules if r in margin_rules and margin_rules[r].name == row.item_code), None)
        typed_rate = flt(typed_rates.get(id(row)))
        if not margin_rule or not flt(row.price_list_rate) or not typed_rate:
            continue

        precision = row.precision("rate")
        item = margin_rules[margin_rule]
        margin_rate = flt(
            get_minimum_rate(
                get_margin_item_price(item.name), item.custom_margin_percentage, row.conversion_factor, doc.conversion_rate
            ),
            precision,
        )
        typed_rate = flt(typed_rate, precision)
        approved_rate = approved_rates.get(id(row))
        # a Sales Order / Delivery Note keeps the discount approved on its Quotation
        approved = approved_rate is not None and typed_rate >= flt(approved_rate, precision)
        if typed_rate == margin_rate or (typed_rate < margin_rate and not (keep_lower or approved)):
            continue
        if typed_rate == flt(row.price_list_rate, precision) and not flt(row.discount_percentage):
            # a row added without a rate (API, mapping) holds the plain price list rate until the margin applies
            continue

        rules.remove(margin_rule)
        row.pricing_rules = json.dumps(rules, indent=1) if rules else ""
        price_list_rate = flt(row.price_list_rate)
        above_price_list = typed_rate >= price_list_rate
        row.update(
            {
                "rate": typed_rate,
                "margin_type": "Amount" if above_price_list else "",
                "margin_rate_or_amount": flt(typed_rate - price_list_rate, row.precision("margin_rate_or_amount"))
                if above_price_list
                else 0,
                "rate_with_margin": typed_rate if above_price_list else 0,
                "discount_amount": 0 if above_price_list else flt(price_list_rate - typed_rate, precision),
                "discount_percentage": 0
                if above_price_list
                else flt((price_list_rate - typed_rate) / price_list_rate * 100, row.precision("discount_percentage")),
            }
        )


def validate_selling_margin(doc, method=None):
    """Selling rate must not be below the buying Item Price plus the Item's Margin Percentage.

    A Quotation or Sales Invoice may go below it (a discount for the customer): it is flagged Below Margin
    Price and then needs the Sales Manager's / Accounts Manager's approval before it can be submitted.
    A Sales Order or Delivery Note may keep a rate approved on its Quotation.
    """
    approval = doc.doctype in MARGIN_APPROVERS and doc.meta.has_field(BELOW_MARGIN_FIELD)
    if approval:
        doc.set(BELOW_MARGIN_FIELD, 0)

    if cint(doc.get("is_return")) or doc.get("custom_warranty_claim"):
        # returns and free warranty replacements carry no selling price
        return

    item_codes = {row.item_code for row in doc.get("items") if row.item_code}
    if not item_codes:
        return

    items = {
        d.name: d
        for d in frappe.get_all(
            "Item",
            filters={"name": ("in", list(item_codes)), "custom_margin_percentage": (">", 0)},
            fields=["name", "custom_margin_percentage"],
        )
    }

    # an invoice's additional discount lowers each row's net rate; inclusive taxes do too, so then use the rate
    use_net_rate = approval and not any(tax.get("included_in_print_rate") for tax in doc.get("taxes") or [])
    approved_rates = {} if approval else get_quotation_approved_rates(doc)
    below_margin = []
    for row in doc.get("items"):
        item = items.get(row.item_code)
        if not item or row.get("is_free_item"):
            continue

        item_price = get_margin_item_price(item.name)
        if not item_price:
            continue

        margin = item.custom_margin_percentage
        base_price = item_price * flt(row.conversion_factor or 1) / flt(doc.conversion_rate or 1)
        precision = row.precision("rate")
        minimum_rate = flt(get_minimum_rate(item_price, margin, row.conversion_factor, doc.conversion_rate), precision)
        rate = flt(row.net_rate if use_net_rate else row.rate, precision)
        approved_rate = approved_rates.get(id(row))
        if approved_rate is not None and rate >= flt(approved_rate, precision):
            # the discount was approved on the Quotation and is carried forward
            continue
        if rate < minimum_rate:
            below_margin.append(
                _(
                    "Row #{0}: Rate {1} for Item {2} is below its minimum selling price {3} (Buying Price {4} + {5}% margin)."
                ).format(
                    row.idx,
                    bold(frappe.format_value(rate, {"fieldtype": "Currency", "options": doc.currency})),
                    bold(row.item_code),
                    bold(frappe.format_value(minimum_rate, {"fieldtype": "Currency", "options": doc.currency})),
                    frappe.format_value(base_price, {"fieldtype": "Currency", "options": doc.currency}),
                    flt(margin),
                )
            )

    if not below_margin:
        return
    if not approval:
        frappe.throw(below_margin[0], title=_("Margin Not Met"))

    doc.set(BELOW_MARGIN_FIELD, 1)
    if not doc.get(MARGIN_APPROVED_FIELD):
        frappe.msgprint(
            "<br>".join(below_margin)
            + "<br><br>"
            + _("This discount needs the {0}'s approval before the {1} can be submitted.").format(
                _(MARGIN_APPROVERS[doc.doctype]), _(doc.doctype)
            ),
            title=_("Below Margin Price"),
            indicator="orange",
        )


def validate_margin_discount_approved(doc, method=None):
    """doc_events hook: Quotation, Sales Invoice -> before_submit"""
    if doc.get(BELOW_MARGIN_FIELD) and not doc.get(MARGIN_APPROVED_FIELD):
        frappe.throw(
            _("Rates on this {0} are below the margin price. The {1} must approve the discount first.").format(
                _(doc.doctype), _(MARGIN_APPROVERS[doc.doctype])
            ),
            title=_("Discount Approval Required"),
        )


def get_quotation_approved_rates(doc):
    """Sales Order / Delivery Note rows made from a Quotation whose below-margin discount was approved:
    id(row) -> the rate approved on the Quotation row."""
    quotation_items = {}
    if doc.doctype == "Sales Order":
        quotation_items = {id(row): row.quotation_item for row in doc.get("items") if row.get("quotation_item")}
    elif doc.doctype == "Delivery Note":
        so_details = {id(row): row.so_detail for row in doc.get("items") if row.get("so_detail")}
        if so_details:
            so_quotation_items = dict(
                frappe.get_all(
                    "Sales Order Item",
                    filters={"name": ("in", list(set(so_details.values()))), "quotation_item": ("is", "set")},
                    fields=["name", "quotation_item"],
                    as_list=True,
                )
            )
            quotation_items = {
                row: so_quotation_items[so_detail] for row, so_detail in so_details.items() if so_detail in so_quotation_items
            }
    if not quotation_items:
        return {}

    quotation_item = frappe.qb.DocType("Quotation Item")
    quotation = frappe.qb.DocType("Quotation")
    approved = dict(
        frappe.qb.from_(quotation_item)
        .join(quotation)
        .on(quotation.name == quotation_item.parent)
        .select(quotation_item.name, quotation_item.rate)
        .where(quotation_item.name.isin(list(set(quotation_items.values()))))
        .where(quotation.docstatus == 1)
        .where(quotation[MARGIN_APPROVED_FIELD] == 1)
        .run()
    )
    return {row: approved[item] for row, item in quotation_items.items() if item in approved}


def sync_margin_pricing_rules(item_codes):
    """Item Price changed for these Items: move their margin Pricing Rule to the new amount."""
    for item_code in set(filter(None, item_codes)):
        if frappe.db.get_value("Item", item_code, "custom_margin_percentage") or frappe.db.get_value(
            "Item", item_code, "custom_margin_pricing_rule"
        ):
            sync_margin_pricing_rule(frappe.get_doc("Item", item_code))


def sync_margin_from_item_price(doc, method=None):
    """doc_events hook: Item Price -> on_update, after_delete"""
    if doc.buying and doc.price_list == get_margin_price_list():
        sync_margin_pricing_rules([doc.item_code])


@frappe.whitelist()
def get_margin_price_details(item_code):
    """For the Item form: the default buying price list and the Item's price in it."""
    return {
        "price_list": get_margin_price_list(),
        "item_price": get_margin_item_price(item_code) if frappe.db.exists("Item", item_code) else 0.0,
    }


@frappe.whitelist()
def create_margin_item_price(item_code, rate):
    """Create the Item Price the Margin Percentage works from (default buying price list, stock UOM)."""
    frappe.has_permission("Item Price", "create", throw=True)
    price_list = get_margin_price_list()
    if not price_list:
        frappe.throw(_("Set a Default Buying Price List in Buying Settings first."))
    if flt(rate) <= 0:
        frappe.throw(_("Buying Rate must be greater than zero."))

    item_price = frappe.get_doc(
        {
            "doctype": "Item Price",
            "item_code": item_code,
            "price_list": price_list,
            "uom": frappe.db.get_value("Item", item_code, "stock_uom"),
            "price_list_rate": flt(rate),
        }
    ).insert()
    return item_price.name
