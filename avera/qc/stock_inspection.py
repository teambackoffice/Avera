import frappe
from frappe import _
from frappe.utils import cint, flt, get_link_to_form, strip_html

# Purchase Receipt and Delivery Note share one QC flow: a draft Quality Inspection is created on save,
# the document cannot be submitted until QC Manager decides it.
# decided_states: QC Manager's workflow states that let the document go ahead; a rejected Purchase Receipt
# row is received into the rejected warehouse (purchase_receipt.set_accepted_rejected_qty), while goods
# rejected for delivery must not be delivered.
# auto_submit: the decision submits the document; a Delivery Note is submitted by the user.
QC_DOCTYPES = {
    "Purchase Receipt": {
        "required_field": "inspection_required_before_purchase",
        "inspection_type": "Incoming",
        "decided_states": ("Approved", "Rejected"),
        "auto_submit": True,
    },
    "Delivery Note": {
        "required_field": "inspection_required_before_delivery",
        "inspection_type": "Outgoing",
        "decided_states": ("Approved",),
        "auto_submit": False,
    },
}


def requires_qc(doctype, item_code):
    return bool(frappe.get_cached_value("Item", item_code, QC_DOCTYPES[doctype]["required_field"]))


def is_qc_decided(doctype, quality_inspection):
    return (
        frappe.db.get_value("Quality Inspection", quality_inspection, "workflow_state")
        in QC_DOCTYPES[doctype]["decided_states"]
    )


def validate_qc_approved(doc, method):
    """Block submit until QC Manager has decided the inspection for items requiring it (not for returns, as in ERPNext)."""
    if cint(doc.get("is_return")):
        return

    for item in doc.items:
        if not item.item_code or not requires_qc(doc.doctype, item.item_code):
            continue

        if not item.quality_inspection:
            frappe.throw(f"Quality Inspection is missing for item {item.item_code}")

        if not is_qc_decided(doc.doctype, item.quality_inspection):
            workflow_state = frappe.db.get_value(
                "Quality Inspection", item.quality_inspection, "workflow_state"
            )
            frappe.throw(
                f"Quality Inspection {item.quality_inspection} for item {item.item_code} "
                f"is not yet {' or '.join(QC_DOCTYPES[doc.doctype]['decided_states'])} by QC Manager "
                f"(current state: {workflow_state})"
            )


def create_quality_inspections(doc, method):
    """On save, create a draft Quality Inspection with the Item's QC Template for every row
    that requires inspection, so QC can verify the parameters before the document is submitted."""
    if doc.docstatus != 0 or cint(doc.get("is_return")):
        return

    created = False
    for item in doc.items:
        if not item.item_code or item.quality_inspection or not requires_qc(doc.doctype, item.item_code):
            continue

        qi = frappe.get_doc(
            {
                "doctype": "Quality Inspection",
                "company": doc.company,
                "inspection_type": QC_DOCTYPES[doc.doctype]["inspection_type"],
                "inspected_by": frappe.session.user,
                "reference_type": doc.doctype,
                "reference_name": doc.name,
                "child_row_reference": item.name,
                "item_code": item.item_code,
                "description": item.description,
                "sample_size": abs(flt(item.get("received_qty")) or flt(item.qty)),
                "batch_no": item.get("batch_no"),
                "quality_inspection_template": frappe.get_cached_value(
                    "Item", item.item_code, "quality_inspection_template"
                ),
            }
        )
        # load parameters before insert so unmeasured ones stay blank for the inspector
        qi.get_item_specification_details()
        qi.insert(ignore_permissions=True)
        item.db_set("quality_inspection", qi.name, update_modified=False)
        created = True

    if created:
        # ERPNext warned "Quality Inspection is required" during validate, before these were created
        title = _("Inspection Required")
        frappe.local.message_log = [
            m for m in frappe.local.message_log if not (isinstance(m, dict) and m.get("title") == title)
        ]


def submit_reference_on_qc_approval(doc, method):
    """Submit the draft Purchase Receipt once QC Manager has decided every Quality Inspection it needs."""
    settings = QC_DOCTYPES.get(doc.reference_type)
    if not settings or not settings["auto_submit"] or doc.get("workflow_state") not in settings["decided_states"]:
        return

    reference = frappe.get_doc(doc.reference_type, doc.reference_name)
    if reference.docstatus != 0:
        return

    for item in reference.items:
        if not item.item_code or not requires_qc(reference.doctype, item.item_code):
            continue
        if not item.quality_inspection or not is_qc_decided(reference.doctype, item.quality_inspection):
            return

    frappe.db.savepoint("avera_qc_auto_submit")
    try:
        reference.flags.ignore_permissions = True
        reference.submit()
    except Exception as e:
        # keep the QC approval; report why the document could not be submitted
        frappe.db.rollback(save_point="avera_qc_auto_submit")
        frappe.local.message_log = []
        frappe.msgprint(
            _("Quality Inspection decided, but {0} {1} could not be submitted automatically: {2}").format(
                _(reference.doctype),
                get_link_to_form(reference.doctype, reference.name),
                strip_html(str(e)),
            ),
            title=_("{0} Not Submitted").format(_(reference.doctype)),
            indicator="orange",
        )
        return

    frappe.msgprint(
        _("{0} {1} has been submitted.").format(
            _(reference.doctype), get_link_to_form(reference.doctype, reference.name)
        ),
        alert=True,
        indicator="green",
    )
