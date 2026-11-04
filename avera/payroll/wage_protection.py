import frappe
from frappe.utils import flt

MAX_DEDUCTION_FRACTION = 0.5  # UAE Wage Protection: deductions capped at 50% of gross pay

# pay not earned for leave days (sick leave half / no pay, unpaid leave) is not a deduction
# from earned wages, so the leave policies apply in full whatever the cap
LEAVE_PAY_COMPONENTS = {"Sick Leave Deduction", "Unpaid Leave Deduction"}


def enforce_deduction_cap(doc, method):
    """Runs on Salary Slip validate — AFTER other deduction hooks have
    already appended their rows, so this sees the final total."""

    gross_pay = flt(doc.gross_pay)
    total_deductions = sum(
        flt(d.amount) for d in doc.deductions if d.salary_component not in LEAVE_PAY_COMPONENTS
    )

    if gross_pay and total_deductions > MAX_DEDUCTION_FRACTION * gross_pay:
        frappe.throw(
            frappe._(
                "Total deductions ({0}) exceed 50% of gross pay ({1}) for {2}, "
                "violating UAE Wage Protection rules (Article 25). "
                "Please review deductions before submitting this Salary Slip."
            ).format(
                frappe.bold(round(total_deductions, 2)),
                frappe.bold(round(gross_pay, 2)),
                frappe.bold(doc.employee_name),
            ),
            title=frappe._("Wage Protection Cap Exceeded"),
        )