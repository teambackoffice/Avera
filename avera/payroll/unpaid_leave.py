import frappe
from frappe.utils import flt


def apply_unpaid_leave_deduction(doc, method):
    """Deducts pay for approved 'Unpaid Leave' applications overlapping
    this Salary Slip's period. Runs on Salary Slip validate."""

    if frappe.db.get_value("Leave Type", "Unpaid Leave", "is_lwp"):
        # HRMS already reduces payment days for LWP leave types;
        # deducting here as well would charge the same days twice.
        return

    unpaid_days = frappe.db.sql("""
        SELECT COALESCE(SUM(total_leave_days), 0) as days
        FROM `tabLeave Application`
        WHERE employee = %s
          AND leave_type = 'Unpaid Leave'
          AND status = 'Approved'
          AND from_date <= %s AND to_date >= %s
    """, (doc.employee, doc.end_date, doc.start_date), as_dict=True)[0].days

    if not unpaid_days:
        return

    daily_rate = flt(doc.gross_pay) / 30
    deduction_amount = daily_rate * flt(unpaid_days)

    doc.append("deductions", {
        "salary_component": "Unpaid Leave Deduction",
        "amount": deduction_amount
    })
    doc.calculate_net_pay()
