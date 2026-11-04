import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

from avera.payroll.employee_exit import FINAL_SLIP_FIELD


def execute():
	create_custom_fields(
		{
			"Salary Slip": [
				{
					"fieldname": FINAL_SLIP_FIELD,
					"fieldtype": "Check",
					"label": "Final Salary Slip",
					"insert_after": "end_date",
					"read_only": 1,
					"no_copy": 1,
					"in_standard_filter": 1,
					"description": "Set when the employee's relieving date falls in this period",
				}
			]
		},
		update=True,
	)

	# requests raised before the Reporting Manager step were waiting for HR
	frappe.db.set_value("Resignation Request", {"status": "Pending"}, "status", "Pending HR Review", update_modified=False)
