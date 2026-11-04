import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

from avera.avera.doctype.supplier_warranty_claim.supplier_warranty_claim import (
	CLAIM_FIELD,
	REPLACE_ITEMS,
	SCRAP_WAREHOUSE_NAME,
	get_scrap_warehouse,
)


def execute():
	"""Supplier Warranty Claim: its link on Stock Entry, the "Replace Items" Stock Entry Type
	(a Material Receipt) and a Scrap Warehouse per company."""
	frappe.reload_doc("avera", "doctype", "supplier_warranty_claim_item")
	frappe.reload_doc("avera", "doctype", "supplier_warranty_claim")

	create_custom_fields(
		{
			"Stock Entry": [
				{
					"fieldname": CLAIM_FIELD,
					"fieldtype": "Link",
					"options": "Supplier Warranty Claim",
					"label": "Supplier Warranty Claim",
					"insert_after": "custom_warranty_claim"
					if frappe.get_meta("Stock Entry").has_field("custom_warranty_claim")
					else "company",
					"read_only": 1,
					"no_copy": 1,
					"in_standard_filter": 1,
				}
			]
		},
		update=True,
	)

	if not frappe.db.exists("Stock Entry Type", REPLACE_ITEMS):
		frappe.get_doc({"doctype": "Stock Entry Type", "name": REPLACE_ITEMS, "purpose": "Material Receipt"}).insert(
			ignore_permissions=True
		)

	for company in frappe.get_all("Company", pluck="name"):
		if get_scrap_warehouse(company):
			continue
		parent = frappe.db.get_value("Warehouse", {"company": company, "is_group": 1, "parent_warehouse": ("is", "not set")})
		frappe.get_doc(
			{"doctype": "Warehouse", "warehouse_name": SCRAP_WAREHOUSE_NAME, "company": company, "parent_warehouse": parent}
		).insert(ignore_permissions=True)

	# Warranty records from Purchase Receipts were saved without their supplier
	frappe.db.sql(
		"""update `tabWarranty` w join `tabPurchase Receipt` pr on pr.name = w.custom_purchase_receipt
		set w.supplier = pr.supplier where ifnull(w.supplier, '') = ''"""
	)
