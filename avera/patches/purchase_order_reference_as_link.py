import frappe

from avera.api.purchase_order_reference import FIELDNAME
from avera.patches.add_purchase_order_reference import execute as _execute


def execute():
	# field changed from Data (comma separated) to a Link to Purchase Order; fieldtype cannot change in place
	for name in frappe.get_all("Custom Field", {"fieldname": FIELDNAME, "fieldtype": "Data"}, pluck="name"):
		frappe.delete_doc("Custom Field", name, ignore_permissions=True)
	_execute()
