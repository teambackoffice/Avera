import frappe
from frappe import _
from frappe.core.doctype.role.role import get_info_based_on_role

WORKFLOW_NAME = "Avera Loan Application Approval"
DRAFT = "Draft"
PENDING_MANAGER = "Pending Manager Approval"
PENDING_HR = "Pending HR Approval"
APPROVED = "Approved"
REJECTED = "Rejected"
HR_MANAGER_ROLE = "HR Manager"

# emails go out through the Notifications "Loan Application - Manager Approval" and
# "Loan Application - HR Approval" (avera/fixtures/notification.json); the manager one is sent to this field
REPORTING_MANAGER_EMAIL_FIELD = "custom_reporting_manager_email"

# workflow transition condition (evaluated with frappe.session and frappe.db.get_value only)
IS_REPORTS_TO = (
    'doc.applicant_type == "Employee" and frappe.db.get_value("Employee", '
    '{"name": frappe.db.get_value("Employee", doc.applicant, "reports_to") or "", '
    '"user_id": frappe.session.user})'
)


def get_reports_to_user(doc):
    """User of the employee the applicant reports to."""
    if doc.applicant_type != "Employee" or not doc.applicant:
        return None
    reports_to = frappe.db.get_value("Employee", doc.applicant, "reports_to")
    return reports_to and frappe.db.get_value("Employee", reports_to, "user_id")


def set_reporting_manager_email(doc, method=None):
    """doc_events hook: Loan Application -> validate

    Recipient of the manager approval Notification. Also fills the applicant name used in the
    emails, which Lending only fetches in the form."""
    if doc.applicant_type == "Employee" and doc.applicant and not doc.applicant_name:
        doc.applicant_name = frappe.db.get_value("Employee", doc.applicant, "employee_name")

    user = get_reports_to_user(doc)
    doc.set(REPORTING_MANAGER_EMAIL_FIELD, user and frappe.db.get_value("User", user, "email"))


def set_status_from_workflow(doc, method=None):
    """doc_events hook: Loan Application -> validate

    The workflow sets status on Approved / Rejected, but status is permlevel 1 and Frappe resets it
    for approvers with the Employee role (before validate), so it is set again here."""
    if doc.workflow_state in (APPROVED, REJECTED):
        doc.status = doc.workflow_state


def validate_approvers(doc, method=None):
    """doc_events hook: Loan Application -> validate

    Sending for approval needs someone to approve it."""
    if not doc.has_value_changed("workflow_state"):
        return

    if doc.workflow_state == PENDING_MANAGER and not doc.get(REPORTING_MANAGER_EMAIL_FIELD):
        frappe.throw(
            _("Set 'Reports To' on Employee {0}, linked to an employee with a User, before sending the loan application for approval.").format(
                frappe.bold(doc.applicant_name or doc.applicant)
            ),
            title=_("Reporting Manager Missing"),
        )
    if doc.workflow_state == PENDING_HR and not get_info_based_on_role(HR_MANAGER_ROLE, "email", ignore_permissions=True):
        frappe.throw(
            _("No user has the {0} role to approve this loan application.").format(frappe.bold(HR_MANAGER_ROLE)),
            title=_("HR Manager Missing"),
        )


def setup_loan_application_workflow():
    """Create the approval workflow once (later edits in the Workflow form are kept).
    Runs after every migrate since the Lending app may be installed after avera."""
    if not frappe.db.exists("DocType", "Loan Application"):
        return

    setup_hr_manager_permissions()
    if frappe.db.exists("Workflow", WORKFLOW_NAME):
        return

    for state, style in (
        (DRAFT, ""),
        (PENDING_MANAGER, "Warning"),
        (PENDING_HR, "Warning"),
        (APPROVED, "Success"),
        (REJECTED, "Danger"),
    ):
        if not frappe.db.exists("Workflow State", state):
            frappe.get_doc({"doctype": "Workflow State", "workflow_state_name": state, "style": style}).insert(
                ignore_permissions=True
            )
    for action in ("Submit for Approval", "Approve", "Reject"):
        if not frappe.db.exists("Workflow Action Master", action):
            frappe.get_doc({"doctype": "Workflow Action Master", "workflow_action_name": action}).insert(
                ignore_permissions=True
            )

    # Employee can edit their draft; pending and final states are read-only for them
    frappe.get_doc(
        {
            "doctype": "Workflow",
            "workflow_name": WORKFLOW_NAME,
            "document_type": "Loan Application",
            "workflow_state_field": "workflow_state",
            "is_active": 1,
            "send_email_alert": 0,
            "states": [
                {"state": DRAFT, "doc_status": "0", "allow_edit": "Employee"},
                {"state": PENDING_MANAGER, "doc_status": "0", "allow_edit": "Loan Manager"},
                {"state": PENDING_HR, "doc_status": "0", "allow_edit": "Loan Manager"},
                {"state": APPROVED, "doc_status": "1", "allow_edit": "Loan Manager", "update_field": "status", "update_value": "Approved"},
                {"state": REJECTED, "doc_status": "1", "allow_edit": "Loan Manager", "update_field": "status", "update_value": "Rejected"},
            ],
            "transitions": [
                {"state": DRAFT, "action": "Submit for Approval", "next_state": PENDING_MANAGER, "allowed": "Employee"},
                {"state": PENDING_MANAGER, "action": "Approve", "next_state": PENDING_HR, "allowed": "Employee", "condition": IS_REPORTS_TO},
                {"state": PENDING_MANAGER, "action": "Reject", "next_state": REJECTED, "allowed": "Employee", "condition": IS_REPORTS_TO},
                {"state": PENDING_HR, "action": "Approve", "next_state": APPROVED, "allowed": HR_MANAGER_ROLE},
                {"state": PENDING_HR, "action": "Reject", "next_state": REJECTED, "allowed": HR_MANAGER_ROLE},
            ],
        }
    ).insert(ignore_permissions=True)


def setup_hr_manager_permissions():
    """HR Manager approves (and so submits) the application, and reads status (permlevel 1)."""
    from frappe.permissions import add_permission, update_permission_property

    for permlevel, ptypes in ((0, ("read", "write", "submit", "print", "email")), (1, ("read",))):
        if not frappe.db.exists(
            "Custom DocPerm", {"parent": "Loan Application", "role": HR_MANAGER_ROLE, "permlevel": permlevel, "if_owner": 0}
        ):
            add_permission("Loan Application", HR_MANAGER_ROLE, permlevel)
        for ptype in ptypes:
            update_permission_property("Loan Application", HR_MANAGER_ROLE, permlevel, ptype, 1)
