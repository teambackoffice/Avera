import frappe
from frappe.utils import add_days, date_diff, flt, getdate

from avera.leave_policy_scheduler import get_anniversary_date

SICK_LEAVE_TYPE = "Sick Leave"
DEDUCTION_COMPONENT = "Sick Leave Deduction"

# (start_day, end_day, deduction_fraction) within a service year
SICK_LEAVE_TIERS = [
    (0, 15, 0.0),   # first 15 days: full pay
    (15, 45, 0.5),  # next 30 days: half pay
    (45, 90, 1.0),  # next 45 days: no pay
]


def get_service_year_start(date_of_joining, date):
    """Last joining-date anniversary on or before the date: sick leave restarts at 90 days on it."""
    date = getdate(date)
    start = get_anniversary_date(date_of_joining, date.year)
    if start > date:
        start = get_anniversary_date(date_of_joining, date.year - 1)
    return start


def get_sick_leave_days(employee, from_date, to_date):
    """{date: days} for every calendar day of approved Sick Leave between the dates, holidays and
    weekly offs included; 0.5 on a half day."""
    from_date, to_date = getdate(from_date), getdate(to_date)
    days = {}
    for leave in frappe.get_all(
        "Leave Application",
        filters={
            "employee": employee,
            "leave_type": SICK_LEAVE_TYPE,
            "status": "Approved",
            "docstatus": 1,
            "from_date": ("<=", to_date),
            "to_date": (">=", from_date),
        },
        fields=["from_date", "to_date", "half_day", "half_day_date"],
    ):
        half_day_date = getdate(leave.half_day_date or leave.from_date) if leave.half_day else None
        for i in range(date_diff(leave.to_date, leave.from_date) + 1):
            day = getdate(add_days(leave.from_date, i))
            if from_date <= day <= to_date:
                days[day] = 0.5 if day == half_day_date else 1.0
    return days


def get_deduction_fraction_days(used, days):
    """Split `days` taken after `used` days of the service year into [(days, deduction_fraction)]."""
    split = []
    for start, end, fraction in SICK_LEAVE_TIERS:
        in_tier = min(used + days, end) - max(used, start)
        if in_tier > 0:
            split.append((in_tier, fraction))
    return split


def apply_sick_leave_deduction(doc, method):
    """Salary Slip validate: deduct pay for this slip's sick leave days by their place in the
    service year (counted cumulatively from the joining anniversary, continuous or not)."""
    doc.set("deductions", [d for d in doc.deductions if d.salary_component != DEDUCTION_COMPONENT])

    date_of_joining = frappe.db.get_value("Employee", doc.employee, "date_of_joining")
    if not date_of_joining:
        doc.calculate_net_pay()
        return

    start_date, end_date = getdate(doc.start_date), getdate(doc.end_date)
    sick_days = get_sick_leave_days(
        doc.employee, get_service_year_start(date_of_joining, start_date), end_date
    )

    daily_rate = flt(doc.gross_pay) / 30
    deduction = 0.0
    used, service_year = 0.0, None
    for day in sorted(sick_days):
        year_start = get_service_year_start(date_of_joining, day)
        if year_start != service_year:
            service_year, used = year_start, 0.0

        if day >= start_date:
            for days, fraction in get_deduction_fraction_days(used, sick_days[day]):
                deduction += days * daily_rate * fraction
        used += sick_days[day]

    if deduction > 0:
        doc.append("deductions", {"salary_component": DEDUCTION_COMPONENT, "amount": deduction})
    doc.calculate_net_pay()
