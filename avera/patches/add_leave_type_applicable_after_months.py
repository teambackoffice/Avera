import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

from avera.overrides.leave_application import APPLICABLE_AFTER_MONTHS_FIELD


def execute():
    create_custom_fields(
        {
            "Leave Type": [
                {
                    "fieldname": APPLICABLE_AFTER_MONTHS_FIELD,
                    "fieldtype": "Int",
                    "label": "Applicable After (Months)",
                    "insert_after": "applicable_after",
                    "description": "Can be used only after this many months of service from the Date of Joining",
                }
            ]
        },
        update=True,
    )
    # Paid Leave: usable only after 6 months of continuous service
    if frappe.db.exists("Leave Type", "Paid Leave"):
        frappe.db.set_value("Leave Type", "Paid Leave", APPLICABLE_AFTER_MONTHS_FIELD, 6)
