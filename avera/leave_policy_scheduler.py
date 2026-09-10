import frappe
from frappe.utils import add_days, add_months, getdate, today


JOINING_DATE_LEAVE_TYPES = {
    "Unpaid Leave": 120,
    "Sick Leave": 90,
}


def get_policy_for_leave_type(leave_type, expected_days):
    policies = frappe.get_all(
        "Leave Policy Detail",
        filters={"leave_type": leave_type, "annual_allocation": expected_days},
        fields=["parent"],
    )
    policy_names = list({row.parent for row in policies})

    if not policy_names:
        frappe.log_error(
            f"No Leave Policy found with {leave_type} = {expected_days} days",
            "UAE Joining-Date Leave Scheduler",
        )
        return None

    if len(policy_names) > 1:
        frappe.log_error(
            f"Multiple Leave Policies found with {leave_type} = {expected_days} days:\n"
            + "\n".join(policy_names),
            "UAE Joining-Date Leave Scheduler",
        )
        return None

    return policy_names[0]


def get_anniversary_date(date_of_joining, year):
    doj = getdate(date_of_joining)
    try:
        return doj.replace(year=year)
    except ValueError:
        return doj.replace(year=year, month=2, day=28)


def create_joining_date_anniversary_assignments():
    """
    For every Joining-Date leave type (Unpaid Leave, Sick Leave),
    create the current cycle's Leave Policy Assignment for every
    active employee whose anniversary cycle has started.
    """

    current_date = getdate(today())

    employees = frappe.get_all(
        "Employee",
        filters={"status": "Active", "date_of_joining": ["is", "set"]},
        fields=["name", "date_of_joining"],
    )

    for leave_type, expected_days in JOINING_DATE_LEAVE_TYPES.items():
        policy = get_policy_for_leave_type(leave_type, expected_days)
        if not policy:
            continue

        for employee in employees:
            doj = getdate(employee.date_of_joining)
            anniversary = get_anniversary_date(doj, current_date.year)

            if anniversary > current_date:
                anniversary = get_anniversary_date(doj, current_date.year - 1)

            period_end = add_days(add_months(anniversary, 12), -1)

            existing = frappe.db.exists(
                "Leave Policy Assignment",
                {
                    "employee": employee.name,
                    "leave_policy": policy,
                    "effective_from": anniversary,
                    "effective_to": period_end,
                    "docstatus": 1,
                },
            )

            if existing:
                continue

            assignment = frappe.get_doc(
                {
                    "doctype": "Leave Policy Assignment",
                    "employee": employee.name,
                    "leave_policy": policy,
                    "assignment_based_on": "Joining Date",
                    "effective_from": anniversary,
                    "effective_to": period_end,
                    "carry_forward": 0,
                }
            )

            assignment.insert(ignore_permissions=True)
            assignment.submit()
            frappe.db.commit()

            frappe.logger("avera").info(
                f"Created {leave_type} Assignment {assignment.name} "
                f"for {employee.name}: {anniversary} → {period_end}"
            )