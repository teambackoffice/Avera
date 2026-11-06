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
    Accepted only when every parameter is Accepted. The QC Manager's Reject action always rejects."""
    if doc.get("workflow_state") == "Rejected":
        doc.status = "Rejected"
        return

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


QI_STATUS_FIELD = "custom_qi_status"
QI_STATUS_DOCTYPES = ("Purchase Receipt", "Delivery Note")


def setup_qi_status_fields():
    from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

    field = {
        "fieldname": QI_STATUS_FIELD,
        "fieldtype": "Data",
        "label": "QC Status",
        # set by sync_qi_status_to_reference; a fetch would overwrite "Draft" on every save
        "fetch_from": "",
        "read_only": 1,
        "allow_on_submit": 1,
        "no_copy": 1,
        "in_list_view": 1,
        "columns": 1,
        "insert_after": "quality_inspection",
    }
    create_custom_fields({f"{dt} Item": [field] for dt in QI_STATUS_DOCTYPES}, update=True)


# approval workflow states (Quality Inspection Approval) shown while the inspection is not submitted
WORKFLOW_DISPLAY_STATUS = {"Pending": "Awaiting Approval", "Rejected": "Rejected"}


def get_qi_display_status(docstatus, status, workflow_state=None):
    """Draft, or Awaiting Approval once sent to QC Manager, while the inspection is not submitted;
    its result once submitted, blank once cancelled."""
    if docstatus == 0:
        return WORKFLOW_DISPLAY_STATUS.get(workflow_state, "Draft")
    if docstatus == 1:
        # Accepted / Rejected from the readings (QC Manager's Reject forces Rejected, sync_status_from_readings);
        # an approved inspection without parameters is accepted (set_accepted_rejected_qty)
        return status or "Accepted"
    return ""


def sync_qi_status_to_reference(doc, method=None):
    """Show the inspection status on the Purchase Receipt / Delivery Note item row it inspects."""
    if doc.reference_type not in QI_STATUS_DOCTYPES or not doc.reference_name:
        return
    if not frappe.get_meta(f"{doc.reference_type} Item").has_field(QI_STATUS_FIELD):
        # column is added by the avera.patches.add_qi_status_to_items patch (bench migrate)
        return

    status = "" if method == "on_trash" else get_qi_display_status(doc.docstatus, doc.status, doc.get("workflow_state"))
    item_doctype = f"{doc.reference_type} Item"
    filters = {"parent": doc.reference_name, "parenttype": doc.reference_type}
    if doc.child_row_reference:
        filters["name"] = doc.child_row_reference
    else:
        filters["quality_inspection"] = doc.name
    frappe.db.set_value(item_doctype, filters, QI_STATUS_FIELD, status, update_modified=False)


def backfill_qi_status():
    # workflow_state only exists once a workflow has been set up on Quality Inspection
    qi_fields = ["status", "docstatus"]
    if frappe.db.has_column("Quality Inspection", "workflow_state"):
        qi_fields.append("workflow_state")
    for doctype in QI_STATUS_DOCTYPES:
        for row in frappe.get_all(
            f"{doctype} Item",
            filters={"quality_inspection": ["is", "set"]},
            fields=["name", "quality_inspection"],
        ):
            qi = frappe.db.get_value("Quality Inspection", row.quality_inspection, qi_fields, as_dict=True) or {}
            frappe.db.set_value(
                f"{doctype} Item", row.name, QI_STATUS_FIELD,
                get_qi_display_status(qi.get("docstatus"), qi.get("status"), qi.get("workflow_state")),
                update_modified=False,
            )
