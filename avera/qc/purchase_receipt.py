import frappe

def set_accepted_rejected_qty(doc, method):
    """Split qty into accepted/rejected based on linked Quality Inspection status."""
    for item in doc.items:
        if not item.quality_inspection:
            continue

        qi_status = frappe.db.get_value("Quality Inspection", item.quality_inspection, "status")

        if qi_status == "Rejected":
            item.rejected_qty = item.qty
            item.accepted_qty = 0
            # rejected_warehouse auto-fills from the warehouse flagged
            # "Is Rejected Warehouse" for this company; only set manually as fallback
            if not item.rejected_warehouse:
                item.rejected_warehouse = frappe.db.get_value(
                    "Warehouse",
                    {"is_rejected_warehouse": 1, "company": doc.company},
                    "name"
                )
        elif qi_status == "Accepted":
            item.accepted_qty = item.qty
            item.rejected_qty = 0


def validate_qc_approved(doc, method):
    """Block PR submit until QC Manager has approved inspection for items requiring it."""
    for item in doc.items:
        if not item.item_code:
            continue

        requires_qc = frappe.db.get_value(
            "Item", item.item_code, "inspection_required_before_purchase"
        )
        if not requires_qc:
            continue

        if not item.quality_inspection:
            frappe.throw(f"Quality Inspection is missing for item {item.item_code}")

        workflow_state = frappe.db.get_value(
            "Quality Inspection", item.quality_inspection, "workflow_state"
        )
        if workflow_state != "Approved":
            frappe.throw(
                f"Quality Inspection {item.quality_inspection} for item {item.item_code} "
                f"is not yet Approved by QC Manager (current state: {workflow_state})"
            )
