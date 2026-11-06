import frappe
from frappe import _
from frappe.utils import flt


def set_accepted_rejected_qty(doc, method):
    """Split received qty into accepted/rejected based on linked Quality Inspection status.
    Runs before ERPNext's validation so Received = Accepted + Rejected is checked on the result."""
    for item in doc.items:
        if not item.item_code:
            continue

        requires_qc = frappe.db.get_value(
            "Item", item.item_code, "inspection_required_before_purchase"
        )
        if not item.quality_inspection and not requires_qc:
            continue

        received_qty = flt(item.received_qty) or flt(item.qty) + flt(item.rejected_qty)
        qi_status = item.quality_inspection and frappe.db.get_value(
            "Quality Inspection", item.quality_inspection, "status"
        )

        if qi_status == "Rejected":
            item.qty = 0
            item.rejected_qty = received_qty
            # rejected_warehouse auto-fills from the warehouse flagged
            # "Is Rejected Warehouse" for this company; only set manually as fallback
            if not item.rejected_warehouse:
                item.rejected_warehouse = doc.rejected_warehouse or frappe.db.get_value(
                    "Warehouse",
                    {"is_rejected_warehouse": 1, "company": doc.company},
                    "name"
                )
            if not item.rejected_warehouse:
                frappe.throw(
                    _("Row #{0}: Quality Inspection {1} rejected item {2}, but no Rejected Warehouse is set. "
                      "Mark a warehouse of {3} as 'Is Rejected Warehouse'.").format(
                        item.idx, item.quality_inspection, frappe.bold(item.item_code), doc.company
                    ),
                    title=_("Rejected Warehouse Missing"),
                )
        else:
            # Rejection only comes from QC; clear stale rejected qty when the
            # inspection is accepted, pending, or no longer linked
            item.qty = received_qty
            item.rejected_qty = 0

        item.received_qty = received_qty
