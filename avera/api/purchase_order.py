import frappe
from frappe import _


def ensure_purchase_order_workflow_transitions():
    workflow = frappe.get_doc("Workflow", "Purchase Order")
    transition = next(
        (
            row
            for row in workflow.transitions
            if row.state == "Delivered to Warehouse"
            and row.action == "Under Customs"
            and row.next_state == "Under Customs"
        ),
        None,
    )
    if transition:
        return

    workflow.append(
        "transitions",
        {
            "state": "Delivered to Warehouse",
            "action": "Under Customs",
            "next_state": "Under Customs",
            "allowed": "Purchase User",
            "allow_self_approval": 1,
        },
    )
    workflow.save(ignore_permissions=True)


@frappe.whitelist()
def update_custom_status(names, status):
    names = frappe.parse_json(names)
    if not status:
        frappe.throw(_("Please select a custom status."))

    allowed_statuses = frappe.get_meta("Purchase Order").get_field(
        "custom_po_status_tracking"
    ).options.splitlines()
    if status not in allowed_statuses:
        frappe.throw(_("Invalid custom status."))

    for name in names:
        doc = frappe.get_doc("Purchase Order", name)
        doc.check_permission("write")
        if doc.docstatus != 1:
            frappe.throw(_("Purchase Order {0} must be submitted.").format(name))
        doc.db_set("custom_po_status_tracking", status)

    return True
