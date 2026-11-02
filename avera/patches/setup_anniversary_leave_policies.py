import frappe

from avera.leave_policy_scheduler import JOINING_DATE_LEAVE_TYPES

PAID_LEAVE = "Paid Leave"
POLICY_TITLES = {"Paid Leave": "UAE Paid Leave Policy", "Sick Leave": "UAE Sick Leave Policy", "Unpaid Leave": "UAE Unpaid Leave Policy"}


def execute():
    """Paid Leave earns 2.5 days a month on the joining-date day and carries forward without limit;
    every joining-date leave type needs a submitted Leave Policy (avera.leave_policy_scheduler)."""
    paid = frappe.get_doc("Leave Type", PAID_LEAVE) if frappe.db.exists("Leave Type", PAID_LEAVE) else frappe.new_doc("Leave Type")
    paid.update(
        {
            "leave_type_name": PAID_LEAVE,
            "is_earned_leave": 1,
            "earned_leave_frequency": "Monthly",
            "allocate_on_day": "Date of Joining",
            "rounding": "",
            "is_carry_forward": 1,
            "maximum_carry_forwarded_leaves": 0,
            "expire_carry_forwarded_leaves_after_days": 0,
            "is_lwp": 0,
        }
    )
    paid.save(ignore_permissions=True)

    for leave_type, days in JOINING_DATE_LEAVE_TYPES.items():
        if not frappe.db.exists("Leave Type", leave_type):
            continue
        has_policy = frappe.db.exists(
            "Leave Policy Detail", {"leave_type": leave_type, "parenttype": "Leave Policy", "docstatus": 1}
        )
        if has_policy:
            continue
        frappe.get_doc(
            {
                "doctype": "Leave Policy",
                "title": POLICY_TITLES[leave_type],
                "leave_policy_details": [{"leave_type": leave_type, "annual_allocation": days}],
            }
        ).insert(ignore_permissions=True).submit()
