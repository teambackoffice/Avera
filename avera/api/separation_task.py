"""Tasks created by an Employee Separation are only for the users they are assigned to.

HRMS creates one Task per separation activity and assigns it to the activity's user (or the
users of its role). Without this, every HR User / System Manager / Projects User can open and
complete anyone's separation task. Other tasks are untouched.
"""

import frappe

# Oversee every separation, so they still see all of its tasks
SEPARATION_TASK_ADMINS = ("HR Manager",)


def _sees_all(user):
    return user == "Administrator" or bool(set(SEPARATION_TASK_ADMINS) & set(frappe.get_roles(user)))


def get_permission_query_conditions(user=None, doctype=None):
    user = user or frappe.session.user
    if _sees_all(user):
        return ""
    user = frappe.db.escape(user)
    return f"""(
        ifnull(`tabTask`.project, '') = ''
        or `tabTask`.project not in (
            select project from `tabEmployee Separation` where ifnull(project, '') != '')
        or `tabTask`.name in (
            select reference_name from `tabToDo`
            where reference_type = 'Task' and allocated_to = {user} and status != 'Cancelled')
        or `tabTask`.name in (
            select task from `tabEmployee Boarding Activity`
            where parenttype = 'Employee Separation' and user = {user})
    )"""


def has_permission(doc, ptype=None, user=None, debug=False):
    user = user or frappe.session.user
    if doc.is_new() or not doc.project or _sees_all(user):
        return True
    if not frappe.db.exists("Employee Separation", {"project": doc.project}):
        return True
    return is_assigned(doc.name, user)


def is_assigned(task, user):
    # Closed ToDos count: completing a task closes its ToDo and empties _assign
    if frappe.db.exists(
        "ToDo",
        {"reference_type": "Task", "reference_name": task, "allocated_to": user, "status": ("!=", "Cancelled")},
    ):
        return True
    return bool(
        frappe.db.exists(
            "Employee Boarding Activity",
            {"parenttype": "Employee Separation", "task": task, "user": user},
        )
    )
