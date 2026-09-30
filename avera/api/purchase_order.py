import frappe
from frappe import _
from frappe.model.workflow import apply_workflow, get_transitions, get_workflow, has_approval_access
from frappe.utils import cint

from avera.avera.doctype.avera_settings.avera_settings import (
    get_final_stage,
    get_guarded_doctypes,
    get_settings,
    is_privileged,
)


def validate_purchase_order_status(doc, method=None):
    settings = get_settings()
    fieldname = settings.get("status_tracking_field")
    if not fieldname or not cint(settings.get("enable_status_restrictions")) or doc.is_new():
        return
    if not doc.meta.has_field(fieldname):
        frappe.throw(_("The configured Purchase Order status field does not exist."))

    before_save = doc.get_doc_before_save()
    if not before_save or doc.get(fieldname) == before_save.get(fieldname):
        return
    if frappe.flags.get("avera_next_stage"):
        return
    if is_privileged(frappe.session.user):
        workflow = get_workflow(doc.doctype)
        if workflow.workflow_state_field == fieldname and doc._doc_before_save:
            doc._doc_before_save.set(fieldname, doc.get(fieldname))
        return

    frappe.throw(_("You are not allowed to change the status directly. Use the Next Stage button."))


def validate_guarded_document_creation(doc, method=None):
    if not doc.is_new() or doc.doctype not in get_guarded_doctypes():
        return

    settings = get_settings()
    if (
        is_privileged(frappe.session.user)
        and cint(settings.get("allow_privileged_users_to_bypass_create_rule"))
    ):
        return

    purchase_orders = set()
    if doc.get("reference_doctype") == "Purchase Order" and doc.get("reference_name"):
        purchase_orders.add(doc.reference_name)

    for field in doc.meta.get_table_fields():
        for row in doc.get(field.fieldname) or []:
            if row.get("purchase_order"):
                purchase_orders.add(row.purchase_order)
            if row.get("reference_doctype") == "Purchase Order" and row.get("reference_name"):
                purchase_orders.add(row.reference_name)

    fieldname = settings.status_tracking_field
    final_stage = get_final_stage()
    for purchase_order in purchase_orders:
        status = frappe.db.get_value("Purchase Order", purchase_order, fieldname)
        if status != final_stage:
            frappe.throw(
                _("Complete all stages of the Purchase Order before creating this document.")
            )


def get_available_purchase_order_actions(doc):
    workflow = get_workflow(doc.doctype)
    workflow_states = {state.state: state for state in workflow.states}
    actions = []
    for transition in get_transitions(doc):
        next_state = workflow_states[transition.next_state]
        if not has_approval_access(frappe.session.user, doc, transition):
            continue

        if doc.docstatus == 0 and cint(next_state.doc_status) == 1:
            permission_type = "submit"
        elif doc.docstatus == 1 and cint(next_state.doc_status) == 2:
            permission_type = "cancel"
        else:
            permission_type = "write"

        if doc.has_permission(permission_type):
            actions.append({"action": transition.action, "next_state": transition.next_state})

    return actions


@frappe.whitelist()
def get_purchase_order_workflow_actions(names):
    names = frappe.parse_json(names)
    return {
        name: get_available_purchase_order_actions(frappe.get_doc("Purchase Order", name))
        for name in names
    }


@frappe.whitelist()
def next_stage(name, action):
    doc = frappe.get_doc("Purchase Order", name)
    doc.check_permission("read")
    if action not in {transition["action"] for transition in get_available_purchase_order_actions(doc)}:
        frappe.throw(_("This workflow action is not available."))

    frappe.flags.avera_next_stage = True
    try:
        updated_doc = apply_workflow(doc, action)
    finally:
        frappe.flags.avera_next_stage = False
    updated_doc.reload()
    return {
        "doc": updated_doc.as_dict(),
        "actions": get_available_purchase_order_actions(updated_doc),
    }


@frappe.whitelist()
def update_custom_status(names, status):
    names = frappe.parse_json(names)
    if not is_privileged(frappe.session.user):
        frappe.throw(_("Only privileged users can use bulk status updates."))
    if not status:
        frappe.throw(_("Please select a custom status."))

    fieldname = get_settings().status_tracking_field
    field = frappe.get_meta("Purchase Order").get_field(fieldname)
    if not field:
        frappe.throw(_("The configured Purchase Order status field does not exist."))
    allowed_statuses = (field.options or "").splitlines()
    if status not in allowed_statuses:
        frappe.throw(_("Invalid custom status."))

    for name in names:
        doc = frappe.get_doc("Purchase Order", name)
        doc.check_permission("write")
        if doc.docstatus != 1:
            frappe.throw(_("Purchase Order {0} must be submitted.").format(name))
        doc.db_set(fieldname, status)

    return True
