import frappe
from frappe.utils import flt

# (start_day, end_day, deduction_fraction)
SICK_LEAVE_TIERS = [
    (0, 15, 0.0),   # first 15 days: full pay
    (15, 45, 0.5),  # next 30 days: half pay
    (45, 90, 1.0),  # next 45 days: no pay
]


def get_sick_days_used_before(employee, upto_date, cycle_start_date):
    result = frappe.db.sql("""
        SELECT COALESCE(SUM(total_leave_days), 0) as days
        FROM `tabLeave Application`
        WHERE employee = %s
          AND leave_type = 'Sick Leave'
          AND status = 'Approved'
          AND from_date >= %s AND from_date < %s
    """, (employee, cycle_start_date, upto_date), as_dict=True)
    return flt(result[0].days) if result else 0


def apply_sick_leave_deduction(doc, method):
    sick_days_this_slip = frappe.db.sql("""
        SELECT COALESCE(SUM(total_leave_days), 0) as days
        FROM `tabLeave Application`
        WHERE employee = %s AND leave_type = 'Sick Leave'
          AND status = 'Approved'
          AND from_date >= %s AND to_date <= %s
    """, (doc.employee, doc.start_date, doc.end_date), as_dict=True)[0].days

    if not sick_days_this_slip:
        return

    allocation = frappe.db.get_value(
        "Leave Allocation",
        {"employee": doc.employee, "leave_type": "Sick Leave", "docstatus": 1,
         "from_date": ("<=", doc.start_date), "to_date": (">=", doc.start_date)},
        "from_date"
    )
    if not allocation:
        return

    already_used = get_sick_days_used_before(doc.employee, doc.start_date, allocation)

    daily_basic = flt(doc.gross_pay) / 30
    remaining = flt(sick_days_this_slip)
    cursor = already_used
    deduction = 0.0

    for start, end, fraction in SICK_LEAVE_TIERS:
        if remaining <= 0:
            break
        if cursor >= end:
            continue
        days_in_tier = min(remaining, end - max(cursor, start))
        deduction += days_in_tier * daily_basic * fraction
        cursor += days_in_tier
        remaining -= days_in_tier

    if deduction > 0:
        doc.append("deductions", {
            "salary_component": "Sick Leave Deduction",
            "amount": deduction
        })
        doc.calculate_net_pay()