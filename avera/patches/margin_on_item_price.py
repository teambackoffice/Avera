import frappe

from avera.api.margin import sync_margin_pricing_rules


def execute():
    # margin Pricing Rules move to buying Item Price + margin Amount (buying price x Margin Percentage)
    sync_margin_pricing_rules(
        frappe.get_all(
            "Item",
            or_filters={"custom_margin_percentage": (">", 0), "custom_margin_pricing_rule": ("is", "set")},
            pluck="name",
        )
    )
