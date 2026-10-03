import frappe
from frappe import _


def mark_unmeasured_readings_manual(doc, method):
    """ERPNext auto-rejects parameters that have no readings entered.
    Treat such parameters as manually inspected so the status chosen
    by the user is kept (blank until chosen); rows with actual readings are still evaluated."""
    for row in doc.readings:
        if row.manual_inspection:
            continue

        has_value = any(
            (row.get(f"reading_{i}") or "").strip() for i in range(1, 11)
        ) or (row.get("reading_value") or "").strip()

        if not has_value:
            row.manual_inspection = 1


def sync_status_from_readings(doc, method):
    """Derive the overall inspection status from the parameter (reading) statuses.
    The inspection stays blank until every parameter has a status, and is
    Accepted only when every parameter is Accepted."""
    if not doc.readings:
        return

    if any(not row.status for row in doc.readings):
        doc.status = ""
        return

    all_accepted = all(row.status == "Accepted" for row in doc.readings)
    doc.status = "Accepted" if all_accepted else "Rejected"


def validate_parameters_verified(doc, method):
    """QC stays pending until every template parameter has been verified (given a status)."""
    if doc.get("workflow_state") not in ("Pending", "Approved"):
        return

    unverified = [row.specification for row in doc.readings if not row.status]
    if unverified:
        frappe.throw(
            _("Verify all parameters before sending the Quality Inspection for approval: {0}").format(
                ", ".join(unverified)
            ),
            title=_("Parameters Not Verified"),
        )
