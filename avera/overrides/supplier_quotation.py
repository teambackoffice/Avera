import json

import frappe
from erpnext.buying.doctype.supplier_quotation.supplier_quotation import (
    make_purchase_order as erpnext_make_purchase_order,
)


@frappe.whitelist()
def make_purchase_order(source_name, target_doc=None, args=None):
    """Fetching a Supplier Quotation into a Purchase Order appends the quotation's tax rows to the
    PO's default ones, charging VAT twice. The quotation's taxes replace the defaults instead."""
    existing = _as_dict(target_doc)
    taxes_before = len(existing.get("taxes") or [])
    has_quotation_items = any(row.get("supplier_quotation") for row in existing.get("items") or [])

    doc = erpnext_make_purchase_order(source_name, target_doc=target_doc, args=args)

    quotation_taxes = doc.taxes[taxes_before:]
    if not taxes_before or not quotation_taxes:
        # nothing to replace, or the quotation has no taxes - keep the PO's
        return doc

    if has_quotation_items:
        # an earlier quotation already set the taxes - add only the tax accounts it didn't have
        kept = doc.taxes[:taxes_before]
        accounts = {row.account_head for row in kept}
        kept += [row for row in quotation_taxes if row.account_head not in accounts]
    else:
        # first quotation fetched - its taxes replace the PO defaults
        kept = quotation_taxes
        doc.taxes_and_charges = frappe.db.get_value(
            "Supplier Quotation", source_name, "taxes_and_charges"
        )

    doc.set("taxes", kept)
    for idx, row in enumerate(doc.taxes, start=1):
        row.idx = idx

    doc.run_method("calculate_taxes_and_totals")
    return doc


def _as_dict(target_doc):
    if not target_doc:
        return {}
    if isinstance(target_doc, str):
        return json.loads(target_doc)
    return target_doc.as_dict()
