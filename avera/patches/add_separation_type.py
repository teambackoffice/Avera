from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

from avera.payroll.employee_exit import SEPARATION_TYPE_FIELD, SEPARATION_TYPES


def execute():
	options = "\n" + "\n".join(SEPARATION_TYPES)
	create_custom_fields(
		{
			"Employee Separation": [
				{
					"fieldname": SEPARATION_TYPE_FIELD,
					"fieldtype": "Select",
					"label": "Employee Separation Type",
					"options": options,
					"insert_after": "employee_name",
					"reqd": 1,
					"in_list_view": 1,
					"in_standard_filter": 1,
				}
			],
			"Employee": [
				{
					"fieldname": SEPARATION_TYPE_FIELD,
					"fieldtype": "Select",
					"label": "Separation Type",
					"options": options,
					"insert_after": "status",
					"read_only": 1,
					"no_copy": 1,
					"depends_on": 'eval:doc.status == "Left"',
					"description": "Set from the Employee Separation when the Gratuity is submitted",
				}
			],
		},
		update=True,
	)
