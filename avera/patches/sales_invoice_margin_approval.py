import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

from avera.api.margin import BELOW_MARGIN_FIELD, MARGIN_APPROVED_FIELD

PENDING = "Pending Discount Approval"
APPROVED = "Discount Approved"
SEND = "Send for Discount Approval"
APPROVE = "Approve Discount"
REJECT = "Reject Discount"
APPROVER = "Accounts Manager"
BELOW_MARGIN = f"doc.is_return == 0 and doc.{BELOW_MARGIN_FIELD} == 1"


def execute():
    """Sales Invoices below the margin price need the Accounts Manager's approval (avera.api.margin)."""
    setup_margin_approval(
        "Sales Invoice",
        workflow_name="Sales Invoice Approval",
        approver=APPROVER,
        submitter=APPROVER,
        below_margin=BELOW_MARGIN,
    )


def setup_margin_approval(doctype, workflow_name, approver, submitter, below_margin):
    """Below Margin Price / Discount Approved fields, and the discount approval states in the
    doctype's active workflow (a new one is created if it has none).

    submitter: role that submits a draft without a discount, and an approved one"""
    create_custom_fields(
        {
            doctype: [
                {
                    "fieldname": BELOW_MARGIN_FIELD,
                    "fieldtype": "Check",
                    "label": "Below Margin Price",
                    "insert_after": "discount_amount",
                    "read_only": 1,
                    "no_copy": 1,
                    "in_standard_filter": 1,
                    # only shown on a document that has the discount
                    "depends_on": f"eval:doc.{BELOW_MARGIN_FIELD}",
                },
                {
                    "fieldname": MARGIN_APPROVED_FIELD,
                    "fieldtype": "Check",
                    "label": "Discount Approved",
                    "insert_after": BELOW_MARGIN_FIELD,
                    "read_only": 1,
                    "no_copy": 1,
                    "depends_on": f"eval:doc.{BELOW_MARGIN_FIELD}",
                },
            ]
        },
        update=True,
    )

    for state, style in ((PENDING, "Warning"), (APPROVED, "Success")):
        if not frappe.db.exists("Workflow State", state):
            frappe.get_doc({"doctype": "Workflow State", "workflow_state_name": state, "style": style}).insert()
    for action in (SEND, APPROVE, REJECT):
        if not frappe.db.exists("Workflow Action Master", action):
            frappe.get_doc({"doctype": "Workflow Action Master", "workflow_action_name": action}).insert()

    name = frappe.db.get_value("Workflow", {"document_type": doctype, "is_active": 1})
    workflow = frappe.get_doc("Workflow", name) if name else new_workflow(doctype, workflow_name, submitter)

    draft = next(s.state for s in workflow.states if s.doc_status == "0")
    submitted = next(s.state for s in workflow.states if s.doc_status == "1")

    states = {s.state: s for s in workflow.states}
    # entering Draft (new or rejected) clears an earlier approval; Discount Approved sets it
    states[draft].update({"update_field": MARGIN_APPROVED_FIELD, "update_value": "0"})
    for state, value in ((PENDING, None), (APPROVED, "1")):
        if state not in states:
            workflow.append(
                "states",
                {"state": state, "doc_status": "0", "allow_edit": approver, "update_field": value and MARGIN_APPROVED_FIELD, "update_value": value},
            )

    # the normal Submit is not offered while the document is below the margin price
    for t in workflow.transitions:
        if t.state == draft and t.next_state == submitted and BELOW_MARGIN_FIELD not in (t.condition or ""):
            t.condition = f"({t.condition}) and not doc.{BELOW_MARGIN_FIELD}" if t.condition else f"not doc.{BELOW_MARGIN_FIELD}"

    existing = {(t.state, t.action) for t in workflow.transitions}
    for state, action, next_state, allowed, condition in (
        (draft, SEND, PENDING, "Sales User", below_margin),
        (PENDING, APPROVE, APPROVED, approver, None),
        (PENDING, REJECT, draft, approver, None),
        (APPROVED, "Submit", submitted, submitter, None),
    ):
        if (state, action) not in existing:
            workflow.append(
                "transitions",
                {"state": state, "action": action, "next_state": next_state, "allowed": allowed, "condition": condition, "allow_self_approval": 1},
            )

    workflow.save()


def new_workflow(doctype, workflow_name, submitter):
    return frappe.get_doc(
        {
            "doctype": "Workflow",
            "workflow_name": workflow_name,
            "document_type": doctype,
            "workflow_state_field": "workflow_state",
            "is_active": 1,
            "send_email_alert": 0,
            "states": [
                {"state": "Draft", "doc_status": "0", "allow_edit": "Sales User"},
                {"state": "Submitted", "doc_status": "1", "allow_edit": submitter},
            ],
            "transitions": [
                {"state": "Draft", "action": "Submit", "next_state": "Submitted", "allowed": submitter, "allow_self_approval": 1},
            ],
        }
    )
