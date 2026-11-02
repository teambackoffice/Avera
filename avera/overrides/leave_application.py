import frappe
from frappe import _
from frappe.utils import add_months, cint, flt, formatdate, getdate

from hrms.hr.doctype.leave_application.leave_application import get_leave_balance_on

from avera.overrides.leave_type import ALLOCATED_LWP_LEAVE_TYPES


def validate_allocated_lwp_balance(doc, method=None):
    """
    HRMS skips the allocation and balance checks for Leave Without Pay types.
    For LWP types that have a fixed allocation (Unpaid Leave), run the same
    checks HRMS runs for normal leave types so the yearly limit is enforced.
    Runs on Leave Application validate.
    """
    if doc.leave_type not in ALLOCATED_LWP_LEAVE_TYPES or doc.status == "Rejected":
        return

    if not frappe.db.get_value("Leave Type", doc.leave_type, "is_lwp"):
        # standard HRMS validation already applies
        return

    if not (doc.from_date and doc.to_date and doc.total_leave_days):
        return

    doc.validate_dates_across_allocation()
    doc.validate_back_dated_application()

    leave_balance = get_leave_balance_on(
        doc.employee,
        doc.leave_type,
        doc.from_date,
        doc.to_date,
        consider_all_leaves_in_the_allocation_period=True,
        for_consumption=True,
    )
    precision = doc.precision("leave_balance")
    leave_balance_for_consumption = flt(leave_balance.get("leave_balance_for_consumption"), precision)

    if leave_balance_for_consumption < doc.total_leave_days or not leave_balance_for_consumption:
        doc.show_insufficient_balance_message(leave_balance_for_consumption)


APPLICABLE_AFTER_MONTHS_FIELD = "custom_applicable_after_months"


def validate_applicable_after_months(doc, method=None):
    """doc_events hook: Leave Application -> validate

    A leave type with "Applicable After (Months)" (Paid Leave: 6) can only be taken once the employee
    has completed that many months of service from the Date of Joining.
    """
    if not doc.leave_type or not doc.from_date:
        return
    months = cint(frappe.db.get_value("Leave Type", doc.leave_type, APPLICABLE_AFTER_MONTHS_FIELD))
    if months <= 0:
        return

    date_of_joining = frappe.db.get_value("Employee", doc.employee, "date_of_joining")
    if not date_of_joining:
        return

    eligible_from = getdate(add_months(date_of_joining, months))
    if getdate(doc.from_date) < eligible_from:
        frappe.throw(
            _("{0} can be used only after {1} months of service from the Date of Joining ({2}). {3} is eligible from {4}.").format(
                frappe.bold(doc.leave_type),
                months,
                formatdate(date_of_joining),
                frappe.bold(doc.employee_name or doc.employee),
                frappe.bold(formatdate(eligible_from)),
            ),
            title=_("Not Eligible for {0} Yet").format(doc.leave_type),
        )
