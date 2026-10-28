import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
from frappe.utils import flt

FIELDNAME = "custom_product_cost"


def setup_product_cost_field():
	create_custom_fields(
		{
			"Item": [
				{
					"fieldname": FIELDNAME,
					"fieldtype": "Currency",
					"label": "Product Cost",
					"description": "Last Purchase Rate + Landed Cost Voucher amount per unit of the latest Purchase Receipt. Auto-updated.",
					"read_only": 1,
					"no_copy": 1,
					"insert_after": "last_purchase_rate",
				}
			]
		},
		update=True,
	)


def get_landed_cost_per_unit(item_code):
	"""Landed cost per stock unit on the item's latest submitted Purchase Receipt."""
	row = frappe.db.sql(
		"""
		select pri.landed_cost_voucher_amount, pri.stock_qty
		from `tabPurchase Receipt Item` pri
		join `tabPurchase Receipt` pr on pr.name = pri.parent
		where pri.item_code = %s and pr.docstatus = 1 and pr.is_return = 0
		order by pr.posting_date desc, pr.posting_time desc, pr.creation desc
		limit 1
		""",
		item_code,
		as_dict=True,
	)
	if not row or not flt(row[0].stock_qty):
		return 0.0
	return flt(row[0].landed_cost_voucher_amount) / flt(row[0].stock_qty)


def update_product_cost(item_codes):
	if not frappe.get_meta("Item").has_field(FIELDNAME):
		return
	for item_code in set(filter(None, item_codes)):
		last_purchase_rate = flt(frappe.db.get_value("Item", item_code, "last_purchase_rate"))
		product_cost = flt(last_purchase_rate + get_landed_cost_per_unit(item_code), 2)
		frappe.db.set_value("Item", item_code, FIELDNAME, product_cost, update_modified=False)


def update_product_cost_from_doc(doc, method=None):
	"""Purchase Order / Receipt / Invoice and Landed Cost Voucher submit or cancel: the last purchase
	rate (set by ERPNext before doc_events run) or the landed cost changed for these items."""
	update_product_cost(row.item_code for row in doc.get("items") or [])


def backfill_product_cost():
	update_product_cost(frappe.get_all("Item", filters={"is_purchase_item": 1}, pluck="name"))
