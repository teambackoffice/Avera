import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

from avera.avera.doctype.supplier_warranty_claim.supplier_warranty_claim import CLAIM_ITEM_FIELD


def execute():
	"""Supplier Warranty Claim works from the Damaged Warehouse with Move to Scrap / Replace / Create
	Stock Entry: new fields, the claim row on Stock Entry rows, and the new statuses."""
	frappe.reload_doc("avera", "doctype", "supplier_warranty_claim_item")
	frappe.reload_doc("avera", "doctype", "supplier_warranty_claim")

	create_custom_fields(
		{
			"Stock Entry Detail": [
				{
					"fieldname": CLAIM_ITEM_FIELD,
					"fieldtype": "Data",
					"label": "Supplier Warranty Claim Item",
					"insert_after": "item_code",
					"hidden": 1,
					"read_only": 1,
					"no_copy": 1,
					"print_hide": 1,
				}
			]
		},
		update=True,
	)

	frappe.db.sql("update `tabSupplier Warranty Claim` set status = 'In Progress' where status = 'Open'")
	frappe.db.sql("update `tabSupplier Warranty Claim` set status = 'Completed' where status = 'Replaced'")
	frappe.db.sql(
		"""update `tabSupplier Warranty Claim Item` set row_status = 'Pending'
		where ifnull(row_status, '') = ''"""
	)
