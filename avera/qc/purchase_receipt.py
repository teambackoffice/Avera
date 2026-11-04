import frappe
from frappe import _
from frappe.utils import cint, flt, get_link_to_form, strip_html

# QC Manager's final workflow states; both submit the inspection
QC_DECIDED_STATES = ("Approved", "Rejected")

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


def validate_qc_approved(doc, method):
    """Block PR submit until QC Manager has approved or rejected the inspection for items requiring it."""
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
        if workflow_state not in QC_DECIDED_STATES:
            frappe.throw(
                f"Quality Inspection {item.quality_inspection} for item {item.item_code} "
                f"is not yet Approved or Rejected by QC Manager (current state: {workflow_state})"
            )


def create_quality_inspections(doc, method):
    """On save, create a draft Quality Inspection with the Item's QC Template for every row
    that requires inspection, so QC can verify the parameters before the PR is submitted."""
    if doc.docstatus != 0 or cint(doc.get("is_return")):
        return

    created = False
    for item in doc.items:
        if not item.item_code or item.quality_inspection:
            continue

        required, template = frappe.get_cached_value(
            "Item", item.item_code, ["inspection_required_before_purchase", "quality_inspection_template"]
        )
        if not required:
            continue

        qi = frappe.get_doc(
            {
                "doctype": "Quality Inspection",
                "company": doc.company,
                "inspection_type": "Incoming",
                "inspected_by": frappe.session.user,
                "reference_type": doc.doctype,
                "reference_name": doc.name,
                "child_row_reference": item.name,
                "item_code": item.item_code,
                "description": item.description,
                "sample_size": abs(flt(item.received_qty) or flt(item.qty)),
                "batch_no": item.get("batch_no"),
                "quality_inspection_template": template,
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


def submit_purchase_receipt_on_qc_approval(doc, method):
    """Submit the draft Purchase Receipt once every Quality Inspection it needs is Approved or Rejected;
    rejected rows go to the rejected warehouse (set_accepted_rejected_qty)."""
    if doc.reference_type != "Purchase Receipt" or doc.get("workflow_state") not in QC_DECIDED_STATES:
        return

    pr = frappe.get_doc("Purchase Receipt", doc.reference_name)
    if pr.docstatus != 0:
        return

    for item in pr.items:
        if not item.item_code or not frappe.get_cached_value(
            "Item", item.item_code, "inspection_required_before_purchase"
        ):
            continue
        if not item.quality_inspection or (
            frappe.db.get_value("Quality Inspection", item.quality_inspection, "workflow_state")
            not in QC_DECIDED_STATES
        ):
            return

    frappe.db.savepoint("avera_pr_auto_submit")
    try:
        pr.flags.ignore_permissions = True
        pr.submit()
    except Exception as e:
        # keep the QC approval; report why the PR could not be submitted
        frappe.db.rollback(save_point="avera_pr_auto_submit")
        frappe.local.message_log = []
        frappe.msgprint(
            _("Quality Inspection approved, but Purchase Receipt {0} could not be submitted automatically: {1}").format(
                get_link_to_form("Purchase Receipt", pr.name), strip_html(str(e))
            ),
            title=_("Purchase Receipt Not Submitted"),
            indicator="orange",
        )
        return

    frappe.msgprint(
        _("Purchase Receipt {0} has been submitted.").format(get_link_to_form("Purchase Receipt", pr.name)),
        alert=True,
        indicator="green",
    )
