"""Supplier Warranty Claim: claim replacements from a supplier for items under their warranty.

Supplier -> its Warranty records (created from its Purchase Receipts) -> tick the items, and mark the
ones to scrap -> Save keeps the ticked items, scrap ones and those with a valid supplier warranty ->
Submit moves the scrap items to the Scrap Warehouse -> Replace makes a "Replace Items" Stock Entry
(Material Receipt) for the replacement items.
"""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.query_builder.functions import Coalesce
from frappe.utils import flt, get_link_to_form, getdate, nowdate, nowtime

from avera.api.default_warehouse import get_default_source_warehouse

REPLACE_ITEMS = "Replace Items"  # Stock Entry Type, purpose Material Receipt
SCRAP_WAREHOUSE_NAME = "Scrap Warehouse"
CLAIM_FIELD = "custom_supplier_warranty_claim"  # on Stock Entry


class SupplierWarrantyClaim(Document):
	def validate(self):
		self.set_default_warehouses()
		self.set_items()
		self.set_status()

	def set_default_warehouses(self):
		if not self.company:
			return
		self.scrap_warehouse = self.scrap_warehouse or get_scrap_warehouse(self.company)
		self.replacement_warehouse = self.replacement_warehouse or get_default_source_warehouse(self.company)

	def set_items(self):
		"""Keep the ticked items; of those not scrapped, only the ones still under supplier warranty."""
		selected = [row for row in self.items if row.selected]
		if not selected:
			frappe.throw(_("Tick at least one item to claim."), title=_("No Items Selected"))

		claimed = get_claimed_warranties(exclude_claim=self.name)
		details = {d.warranty: d for d in get_warranty_details([row.warranty for row in selected], self.posting_date)}
		kept, not_eligible, seen = [], [], set()
		for row in selected:
			detail = details.get(row.warranty)
			if not detail or not self.is_supplier_warranty(detail):
				frappe.throw(_("Row #{0}: Warranty {1} is not a warranty of Supplier {2}.").format(row.idx, row.warranty, self.supplier))
			if row.warranty in seen:
				frappe.throw(_("Row #{0}: Warranty {1} is added twice.").format(row.idx, row.warranty))
			if row.warranty in claimed:
				frappe.throw(
					_("Row #{0}: Warranty {1} is already claimed in {2}.").format(
						row.idx, row.warranty, get_link_to_form("Supplier Warranty Claim", claimed[row.warranty])
					)
				)
			seen.add(row.warranty)

			qty = flt(row.qty) or detail.qty
			row.update({k: v for k, v in detail.items() if k not in ("qty", "supplier", "company")})
			row.qty = 1 if row.serial_no else qty
			if row.qty <= 0:
				frappe.throw(_("Row #{0}: Qty must be greater than zero.").format(row.idx))
			if row.qty > detail.qty:
				frappe.throw(_("Row #{0}: Qty cannot be more than the {1} received under this warranty.").format(row.idx, detail.qty))

			if row.scrap:
				if not row.warehouse:
					frappe.throw(
						_("Row #{0}: {1} is not in stock, so it cannot be moved to the Scrap Warehouse.").format(
							row.idx, frappe.bold(row.serial_no or row.item_code)
						),
						title=_("Not In Stock"),
					)
				if not row.serial_no and frappe.get_cached_value("Item", row.item_code, "has_serial_no"):
					frappe.throw(
						_("Row #{0}: Warranty {1} has no Serial No, so the unit to scrap is not known.").format(row.idx, row.warranty)
					)
			elif row.warranty_status != "Valid":
				not_eligible.append(row)
				continue
			kept.append(row)

		if not_eligible:
			frappe.msgprint(
				_("These items are removed because their supplier warranty is not valid on {0}:").format(
					frappe.format_value(self.posting_date, {"fieldtype": "Date"})
				)
				+ "<ul>"
				+ "".join(
					f"<li>{frappe.bold(row.serial_no or row.item_code)}: "
					f"{_(row.warranty_status)} {frappe.format_value(row.warranty_expiry_date, {'fieldtype': 'Date'}) or ''}</li>"
					for row in not_eligible
				)
				+ "</ul>",
				title=_("Not Eligible for Warranty Claim"),
				indicator="orange",
			)
		if not kept:
			frappe.throw(_("None of the ticked items is eligible for a warranty claim."), title=_("No Eligible Items"))

		self.set("items", kept)
		for idx, row in enumerate(self.items, start=1):
			row.idx = idx

	def is_supplier_warranty(self, detail):
		return detail.supplier == self.supplier and (not detail.company or detail.company == self.company)

	def set_status(self):
		if self.docstatus == 0:
			self.status = "Draft"

	def before_submit(self):
		if self.replace_items() and not self.replacement_warehouse:
			frappe.throw(_("Set the Replacement Warehouse."))
		if self.scrap_items() and not self.scrap_warehouse:
			frappe.throw(_("Set the Scrap Warehouse."))

	def on_submit(self):
		if self.scrap_items():
			self.db_set("scrap_stock_entry", self.make_scrap_stock_entry())
		self.db_set("status", "Open" if self.replace_items() else "Completed")

	def before_cancel(self):
		replacement = get_replacement_stock_entry(self.name, docstatus=1)
		if replacement:
			frappe.throw(
				_("Cancel the replacement Stock Entry {0} first.").format(get_link_to_form("Stock Entry", replacement))
			)
		# the scrap Stock Entry is cancelled below
		self.ignore_linked_doctypes = ("Stock Entry",)

	def on_cancel(self):
		if self.scrap_stock_entry and frappe.db.get_value("Stock Entry", self.scrap_stock_entry, "docstatus") == 1:
			se = frappe.get_doc("Stock Entry", self.scrap_stock_entry)
			se.flags.ignore_permissions = True
			se.cancel()
		for draft in frappe.get_all("Stock Entry", filters={CLAIM_FIELD: self.name, "docstatus": 0}, pluck="name"):
			frappe.delete_doc("Stock Entry", draft, ignore_permissions=True)
		self.db_set("status", "Cancelled")

	def scrap_items(self):
		return [row for row in self.items if row.scrap]

	def replace_items(self):
		return [row for row in self.items if not row.scrap]

	def make_scrap_stock_entry(self):
		se = frappe.new_doc("Stock Entry")
		se.stock_entry_type = "Material Transfer"
		se.purpose = "Material Transfer"
		se.company = self.company
		se.set(CLAIM_FIELD, self.name)
		se.remarks = _("Scrapped from Supplier Warranty Claim {0}").format(self.name)
		for row in self.scrap_items():
			se.append(
				"items",
				{
					"item_code": row.item_code,
					"qty": row.qty,
					"s_warehouse": row.warehouse,
					"t_warehouse": self.scrap_warehouse,
					"use_serial_batch_fields": 0,
					"serial_and_batch_bundle": make_outward_bundle(self.company, row),
				},
			)
		se.flags.ignore_permissions = True
		# a site customisation fetches the item's naming series into Serial No / Batch No, which would sit
		# beside the bundle above and fail the submit; the rows here are built from validated data
		se.flags.ignore_links = True
		se.insert()
		se.submit()
		return se.name


def make_outward_bundle(company, row):
	"""Serial and Batch Bundle taking the exact unit out of its warehouse."""
	if not (row.serial_no or row.batch_no):
		return None

	from erpnext.stock.serial_batch_bundle import SerialBatchCreation

	return (
		SerialBatchCreation(
			{
				"item_code": row.item_code,
				"warehouse": row.warehouse,
				"voucher_type": "Stock Entry",
				"posting_date": nowdate(),
				"posting_time": nowtime(),
				"qty": row.qty,
				"type_of_transaction": "Outward",
				"company": company,
				"serial_nos": [row.serial_no] if row.serial_no else [],
				"batches": frappe._dict({row.batch_no: row.qty}) if row.batch_no else None,
				"do_not_submit": True,
			}
		)
		.make_serial_and_batch_bundle()
		.name
	)


def get_scrap_warehouse(company):
	return frappe.db.get_value("Warehouse", {"company": company, "is_group": 0, "warehouse_name": SCRAP_WAREHOUSE_NAME})


def get_claimed_warranties(exclude_claim=None):
	"""Warranty -> the Supplier Warranty Claim it is already in."""
	claim = frappe.qb.DocType("Supplier Warranty Claim")
	item = frappe.qb.DocType("Supplier Warranty Claim Item")
	query = (
		frappe.qb.from_(item)
		.join(claim)
		.on(claim.name == item.parent)
		.select(item.warranty, claim.name)
		.where((item.parenttype == "Supplier Warranty Claim") & (claim.docstatus < 2))
	)
	if exclude_claim:
		query = query.where(claim.name != exclude_claim)
	return dict(query.run())


def get_warranty_details(warranties=None, posting_date=None, supplier=None, company=None):
	"""Supplier warranties (avera Warranty records from Purchase Receipts) with the unit's current
	warehouse, qty, purchase rate and warranty status on posting_date."""
	warranty = frappe.qb.DocType("Warranty")
	receipt = frappe.qb.DocType("Purchase Receipt")
	query = (
		frappe.qb.from_(warranty)
		.left_join(receipt)
		.on(receipt.name == warranty.custom_purchase_receipt)
		.select(
			warranty.name.as_("warranty"),
			warranty.item_code,
			warranty.item_name,
			warranty.serial_no,
			warranty.batch_no,
			warranty.warranty_expiry_date,
			warranty.custom_purchase_receipt.as_("purchase_receipt"),
			warranty.company,
			Coalesce(receipt.supplier, warranty.supplier).as_("supplier"),
		)
		.where(warranty.docstatus < 2)
		.where(warranty.custom_delivery_note.isnull() | (warranty.custom_delivery_note == ""))
		.orderby(warranty.warranty_expiry_date)
		.orderby(warranty.name)
	)
	if warranties is not None:
		if not warranties:
			return []
		query = query.where(warranty.name.isin(warranties))
	if supplier:
		query = query.where((receipt.supplier == supplier) | (warranty.supplier == supplier))
	if company:
		query = query.where(warranty.company.isnull() | (warranty.company == company))

	rows = query.run(as_dict=True)
	on_date = getdate(posting_date)
	for row in rows:
		receipt_row = get_receipt_row(row)
		row.uom = frappe.get_cached_value("Item", row.item_code, "stock_uom")
		row.rate = flt(receipt_row.valuation_rate) if receipt_row else 0
		if row.serial_no:
			row.qty = 1
			row.warehouse = frappe.db.get_value("Serial No", row.serial_no, "warehouse")
		else:
			row.qty = flt(receipt_row.stock_qty) if receipt_row else 1
			row.warehouse = receipt_row.warehouse if receipt_row else None
		if not row.warranty_expiry_date:
			row.warranty_status = "No Expiry Date"
		else:
			row.warranty_status = "Valid" if getdate(row.warranty_expiry_date) >= on_date else "Expired"
	return rows


def get_receipt_row(row):
	if not row.purchase_receipt:
		return None
	filters = {"parent": row.purchase_receipt, "parenttype": "Purchase Receipt", "item_code": row.item_code}
	if row.batch_no:
		filters["batch_no"] = row.batch_no
	fields = ["valuation_rate", "stock_qty", "warehouse"]
	return frappe.db.get_value("Purchase Receipt Item", filters, fields, as_dict=True) or frappe.db.get_value(
		"Purchase Receipt Item", {k: v for k, v in filters.items() if k != "batch_no"}, fields, as_dict=True
	)


@frappe.whitelist()
def get_warranty_items(supplier, company=None, posting_date=None, claim=None):
	"""Items under the supplier's warranty, not yet in another claim."""
	frappe.has_permission("Supplier Warranty Claim", "write", throw=True)
	claimed = get_claimed_warranties(exclude_claim=claim)
	return [
		row
		for row in get_warranty_details(posting_date=posting_date, supplier=supplier, company=company)
		if row.warranty not in claimed
	]


def get_replacement_stock_entry(claim, docstatus):
	return frappe.db.get_value(
		"Stock Entry", {CLAIM_FIELD: claim, "stock_entry_type": REPLACE_ITEMS, "docstatus": docstatus}, "name"
	)


@frappe.whitelist()
def make_replacement_stock_entry(claim):
	"""Replace button: a "Replace Items" Stock Entry (Material Receipt) for the items being replaced."""
	doc = frappe.get_doc("Supplier Warranty Claim", claim)
	doc.check_permission("write")
	frappe.has_permission("Stock Entry", "create", throw=True)

	if doc.docstatus != 1 or doc.status != "Open":
		frappe.throw(_("Only a submitted, open Supplier Warranty Claim can be replaced."))
	if existing := get_replacement_stock_entry(doc.name, docstatus=0):
		return existing

	se = frappe.new_doc("Stock Entry")
	se.stock_entry_type = REPLACE_ITEMS
	se.purpose = "Material Receipt"
	se.company = doc.company
	se.set(CLAIM_FIELD, doc.name)
	se.remarks = _("Replacement from Supplier {0} for Supplier Warranty Claim {1}").format(doc.supplier_name or doc.supplier, doc.name)
	for row in doc.replace_items():
		se.append(
			"items",
			{
				"item_code": row.item_code,
				"qty": row.qty,
				"uom": row.uom,
				"stock_uom": row.uom,
				"conversion_factor": 1,
				"t_warehouse": doc.replacement_warehouse,
				"basic_rate": row.rate,
				"allow_zero_valuation_rate": 0 if row.rate else 1,
				# the replacement units come with their own serial / batch numbers, entered on the Stock Entry
				"use_serial_batch_fields": 1,
			},
		)
	se.set_missing_values()
	se.insert()
	return se.name


def validate_replacement_serials(doc, method=None):
	"""doc_events hook: Stock Entry -> before_submit

	Serial No / Batch No on Stock Entry rows are customised to fetch the item's naming series; a
	replacement must carry the supplier's real numbers instead of that pattern."""
	if doc.stock_entry_type != REPLACE_ITEMS:
		return
	for row in doc.items:
		for field, label in (("serial_no", _("Serial Nos")), ("batch_no", _("Batch No"))):
			if "#" in (row.get(field) or "") and not row.serial_and_batch_bundle:
				frappe.throw(
					_("Row #{0}: enter the {1} of the replacement {2} instead of {3}.").format(
						row.idx, label, frappe.bold(row.item_code), frappe.bold(row.get(field))
					),
					title=_("Replacement Numbers Missing"),
				)


def update_claim_from_stock_entry(doc, method=None):
	"""doc_events hook: Stock Entry -> on_submit, on_cancel"""
	claim = doc.get(CLAIM_FIELD)
	if not claim or doc.stock_entry_type != REPLACE_ITEMS:
		return
	if frappe.db.get_value("Supplier Warranty Claim", claim, "docstatus") != 1:
		return
	if doc.docstatus == 1:
		frappe.db.set_value("Supplier Warranty Claim", claim, {"status": "Replaced", "replacement_stock_entry": doc.name})
	else:
		frappe.db.set_value("Supplier Warranty Claim", claim, {"status": "Open", "replacement_stock_entry": None})
