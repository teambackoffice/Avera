"""Customer warranty replacement flow on ERPNext's Warranty Claim.

Issue (website ticket) -> Warranty Claim -> receive the defective unit into the damaged warehouse
and inspect it (Quality Inspection on that Stock Entry) -> replacement Delivery Note from the store
-> Debit Note on the supplier's Purchase Invoice when the supplier warranty is still valid.
"""

import frappe
from frappe import _
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
from frappe.custom.doctype.property_setter.property_setter import make_property_setter
from frappe.model.mapper import get_mapped_doc
from frappe.utils import formatdate, get_link_to_form, getdate, now_datetime, nowdate, nowtime, strip_html

from avera.api.default_warehouse import get_default_source_warehouse

WARRANTY_CLAIM_STATUSES = "\nOpen\nInspecting\nReplacement Issued\nRejected\nWork In Progress\nClosed\nCancelled"
DAMAGED_WAREHOUSE_NAME = "Damaged Warehouse"
LINKED_DOCTYPES = ("Stock Entry", "Sales Order", "Delivery Note", "Purchase Invoice")


def setup_warranty_claim_fields():
	ro = {"read_only": 1, "no_copy": 1}
	create_custom_fields(
		{
			"Warranty Claim": [
				{"fieldname": "custom_issue", "fieldtype": "Link", "options": "Issue", "label": "Issue",
					"insert_after": "status", "no_copy": 1, "in_standard_filter": 1},
				{"fieldname": "custom_batch_no", "fieldtype": "Link", "options": "Batch", "label": "Batch No",
					"insert_after": "item_name", "fetch_from": "serial_no.batch_no", "fetch_if_empty": 1},
				{"fieldname": "custom_replacement_section", "fieldtype": "Section Break",
					"label": "Inspection & Replacement", "insert_after": "amc_expiry_date"},
				{"fieldname": "custom_damaged_warehouse", "fieldtype": "Link", "options": "Warehouse",
					"label": "Damaged Warehouse", "insert_after": "custom_replacement_section"},
				{"fieldname": "custom_damaged_stock_entry", "fieldtype": "Link", "options": "Stock Entry",
					"label": "Damaged Item Receipt", "insert_after": "custom_damaged_warehouse", **ro},
				{"fieldname": "custom_quality_inspection", "fieldtype": "Link", "options": "Quality Inspection",
					"label": "Quality Inspection", "insert_after": "custom_damaged_stock_entry", **ro},
				{"fieldname": "custom_replacement_column", "fieldtype": "Column Break",
					"insert_after": "custom_quality_inspection"},
				{"fieldname": "custom_store_warehouse", "fieldtype": "Link", "options": "Warehouse",
					"label": "Replacement From Warehouse", "insert_after": "custom_replacement_column"},
				{"fieldname": "custom_replacement_serial_no", "fieldtype": "Link", "options": "Serial No",
					"label": "Replacement Serial No", "insert_after": "custom_store_warehouse", **ro},
				{"fieldname": "custom_sales_order", "fieldtype": "Link", "options": "Sales Order",
					"label": "Replacement Sales Order", "insert_after": "custom_replacement_serial_no", **ro},
				{"fieldname": "custom_delivery_note", "fieldtype": "Link", "options": "Delivery Note",
					"label": "Replacement Delivery Note", "insert_after": "custom_sales_order", **ro},
				{"fieldname": "custom_supplier_warranty_section", "fieldtype": "Section Break",
					"label": "Supplier Warranty", "insert_after": "custom_delivery_note"},
				{"fieldname": "custom_supplier", "fieldtype": "Link", "options": "Supplier", "label": "Supplier",
					"insert_after": "custom_supplier_warranty_section", **ro},
				{"fieldname": "custom_purchase_receipt", "fieldtype": "Link", "options": "Purchase Receipt",
					"label": "Purchase Receipt", "insert_after": "custom_supplier", **ro},
				{"fieldname": "custom_purchase_invoice", "fieldtype": "Link", "options": "Purchase Invoice",
					"label": "Purchase Invoice", "insert_after": "custom_purchase_receipt", **ro},
				{"fieldname": "custom_supplier_warranty_column", "fieldtype": "Column Break",
					"insert_after": "custom_purchase_invoice"},
				{"fieldname": "custom_supplier_warranty_expiry_date", "fieldtype": "Date",
					"label": "Supplier Warranty Expiry Date", "insert_after": "custom_supplier_warranty_column", **ro},
				{"fieldname": "custom_supplier_warranty_status", "fieldtype": "Select",
					"options": "\nValid\nExpired\nNot Found", "label": "Supplier Warranty Status",
					"insert_after": "custom_supplier_warranty_expiry_date", **ro},
				{"fieldname": "custom_debit_note", "fieldtype": "Link", "options": "Purchase Invoice",
					"label": "Supplier Debit Note", "insert_after": "custom_supplier_warranty_status", **ro},
			],
			**{
				doctype: [
					{"fieldname": "custom_warranty_claim", "fieldtype": "Link", "options": "Warranty Claim",
						"label": "Warranty Claim", "insert_after": "company", **ro}
				]
				for doctype in LINKED_DOCTYPES
			},
		},
		update=True,
	)
	make_property_setter("Warranty Claim", "status", "options", WARRANTY_CLAIM_STATUSES, "Text", validate_fields_for_doctype=False)


def ensure_damaged_warehouses():
	for company in frappe.get_all("Company", pluck="name"):
		if _get_damaged_warehouse(company):
			continue
		parent = frappe.db.get_value("Warehouse", {"company": company, "is_group": 1, "parent_warehouse": ("is", "not set")})
		frappe.get_doc(
			{"doctype": "Warehouse", "warehouse_name": DAMAGED_WAREHOUSE_NAME, "company": company, "parent_warehouse": parent}
		).insert(ignore_permissions=True)


def _get_damaged_warehouse(company):
	return frappe.db.get_value("Warehouse", {"company": company, "is_group": 0, "warehouse_name": DAMAGED_WAREHOUSE_NAME})


# ---------------------------------------------------------------- Issue -> Warranty Claim


@frappe.whitelist()
def make_warranty_claim(source_name, target_doc=None):
	def postprocess(source, target):
		target.status = "Open"
		target.complaint = source.description or source.subject
		target.complaint_raised_by = source.raised_by
		target.complaint_date = source.opening_date or nowdate()
		# the Product ID from the website form is the Serial No: the warranty check then runs from it
		if (product_id := (source.get("custom_product_id") or "").strip()) and frappe.db.exists("Serial No", product_id):
			target.serial_no = product_id

	return get_mapped_doc(
		"Issue",
		source_name,
		{"Issue": {"doctype": "Warranty Claim", "field_map": {"name": "custom_issue"}, "field_no_map": ["status", "naming_series"]}},
		target_doc,
		postprocess,
	)


# ---------------------------------------------------------------- warranty details (before_validate)


@frappe.whitelist()
def get_default_warehouses(company: str) -> dict:
	"""Damaged Warehouse and Replacement From Warehouse a new claim starts with."""
	return {
		"custom_damaged_warehouse": _get_damaged_warehouse(company),
		"custom_store_warehouse": get_default_source_warehouse(company),
	}


def set_warranty_details(doc, method=None):
	if doc.company:
		for field, warehouse in get_default_warehouses(doc.company).items():
			doc.set(field, doc.get(field) or warehouse)

	if not (doc.serial_no or (doc.item_code and doc.custom_batch_no)):
		return

	if doc.serial_no:
		doc.item_code = doc.item_code or frappe.db.get_value("Serial No", doc.serial_no, "item_code")
		doc.custom_batch_no = doc.custom_batch_no or frappe.db.get_value("Serial No", doc.serial_no, "batch_no")

	if warranty := _get_customer_warranty(doc):
		doc.customer = doc.customer or warranty.customer
		doc.warranty_expiry_date = warranty.warranty_expiry_date
		if warranty.warranty_expiry_date:
			on_date = getdate(doc.complaint_date or nowdate())
			in_warranty = getdate(warranty.warranty_expiry_date) >= on_date
			doc.warranty_amc_status = "Under Warranty" if in_warranty else "Out of Warranty"

	_set_supplier_warranty(doc)


def _get_customer_warranty(doc):
	"""avera Warranty record created when the unit was delivered."""
	filters = {"docstatus": ("<", 2), "custom_delivery_note": ("is", "set"), "item_code": doc.item_code}
	if doc.serial_no:
		filters["serial_no"] = doc.serial_no
	else:
		filters.update({"batch_no": doc.custom_batch_no, "customer": doc.customer})
	rows = frappe.get_all(
		"Warranty", filters=filters, fields=["customer", "warranty_expiry_date"], order_by="issue_date desc, creation desc", limit=1
	)
	return rows[0] if rows else None


def _set_supplier_warranty(doc):
	purchase = _get_purchase_voucher(doc)
	if not purchase:
		doc.custom_supplier_warranty_status = "Not Found"
		return

	voucher_type, voucher_no = purchase
	doc.custom_supplier = frappe.db.get_value(voucher_type, voucher_no, "supplier")
	if voucher_type == "Purchase Invoice":
		doc.custom_purchase_receipt = None
		doc.custom_purchase_invoice = voucher_no
	else:
		doc.custom_purchase_receipt = voucher_no
		doc.custom_purchase_invoice = frappe.db.get_value(
			"Purchase Invoice Item",
			{"purchase_receipt": voucher_no, "item_code": doc.item_code, "docstatus": 1, "parenttype": "Purchase Invoice"},
			"parent",
		)

	# avera Warranty record created when the unit was purchased
	filters = {"docstatus": ("<", 2), "custom_purchase_receipt": voucher_no, "item_code": doc.item_code}
	expiry = frappe.db.get_value("Warranty", {**filters, "serial_no": doc.serial_no}, "warranty_expiry_date") if doc.serial_no else None
	expiry = expiry or frappe.db.get_value("Warranty", filters, "warranty_expiry_date")

	doc.custom_supplier_warranty_expiry_date = expiry
	if not expiry:
		doc.custom_supplier_warranty_status = "Not Found"
	else:
		doc.custom_supplier_warranty_status = "Valid" if getdate(expiry) >= getdate(nowdate()) else "Expired"


def _get_purchase_voucher(doc):
	"""Latest Purchase Receipt / Invoice that brought this serial (or batch) into stock."""
	bundle = frappe.qb.DocType("Serial and Batch Bundle")
	entry = frappe.qb.DocType("Serial and Batch Entry")
	query = (
		frappe.qb.from_(bundle)
		.join(entry)
		.on(entry.parent == bundle.name)
		.select(bundle.voucher_type, bundle.voucher_no)
		.where(
			(bundle.docstatus == 1)
			& (bundle.is_cancelled == 0)
			& (bundle.type_of_transaction == "Inward")
			& (bundle.voucher_type.isin(["Purchase Receipt", "Purchase Invoice"]))
			& (bundle.item_code == doc.item_code)
		)
		.orderby(bundle.posting_datetime, order=frappe.qb.desc)
		.limit(1)
	)
	if doc.serial_no:
		query = query.where(entry.serial_no == doc.serial_no)
	else:
		query = query.where(entry.batch_no == doc.custom_batch_no)

	rows = query.run()
	return rows[0] if rows else None


# ---------------------------------------------------------------- Issue sync (on_update)

ISSUE_LIFECYCLE = {
	"Inspecting": "Product Received to Warehouse",
	"Replacement Issued": "Replacement Product Issued",
}


def sync_issue(doc, method=None):
	if not doc.custom_issue:
		return

	issue = frappe.get_doc("Issue", doc.custom_issue)
	values = {
		"custom_warranty_claim": None if doc.status == "Cancelled" else doc.name,
		"custom_avera_warranty_expiry_date": doc.warranty_expiry_date,
		"custom_supplier_warranty_expiry_date": doc.custom_supplier_warranty_expiry_date,
	}
	if doc.status == "Inspecting" and _qc_result(doc) == "Accepted":
		values["custom_support_lifecycle_status"] = "QC Checked"
	elif doc.status in ISSUE_LIFECYCLE:
		values["custom_support_lifecycle_status"] = ISSUE_LIFECYCLE[doc.status]
	if doc.status in ("Closed", "Rejected"):
		values["status"] = "Closed"
		values["resolution_details"] = issue.resolution_details or doc.resolution_details

	changed = {k: v for k, v in values.items() if str(issue.get(k) or "") != str(v or "")}
	if changed:
		issue.update(changed)
		issue.flags.ignore_permissions = True
		issue.save()


def unlink_issue(doc, method=None):
	"""Warranty Claim on_trash: the Issue can create a new claim."""
	if doc.custom_issue:
		frappe.db.set_value("Issue", {"name": doc.custom_issue, "custom_warranty_claim": doc.name}, "custom_warranty_claim", None)


# ---------------------------------------------------------------- 1. receive + inspect


@frappe.whitelist()
def receive_for_inspection(warranty_claim):
	"""Receive the defective unit into the damaged warehouse and open a Quality Inspection for it."""
	claim = frappe.get_doc("Warranty Claim", warranty_claim)
	claim.check_permission("write")

	if claim.status not in ("Open", "Work In Progress"):
		frappe.throw(_("Only an Open Warranty Claim can be sent for inspection."))
	se = _receive_damaged_item(claim)

	qi = frappe.new_doc("Quality Inspection")
	qi.update(
		{
			"inspection_type": "Incoming",
			"reference_type": "Stock Entry",
			"reference_name": se.name,
			"child_row_reference": se.items[0].name,
			"item_code": claim.item_code,
			"item_serial_no": claim.serial_no,
			"batch_no": claim.custom_batch_no,
			"sample_size": 1,
			"inspected_by": frappe.session.user,
			"company": claim.company,
			"quality_inspection_template": frappe.get_cached_value("Item", claim.item_code, "quality_inspection_template"),
			"remarks": _("Warranty Claim {0}").format(claim.name),
		}
	)
	if qi.quality_inspection_template:
		qi.get_item_specification_details()
	qi.insert()

	claim.custom_damaged_stock_entry = se.name
	claim.custom_quality_inspection = qi.name
	claim.status = "Inspecting"
	claim.save()
	return qi.name


def _receive_damaged_item(claim):
	"""Material Receipt of the customer's defective unit into the damaged warehouse."""
	if claim.custom_damaged_stock_entry and frappe.db.get_value("Stock Entry", claim.custom_damaged_stock_entry, "docstatus") == 1:
		frappe.throw(_("The defective item is already received in {0}.").format(get_link_to_form("Stock Entry", claim.custom_damaged_stock_entry)))
	if not claim.item_code:
		frappe.throw(_("Set the Serial No or Item Code of the defective product first."))
	if claim.warranty_amc_status != "Under Warranty":
		frappe.throw(_("This product is not under warranty. Reject the claim instead."), title=_("Out of Warranty"))
	if not claim.custom_damaged_warehouse:
		frappe.throw(_("Set the Damaged Warehouse first."))

	has_serial, has_batch = frappe.get_cached_value("Item", claim.item_code, ["has_serial_no", "has_batch_no"])
	if has_serial and not claim.serial_no:
		frappe.throw(_("Set the Serial No of the defective product first."))
	if has_batch and not claim.custom_batch_no:
		frappe.throw(_("Set the Batch No of the defective product first."))

	se = frappe.new_doc("Stock Entry")
	se.stock_entry_type = "Material Receipt"
	se.purpose = "Material Receipt"
	se.company = claim.company
	se.custom_warranty_claim = claim.name
	se.remarks = _("Defective item received for Warranty Claim {0}").format(claim.name)
	rate = _get_unit_rate(claim)
	se.append(
		"items",
		{
			"item_code": claim.item_code,
			"qty": 1,
			"t_warehouse": claim.custom_damaged_warehouse,
			"basic_rate": rate,
			"allow_zero_valuation_rate": 0 if rate else 1,
			"use_serial_batch_fields": 1,
			"serial_no": claim.serial_no if has_serial else None,
			"batch_no": claim.custom_batch_no if has_batch else None,
		},
	)
	# Serial No / Batch No on Stock Entry rows are customised to fetch the item's naming series, which
	# would replace the defective unit's serial; this row is built from the validated claim
	se.flags.ignore_links = True
	se.insert()
	se.submit()
	return se


def _get_unit_rate(claim):
	"""Value the returned unit at the cost it left stock with, else the item's valuation rate."""
	entry =frappe.qb.DocType("Serial and Batch Entry")
	bundle = frappe.qb.DocType("Serial and Batch Bundle")
	if claim.serial_no:
		rate = (
			frappe.qb.from_(entry).join(bundle).on(entry.parent == bundle.name)
			.select(entry.incoming_rate)
			.where((entry.serial_no == claim.serial_no) & (bundle.docstatus == 1) & (bundle.is_cancelled == 0)
				& (bundle.type_of_transaction == "Outward"))
			.orderby(bundle.posting_datetime, order=frappe.qb.desc).limit(1)
		).run()
		if rate and rate[0][0]:
			return rate[0][0]
	return frappe.get_cached_value("Item", claim.item_code, "valuation_rate") or 0


def _qc_result(claim):
	"""Accepted / Rejected once the Quality Inspection is decided, else None."""
	if not claim.custom_quality_inspection:
		return None
	qi = frappe.db.get_value(
		"Quality Inspection", claim.custom_quality_inspection, ["docstatus", "status", "workflow_state"], as_dict=True
	)
	if not qi:
		return None
	if qi.workflow_state == "Rejected" or (qi.docstatus == 1 and qi.status == "Rejected"):
		return "Rejected"
	if qi.docstatus == 1:
		return "Accepted"
	return None


def update_claim_from_quality_inspection(doc, method=None):
	"""Quality Inspection on_update / on_submit: QC rejection rejects the claim and returns the unit."""
	claim_name = frappe.db.get_value("Warranty Claim", {"custom_quality_inspection": doc.name})
	if not claim_name:
		return

	claim = frappe.get_doc("Warranty Claim", claim_name)
	result = _qc_result(claim)
	if result == "Accepted" and claim.status == "Inspecting":
		sync_issue(claim)
		frappe.msgprint(
			_("QC approved. Issue the replacement from Warranty Claim {0}.").format(get_link_to_form("Warranty Claim", claim.name)),
			alert=True, indicator="green",
		)
	elif result == "Rejected" and claim.status == "Inspecting":
		_reject_claim(claim, _("Rejected by Quality Inspection {0}.").format(doc.name))


def _reject_claim(claim, reason):
	# the defective unit goes back to the customer: undo its receipt into the damaged warehouse
	if claim.custom_damaged_stock_entry:
		se = frappe.get_doc("Stock Entry", claim.custom_damaged_stock_entry)
		if se.docstatus == 1:
			se.flags.ignore_permissions = True
			se.ignore_linked_doctypes = ("Quality Inspection", "Warranty Claim")
			se.cancel()

	claim.status = "Rejected"
	claim.resolution_details = "\n".join(filter(None, [claim.resolution_details, reason]))
	claim.flags.ignore_permissions = True
	claim.save()
	frappe.msgprint(
		_("Warranty Claim {0} is rejected and the defective item is removed from the damaged warehouse.").format(
			get_link_to_form("Warranty Claim", claim.name)
		),
		indicator="orange",
	)


@frappe.whitelist()
def reject_claim(warranty_claim, reason=None):
	claim = frappe.get_doc("Warranty Claim", warranty_claim)
	claim.check_permission("write")
	if claim.status in ("Replacement Issued", "Closed", "Cancelled", "Rejected"):
		frappe.throw(_("A Warranty Claim in status {0} cannot be rejected.").format(claim.status))
	_reject_claim(claim, reason or _("Warranty claim rejected."))


# ---------------------------------------------------------------- 2. replacement


@frappe.whitelist()
def issue_replacement(warranty_claim, warehouse=None, serial_no=None, batch_no=None):
	"""Deliver a replacement unit to the customer free of charge."""
	claim = frappe.get_doc("Warranty Claim", warranty_claim)
	claim.check_permission("write")

	if claim.status != "Inspecting" or _qc_result(claim) != "Accepted":
		frappe.throw(_("Issue the replacement after the Quality Inspection is approved."))
	_validate_no_replacement(claim)

	warehouse = warehouse or claim.custom_store_warehouse
	if not warehouse:
		frappe.throw(_("Select the warehouse to issue the replacement from."))

	has_serial, has_batch = frappe.get_cached_value("Item", claim.item_code, ["has_serial_no", "has_batch_no"])
	if has_serial and not serial_no:
		frappe.throw(_("Select the Serial No of the replacement item."))
	if has_serial and not batch_no:
		batch_no = frappe.db.get_value("Serial No", serial_no, "batch_no")
	if has_batch and not batch_no:
		frappe.throw(_("Select the Batch No of the replacement item."))

	return _make_replacement_delivery_note(claim, warehouse, serial_no, batch_no)


@frappe.whitelist()
def replace_product(warranty_claim):
	"""Deliver the same item from the store against a free Sales Order. The defective unit's stock
	movement is not made here (it has its own flow)."""
	claim = frappe.get_doc("Warranty Claim", warranty_claim)
	claim.check_permission("write")

	if claim.status not in ("Open", "Work In Progress"):
		frappe.throw(_("Only an Open Warranty Claim can be replaced."))
	_validate_no_replacement(claim)
	if not claim.custom_store_warehouse:
		frappe.throw(_("Set the Replacement From Warehouse first."))

	if not claim.item_code:
		frappe.throw(_("Set the Serial No or Item Code of the defective product first."))
	if claim.warranty_amc_status != "Under Warranty":
		frappe.throw(_("This product is not under warranty. Reject the claim instead."), title=_("Out of Warranty"))

	claim.status = "Inspecting"
	serial_no, batch_no = _pick_replacement(claim.item_code, claim.custom_store_warehouse)
	return _make_replacement_delivery_note(claim, claim.custom_store_warehouse, serial_no, batch_no)


def _validate_no_replacement(claim):
	if claim.custom_delivery_note and frappe.db.get_value("Delivery Note", claim.custom_delivery_note, "docstatus") < 2:
		frappe.throw(_("Replacement {0} already exists.").format(get_link_to_form("Delivery Note", claim.custom_delivery_note)))


def _pick_replacement(item_code, warehouse):
	"""(serial no, batch no) of the unit to deliver from the store, picked as Stock Settings picks them."""
	from erpnext.stock.doctype.serial_and_batch_bundle.serial_and_batch_bundle import (
		get_auto_batch_nos,
		get_available_serial_nos,
	)

	has_serial, has_batch = frappe.get_cached_value("Item", item_code, ["has_serial_no", "has_batch_no"])
	if not (has_serial or has_batch):
		return None, None

	kwargs = frappe._dict(
		item_code=item_code,
		warehouse=warehouse,
		qty=1,
		has_batch_no=has_batch,
		posting_date=nowdate(),
		posting_time=nowtime(),
		based_on=frappe.db.get_single_value("Stock Settings", "pick_serial_and_batch_based_on") or "FIFO",
	)
	rows = get_available_serial_nos(kwargs) if has_serial else get_auto_batch_nos(kwargs)
	if not rows:
		frappe.throw(
			_("No {0} in stock in {1} to replace the product with.").format(frappe.bold(item_code), frappe.bold(warehouse)),
			title=_("Insufficient Stock"),
		)
	return rows[0].get("serial_no"), rows[0].get("batch_no")


def _make_replacement_sales_order(claim, warehouse):
	"""Free Sales Order the replacement is delivered against (Selling Settings may require one)."""
	so = frappe.new_doc("Sales Order")
	so.update(
		{
			"customer": claim.customer,
			"company": claim.company,
			"transaction_date": nowdate(),
			"delivery_date": nowdate(),
			"set_warehouse": warehouse,
			"ignore_pricing_rule": 1,
			"custom_warranty_claim": claim.name,
		}
	)
	so.append("items", {"item_code": claim.item_code, "qty": 1, "warehouse": warehouse, "delivery_date": nowdate()})
	so.set_missing_values()
	_make_free(so)
	so.insert()
	so.submit()
	return so


def _make_free(doc):
	for row in doc.items:
		# free of charge: no selling price, and ERPNext's selling-price check skips free items
		row.update({"is_free_item": 1, "price_list_rate": 0, "rate": 0, "discount_percentage": 0,
			"discount_amount": 0, "margin_rate_or_amount": 0})
	doc.calculate_taxes_and_totals()


def _make_replacement_delivery_note(claim, warehouse, serial_no, batch_no):
	has_serial, has_batch = frappe.get_cached_value("Item", claim.item_code, ["has_serial_no", "has_batch_no"])
	so = _make_replacement_sales_order(claim, warehouse)
	dn = frappe.new_doc("Delivery Note")
	dn.update(
		{
			"customer": claim.customer,
			"company": claim.company,
			"posting_date": nowdate(),
			"set_warehouse": warehouse,
			"ignore_pricing_rule": 1,
			"custom_warranty_claim": claim.name,
			"remarks": _("Free replacement for Warranty Claim {0}").format(claim.name),
		}
	)
	dn.append(
		"items",
		{
			"item_code": claim.item_code,
			"qty": 1,
			"warehouse": warehouse,
			"against_sales_order": so.name,
			"so_detail": so.items[0].name,
			"use_serial_batch_fields": 1,
			"serial_no": serial_no if has_serial else None,
			"batch_no": batch_no if has_batch else None,
		},
	)
	dn.set_missing_values()
	_make_free(dn)
	dn.insert()

	claim.custom_sales_order = so.name
	claim.custom_replacement_serial_no = serial_no
	claim.custom_store_warehouse = warehouse
	claim.custom_delivery_note = dn.name
	claim.save()

	frappe.db.savepoint("avera_warranty_replacement")
	try:
		dn.submit()
	except Exception as e:
		# keep the draft Delivery Note (e.g. a delivery Quality Inspection is still required)
		frappe.db.rollback(save_point="avera_warranty_replacement")
		frappe.local.message_log = []
		frappe.msgprint(
			_("Replacement Delivery Note {0} is created as a draft. Submit it to issue the replacement: {1}").format(
				get_link_to_form("Delivery Note", dn.name), strip_html(str(e))
			),
			title=_("Delivery Note Not Submitted"),
			indicator="orange",
		)
	return dn.name


def update_claim_from_delivery_note(doc, method=None):
	"""Delivery Note on_submit / on_cancel."""
	if not doc.get("custom_warranty_claim"):
		return
	claim = frappe.get_doc("Warranty Claim", doc.custom_warranty_claim)
	if doc.docstatus == 1:
		if not doc.grand_total:
			# free replacement: nothing to invoice, keep it and its Sales Order out of "To Bill"
			doc.db_set({"per_billed": 100, "status": "Completed"})
			if claim.custom_sales_order and not frappe.db.get_value("Sales Order", claim.custom_sales_order, "grand_total"):
				frappe.db.set_value(
					"Sales Order", claim.custom_sales_order,
					{"per_billed": 100, "billing_status": "Fully Billed", "status": "Completed"},
				)
		claim.custom_delivery_note = doc.name
		claim.status = "Replacement Issued"
		claim.resolution_date = claim.resolution_date or now_datetime()
		claim.resolved_by = claim.resolved_by or frappe.session.user
	elif claim.custom_delivery_note == doc.name:
		claim.status = "Inspecting"
		claim.resolution_date = None
	claim.flags.ignore_permissions = True
	claim.save()


# ---------------------------------------------------------------- 3. supplier warranty


@frappe.whitelist()
def make_supplier_debit_note(warranty_claim):
	"""Draft Debit Note for the defective unit against the supplier's Purchase Invoice."""
	from erpnext.controllers.sales_and_purchase_return import make_return_doc

	claim = frappe.get_doc("Warranty Claim", warranty_claim)
	claim.check_permission("write")
	set_warranty_details(claim)

	if claim.status not in ("Replacement Issued", "Closed"):
		frappe.throw(_("Make the supplier Debit Note after the replacement is issued."))
	if claim.custom_debit_note and frappe.db.get_value("Purchase Invoice", claim.custom_debit_note, "docstatus") < 2:
		frappe.throw(_("Debit Note {0} already exists.").format(get_link_to_form("Purchase Invoice", claim.custom_debit_note)))
	if claim.custom_supplier_warranty_status == "Expired":
		frappe.throw(
			_("Supplier warranty expired on {0}. No Debit Note can be made.").format(
				formatdate(claim.custom_supplier_warranty_expiry_date)
			),
			title=_("Supplier Warranty Expired"),
		)
	if claim.custom_supplier_warranty_status != "Valid":
		frappe.throw(_("No supplier warranty found for this product."))
	if not claim.custom_purchase_invoice:
		frappe.throw(
			_("No submitted Purchase Invoice found for {0}. Create the Purchase Invoice first.").format(
				get_link_to_form("Purchase Receipt", claim.custom_purchase_receipt) if claim.custom_purchase_receipt else claim.item_code
			)
		)

	debit_note = make_return_doc("Purchase Invoice", claim.custom_purchase_invoice)
	rows = [r for r in debit_note.items if r.item_code == claim.item_code]
	if claim.custom_purchase_receipt:
		rows = [r for r in rows if r.purchase_receipt == claim.custom_purchase_receipt] or rows
	if not rows:
		frappe.throw(_("Item {0} is not in Purchase Invoice {1} or is already returned.").format(claim.item_code, claim.custom_purchase_invoice))

	row = rows[0]
	debit_note.set("items", [row])
	row.update({"qty": -1, "received_qty": -1, "rejected_qty": 0, "stock_qty": -1 * (row.conversion_factor or 1)})
	if debit_note.update_stock:
		row.update(
			{
				"warehouse": claim.custom_damaged_warehouse,
				"use_serial_batch_fields": 1,
				"serial_and_batch_bundle": None,
				"serial_no": claim.serial_no,
				"batch_no": claim.custom_batch_no,
			}
		)
	debit_note.custom_warranty_claim = claim.name
	debit_note.remarks = _("Supplier warranty claim for {0} (Warranty Claim {1})").format(claim.serial_no or claim.item_code, claim.name)
	debit_note.calculate_taxes_and_totals()
	debit_note.insert()

	claim.custom_debit_note = debit_note.name
	claim.save()
	return debit_note.name


def clear_debit_note_on_cancel(doc, method=None):
	"""Purchase Invoice on_cancel / on_trash: free the claim for a new Debit Note."""
	if doc.get("custom_warranty_claim"):
		frappe.db.set_value("Warranty Claim", {"name": doc.custom_warranty_claim, "custom_debit_note": doc.name}, "custom_debit_note", None)
