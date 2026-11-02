import frappe
from frappe.utils import add_days, add_months, getdate, today

from avera.overrides.leave_policy_assignment import get_applicable_after_months


# Leave types that run on each employee's own joining-date anniversary cycle, for the whole
# employment (until resignation / termination), with their annual days.
JOINING_DATE_LEAVE_TYPES = {
    "Unpaid Leave": 120,
    "Sick Leave": 90,
    # earned 2.5 days a month on the joining-date day (Leave Type "Paid Leave")
    "Paid Leave": 30,
}

# unused days carry forward into the next cycle, so the balance keeps running
CARRY_FORWARD_LEAVE_TYPES = {"Paid Leave"}

# AVERA Settings field with the policy to use for each leave type
POLICY_SETTINGS = {
    "Paid Leave": "paid_leave_policy",
    "Sick Leave": "sick_leave_policy",
    "Unpaid Leave": "unpaid_leave_policy",
}


def is_auto_assign_enabled():
    from avera.avera.doctype.avera_settings.avera_settings import get_settings

    return bool(get_settings().get("enable_leave_policy_auto_assign"))


def get_policy_for_leave_type(leave_type, expected_days):
    """The Leave Policy for this leave type: the one chosen in AVERA Settings, else the submitted one
    with the expected days, else the only one."""
    from avera.avera.doctype.avera_settings.avera_settings import get_settings

    if policy := get_settings().get(POLICY_SETTINGS.get(leave_type)):
        return policy

    rows = frappe.get_all(
        "Leave Policy Detail",
        filters={"leave_type": leave_type, "parenttype": "Leave Policy", "docstatus": 1},
        fields=["parent", "annual_allocation"],
    )
    exact = list({row.parent for row in rows if row.annual_allocation == expected_days})
    policy_names = exact or list({row.parent for row in rows})

    if not policy_names:
        frappe.log_error(
            title="UAE Joining-Date Leave Scheduler",
            message=f"No Leave Policy found with {leave_type}",
        )
        return None

    if len(policy_names) > 1:
        frappe.log_error(
            title="UAE Joining-Date Leave Scheduler",
            message=f"Multiple Leave Policies found with {leave_type} = {expected_days} days:\n"
            + "\n".join(policy_names),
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
    Daily: for every Joining-Date leave type (Unpaid, Sick and Paid Leave), create the
    current cycle's Leave Policy Assignment for every active employee whose
    anniversary cycle has started. Only when enabled in AVERA Settings.
    """
    if not is_auto_assign_enabled():
        return

    employees = frappe.get_all(
        "Employee",
        filters={"status": "Active", "date_of_joining": ["is", "set"]},
        fields=["name", "date_of_joining", "relieving_date"],
    )
    assign_anniversary_leaves(employees, commit=True)


def assign_anniversary_leaves(employees, commit=False):
    """
    Create the current anniversary cycle's assignment of each Joining-Date leave type for these
    employees. With commit (the scheduler), each one is committed and a failure is logged and
    skipped; without it (a new Employee), a failure is raised.
    """
    current_date = getdate(today())

    for leave_type, expected_days in JOINING_DATE_LEAVE_TYPES.items():
        policy = get_policy_for_leave_type(leave_type, expected_days)
        if not policy:
            continue
        # e.g. Paid Leave: only once the months of service are completed
        months = get_applicable_after_months(policy).get(leave_type, 0)

        for employee in employees:
            doj = getdate(employee.date_of_joining)
            if doj > current_date:
                # not joined yet: the first cycle starts on the joining date
                continue

            if months and current_date < getdate(add_months(doj, months)):
                # not eligible yet; assigned by this job once the months are completed
                continue

            anniversary = get_anniversary_date(doj, current_date.year)

            if anniversary > current_date:
                anniversary = get_anniversary_date(doj, current_date.year - 1)

            if employee.relieving_date and getdate(employee.relieving_date) < anniversary:
                # resigned / terminated before this cycle
                continue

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
                    "carry_forward": 1 if leave_type in CARRY_FORWARD_LEAVE_TYPES else 0,
                }
            )

            if not commit:
                assignment.insert(ignore_permissions=True)
                assignment.submit()
                continue

            try:
                assignment.insert(ignore_permissions=True)
                assignment.submit()
                frappe.db.commit()
            except Exception:
                frappe.db.rollback()
                # the traceback (the reason) is recorded as the message
                frappe.log_error(
                    title=f"Could not assign {leave_type} to {employee.name} for {anniversary} → {period_end}"
                )
                continue

            frappe.logger("avera").info(
                f"Created {leave_type} Assignment {assignment.name} "
                f"for {employee.name}: {anniversary} → {period_end}"
            )


def catch_up_missed_earned_leaves():
    """
    Daily: HRMS credits an earned leave (Paid Leave +2.5) only when its job runs on that exact
    joining-date day. Credit any past day it missed (e.g. the server was down), dated that day.
    """
    from hrms.hr.utils import (
        get_annual_allocation_from_policy,
        get_earned_leaves,
        update_previous_leave_allocation,
    )

    current_date = getdate(today())
    for leave_type in get_earned_leaves():
        missed = frappe.db.sql(
            """
            select sch.name as row_name, sch.allocation_date, sch.number_of_leaves,
                la.name, la.leave_policy
            from `tabEarned Leave Schedule` sch
            join `tabLeave Allocation` la on la.name = sch.parent
            join `tabEmployee` emp on emp.name = la.employee
            where la.leave_type = %(leave_type)s and la.docstatus = 1 and emp.status != 'Left'
                and sch.is_allocated = 0 and sch.attempted = 0 and sch.allocation_date < %(today)s
            order by la.name, sch.allocation_date
            """,
            {"leave_type": leave_type.name, "today": current_date},
            as_dict=True,
        )
        for row in missed:
            try:
                update_previous_leave_allocation(
                    row,
                    get_annual_allocation_from_policy(row, leave_type),
                    leave_type,
                    row.number_of_leaves,
                    getdate(row.allocation_date),
                )
                frappe.db.commit()
            except Exception:
                frappe.db.rollback()
                frappe.log_error(
                    title=f"Could not credit missed {leave_type.name} of {row.allocation_date} to {row.name}",
                    reference_doctype="Leave Allocation",
                    reference_name=row.name,
                )
                frappe.db.set_value(
                    "Earned Leave Schedule", row.row_name, {"attempted": 1, "failed": 1}, update_modified=False
                )
                frappe.db.commit()
