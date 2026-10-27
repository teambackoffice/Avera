import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

FIELDNAME = "custom_sales_order"
# Sales Order link on the item rows of each doctype
ITEM_SO_FIELD = {"Delivery Note": "against_sales_order", "Sales Invoice": "sales_order"}


def setup_sales_order_reference_fields():
	field = {
		"fieldname": FIELDNAME,
		"fieldtype": "Link",
		"options": "Sales Order",
		"label": "Sales Order",
		"read_only": 1,
		"no_copy": 1,
		"in_list_view": 1,
		"in_standard_filter": 1,
		"in_global_search": 1,
	}
	create_custom_fields(
		{
			"Delivery Note": [{**field, "insert_after": "customer_name"}],
			"Sales Invoice": [{**field, "insert_after": "customer_name"}],
			"Quality Inspection": [{**field, "insert_after": "custom_purchase_order"}],
		},
		update=True,
	)


def _first(names):
	# a Link holds one value: rows from several Sales Orders show the first one
	return next((n for n in names if n), None)


def set_sales_order_from_items(doc, method=None):
	"""Delivery Note / Sales Invoice: show the source Sales Order of the item rows."""
	so_field = ITEM_SO_FIELD[doc.doctype]
	names = []
	for item in doc.items:
		if item.get(so_field):
			names.append(item.get(so_field))
		elif item.get("delivery_note"):
			# Sales Invoice made from a Delivery Note row without an SO link
			names.append(frappe.db.get_value("Delivery Note", item.delivery_note, FIELDNAME))
	doc.set(FIELDNAME, _first(names))


def set_sales_order_from_reference(doc, method=None):
	"""Quality Inspection: take the Sales Order from the referenced delivery note/invoice row."""
	if doc.reference_type in ITEM_SO_FIELD and doc.reference_name:
		doc.set(FIELDNAME, _get_reference_sales_order(doc))


def _get_reference_sales_order(qi):
	value = None
	if qi.child_row_reference:
		value = frappe.db.get_value(
			f"{qi.reference_type} Item", qi.child_row_reference, ITEM_SO_FIELD[qi.reference_type]
		)
	return value or frappe.db.get_value(qi.reference_type, qi.reference_name, FIELDNAME)


def backfill_sales_order_reference():
	for doctype, so_field in ITEM_SO_FIELD.items():
		rows = frappe.get_all(
			f"{doctype} Item",
			filters={so_field: ["is", "set"], "parenttype": doctype},
			fields=["parent", so_field],
			order_by="parent, idx",
		)
		by_parent = {}
		for row in rows:
			by_parent.setdefault(row.parent, []).append(row.get(so_field))
		for parent, names in by_parent.items():
			frappe.db.set_value(doctype, parent, FIELDNAME, _first(names), update_modified=False)

	for qi in frappe.get_all(
		"Quality Inspection",
		filters={"reference_type": ["in", list(ITEM_SO_FIELD)]},
		fields=["name", "reference_type", "reference_name", "child_row_reference"],
	):
		if qi.reference_name and (value := _get_reference_sales_order(qi)):
			frappe.db.set_value("Quality Inspection", qi.name, FIELDNAME, value, update_modified=False)
