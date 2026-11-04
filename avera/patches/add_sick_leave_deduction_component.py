import frappe

from avera.payroll.sick_leave import DEDUCTION_COMPONENT


def execute():
    """avera.payroll.sick_leave adds this deduction to the Salary Slip; the amount is already per day,
    so it must not be prorated again by payment days."""
    if frappe.db.exists("Salary Component", DEDUCTION_COMPONENT):
        return

    frappe.get_doc(
        {
            "doctype": "Salary Component",
            "salary_component": DEDUCTION_COMPONENT,
            "salary_component_abbr": "SLD",
            "type": "Deduction",
            "depends_on_payment_days": 0,
        }
    ).insert(ignore_permissions=True)
