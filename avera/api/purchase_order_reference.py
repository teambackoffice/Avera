import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

FIELDNAME = "custom_purchase_order"


def setup_purchase_order_reference_fields():
	field = {
		"fieldname": FIELDNAME,
		"fieldtype": "Link",
		"options": "Purchase Order",
		"label": "Purchase Order",
		"read_only": 1,
		"no_copy": 1,
		"in_list_view": 1,
		"in_standard_filter": 1,
		"in_global_search": 1,
	}
	create_custom_fields(
		{
			"Purchase Receipt": [{**field, "insert_after": "supplier_name"}],
			"Purchase Invoice": [{**field, "insert_after": "supplier_name"}],
			"Quality Inspection": [{**field, "insert_after": "reference_name"}],
		},
		update=True,
	)


def _first(names):
	# a Link holds one value: rows from several Purchase Orders show the first one
	return next((n for n in names if n), None)


def set_purchase_order_from_items(doc, method=None):
	"""Purchase Receipt / Purchase Invoice: show the source Purchase Order(s) of the item rows."""
	names = []
	for item in doc.items:
		if item.get("purchase_order"):
			names.append(item.purchase_order)
		elif item.get("purchase_receipt"):
			# Purchase Invoice made from a Purchase Receipt row without a PO link
			names.append(frappe.db.get_value("Purchase Receipt", item.purchase_receipt, FIELDNAME))
	doc.set(FIELDNAME, _first(names))


def set_purchase_order_from_reference(doc, method=None):
	"""Quality Inspection: take the Purchase Order from the referenced receipt/invoice row."""
	if doc.reference_type in ("Purchase Receipt", "Purchase Invoice") and doc.reference_name:
		doc.set(FIELDNAME, _get_reference_purchase_order(doc))


def _get_reference_purchase_order(qi):
	value = None
	if qi.child_row_reference:
		value = frappe.db.get_value(f"{qi.reference_type} Item", qi.child_row_reference, "purchase_order")
	return value or frappe.db.get_value(qi.reference_type, qi.reference_name, FIELDNAME)


def backfill_purchase_order_reference():
	for doctype in ("Purchase Receipt", "Purchase Invoice"):
		rows = frappe.get_all(
			f"{doctype} Item",
			filters={"purchase_order": ["is", "set"], "parenttype": doctype},
			fields=["parent", "purchase_order"],
			order_by="parent, idx",
		)
		by_parent = {}
		for row in rows:
			by_parent.setdefault(row.parent, []).append(row.purchase_order)
		for parent, names in by_parent.items():
			frappe.db.set_value(doctype, parent, FIELDNAME, _first(names), update_modified=False)

	for qi in frappe.get_all(
		"Quality Inspection",
		filters={"reference_type": ["in", ["Purchase Receipt", "Purchase Invoice"]]},
		fields=["name", "reference_type", "reference_name", "child_row_reference"],
	):
		if qi.reference_name and (value := _get_reference_purchase_order(qi)):
			frappe.db.set_value("Quality Inspection", qi.name, FIELDNAME, value, update_modified=False)
