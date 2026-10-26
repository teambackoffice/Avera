import frappe
from frappe.utils import flt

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
