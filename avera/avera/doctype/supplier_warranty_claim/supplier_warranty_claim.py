"""Supplier Warranty Claim: claim replacements from a supplier for defective items under their warranty.

1. Get Items from Damaged Warehouse: every item in the Damaged Warehouse, with this supplier's warranty
   status (Valid / Expired / No Warranty).
2. Tick Move to Scrap on items not under a valid supplier warranty, then Move to Scrap: a Material
   Transfer to the Scrap Warehouse. The other items stay on the claim.
3. Replace (submits the claim): the remaining items, all still under supplier warranty, are claimed.
   Status In Progress.
4. Create Stock Entry: a "Replace Items" Stock Entry (Material Receipt) for the replacement units, with
   new Serial Nos from the Item's Serial No series and the Batch the user picks.
5. Submitting that Stock Entry completes the claim.
"""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.query_builder.functions import Coalesce
from frappe.utils import cint, flt, get_link_to_form, getdate, nowdate, nowtime

from avera.api.default_warehouse import get_default_source_warehouse

REPLACE_ITEMS = "Replace Items"  # Stock Entry Type, purpose Material Receipt
SCRAP_WAREHOUSE_NAME = "Scrap Warehouse"
DAMAGED_WAREHOUSE_NAME = "Damaged Warehouse"
CLAIM_FIELD = "custom_supplier_warranty_claim"  # on Stock Entry
CLAIM_ITEM_FIELD = "custom_supplier_warranty_claim_item"  # on Stock Entry Detail

PENDING, SCRAPPED, REPLACED = "Pending", "Scrapped", "Replaced"
IN_PROGRESS, COMPLETED = "In Progress", "Completed"
NO_WARRANTY = "No Warranty"  # in the Damaged Warehouse without a warranty from this supplier


class SupplierWarrantyClaim(Document):
	def validate(self):
		self.set_default_warehouses()
		self.validate_items()
		if self.docstatus == 0:
			self.status = "Draft"

	def set_default_warehouses(self):
		if not self.company:
			return
		self.damaged_warehouse = self.damaged_warehouse or get_damaged_warehouse(self.company)
		self.scrap_warehouse = self.scrap_warehouse or get_scrap_warehouse(self.company)
		self.replacement_warehouse = self.replacement_warehouse or get_default_source_warehouse(self.company)

	def validate_items(self):
		if not self.items:
			frappe.throw(_("Click Get Items from Damaged Warehouse to add the items."), title=_("No Items"))

		self.validate_scrapped_rows_kept()
		claimed = get_claimed_units(exclude_claim=self.name)
		units = {
			unit_key(u.serial_no, u.item_code, u.batch_no): u
			for u in get_damaged_units(self.supplier, self.company, self.damaged_warehouse, self.posting_date)
		}
		seen = set()
		for row in self.items:
			if row.scrap_stock_entry:
				# moved to scrap: keep it as it was
				row.scrap = 1
				row.row_status = SCRAPPED
				continue

			key = unit_key(row.serial_no, row.item_code, row.batch_no)
			unit = units.get(key)
			if not unit:
				frappe.throw(
					_("Row #{0}: {1} is not in {2}. Click Get Items from Damaged Warehouse again.").format(
						row.idx, frappe.bold(row.serial_no or row.item_code), self.damaged_warehouse
					)
				)
			if key in seen:
				frappe.throw(_("Row #{0}: {1} is added twice.").format(row.idx, frappe.bold(row.serial_no or row.item_code)))
			if claim := get_claim_of(claimed, row):
				frappe.throw(
					_("Row #{0}: {1} is already claimed in {2}.").format(
						row.idx, frappe.bold(row.serial_no or row.item_code), get_link_to_form("Supplier Warranty Claim", claim)
					)
				)
			seen.add(key)

			qty = flt(row.qty) or unit.qty
			row.update({k: v for k, v in unit.items() if k != "qty"})
			row.qty = 1 if row.serial_no else qty
			if row.qty <= 0:
				frappe.throw(_("Row #{0}: Qty must be greater than zero.").format(row.idx))
			if row.qty > unit.qty:
				frappe.throw(_("Row #{0}: only {1} of {2} is in {3}.").format(row.idx, unit.qty, row.item_code, self.damaged_warehouse))
			if row.row_status != REPLACED:
				row.row_status = PENDING
			if row.scrap:
				validate_scrappable(row)

	def validate_scrapped_rows_kept(self):
		before = self.get_doc_before_save()
		if not before:
			return
		kept = {row.name for row in self.items}
		for row in before.items:
			if row.scrap_stock_entry and row.name not in kept:
				frappe.throw(
					_("{0} is already moved to scrap by {1} and cannot be removed from the claim.").format(
						frappe.bold(row.serial_no or row.item_code), get_link_to_form("Stock Entry", row.scrap_stock_entry)
					)
				)

	def pending_items(self):
		return [row for row in self.items if row.row_status == PENDING and not row.scrap_stock_entry]

	def before_submit(self):
		"""Replace: the remaining items are claimed from the supplier."""
		pending = self.pending_items()
		if not pending:
			return

		if to_scrap := [row for row in pending if row.scrap]:
			frappe.throw(
				_("Click Move to Scrap for {0} first, or untick Move to Scrap.").format(
					", ".join(frappe.bold(row.serial_no or row.item_code) for row in to_scrap)
				),
				title=_("Items Not Scrapped Yet"),
			)
		if expired := [row for row in pending if row.warranty_status != "Valid"]:
			frappe.throw(
				_("The supplier warranty is not valid for these items. Move them to scrap or remove them from the claim:")
				+ "<ul>"
				+ "".join(
					f"<li>{frappe.bold(row.serial_no or row.item_code)}: {_(row.warranty_status)} "
					f"{frappe.format_value(row.warranty_expiry_date, {'fieldtype': 'Date'}) or ''}</li>"
					for row in expired
				)
				+ "</ul>",
				title=_("Supplier Warranty Not Valid"),
			)
		if not self.replacement_warehouse:
			frappe.throw(_("Set the Replacement Warehouse."))

	def on_submit(self):
		self.db_set("status", IN_PROGRESS if self.pending_items() else COMPLETED)

	def before_cancel(self):
		if replacement := get_replacement_stock_entry(self.name, docstatus=1):
			frappe.throw(_("Cancel the replacement Stock Entry {0} first.").format(get_link_to_form("Stock Entry", replacement)))
		# the scrap and draft replacement Stock Entries are cancelled / deleted below
		self.ignore_linked_doctypes = ("Stock Entry",)

	def on_cancel(self):
		for draft in frappe.get_all("Stock Entry", filters={CLAIM_FIELD: self.name, "docstatus": 0}, pluck="name"):
			frappe.delete_doc("Stock Entry", draft, ignore_permissions=True)
		for name in {row.scrap_stock_entry for row in self.items if row.scrap_stock_entry}:
			if frappe.db.get_value("Stock Entry", name, "docstatus") == 1:
				se = frappe.get_doc("Stock Entry", name)
				se.flags.ignore_permissions = True
				se.cancel()
		self.db_set("status", "Cancelled")


def validate_scrappable(row):
	if row.warranty_status == "Valid":
		frappe.throw(
			_("Row #{0}: the supplier warranty of {1} is valid until {2}. Only items not under a valid supplier warranty can be moved to scrap.").format(
				row.idx, frappe.bold(row.serial_no or row.item_code), frappe.format_value(row.warranty_expiry_date, {"fieldtype": "Date"})
			),
			title=_("Supplier Warranty Still Valid"),
		)
	if not row.warehouse:
		frappe.throw(
			_("Row #{0}: {1} is not in stock, so it cannot be moved to scrap.").format(row.idx, frappe.bold(row.serial_no or row.item_code))
		)
	if not row.serial_no and frappe.get_cached_value("Item", row.item_code, "has_serial_no"):
		frappe.throw(_("Row #{0}: Warranty {1} has no Serial No, so the unit to scrap is not known.").format(row.idx, row.warranty))


# ---------------------------------------------------------------- buttons


@frappe.whitelist()
def get_default_warehouses(company):
	"""Damaged, Scrap and Replacement warehouses filled in on a new claim."""
	return {
		"damaged_warehouse": get_damaged_warehouse(company),
		"scrap_warehouse": get_scrap_warehouse(company),
		"replacement_warehouse": get_default_source_warehouse(company),
	}


@frappe.whitelist()
def get_damaged_items(supplier, company, damaged_warehouse=None, posting_date=None, claim=None):
	"""Get Items from Damaged Warehouse: every item in the Damaged Warehouse, with this supplier's
	warranty where it has one, not already on another claim."""
	frappe.has_permission("Supplier Warranty Claim", "write", throw=True)
	claimed = get_claimed_units(exclude_claim=claim)
	return [
		unit
		for unit in get_damaged_units(supplier, company, damaged_warehouse, posting_date)
		if not get_claim_of(claimed, unit)
	]


def get_damaged_units(supplier, company, damaged_warehouse=None, posting_date=None):
	"""Each unit (a Serial No, or the qty of a non-serial item / batch) in the Damaged Warehouse, with
	the supplier's warranty on it. Units without a warranty from this supplier are "No Warranty"."""
	warehouse = damaged_warehouse or get_damaged_warehouse(company)
	if not warehouse:
		frappe.throw(_("No Damaged Warehouse found for Company {0}.").format(company))

	by_serial, by_item = {}, {}
	for row in get_warranty_details(posting_date=posting_date, supplier=supplier, company=company):
		if row.serial_no:
			by_serial[row.serial_no] = row
		else:
			# the warranty that runs longest for this item / batch
			key = (row.item_code, row.batch_no or "")
			if key not in by_item or getdate(row.warranty_expiry_date or "1900-01-01") > getdate(by_item[key].warranty_expiry_date or "1900-01-01"):
				by_item[key] = row

	def item_warranty(item_code, batch_no=None):
		return by_item.get((item_code, batch_no or "")) or by_item.get((item_code, ""))

	# a serial with no warranty of its own takes the supplier's warranty on its batch / item
	# (warranties made from a Purchase Receipt can carry only the batch, not the serials)
	units = [
		frappe._dict(
			item_code=d.item_code,
			serial_no=d.name,
			batch_no=d.batch_no,
			qty=1,
			warranty=by_serial.get(d.name) or item_warranty(d.item_code, d.batch_no),
		)
		for d in frappe.get_all(
			"Serial No",
			filters={"warehouse": warehouse, "status": "Active"},
			fields=["name", "item_code", "batch_no"],
			order_by="item_code, name",
		)
	]
	for bin in frappe.get_all(
		"Bin", filters={"warehouse": warehouse, "actual_qty": (">", 0)}, fields=["item_code", "actual_qty"], order_by="item_code"
	):
		has_serial_no, has_batch_no = frappe.get_cached_value("Item", bin.item_code, ["has_serial_no", "has_batch_no"])
		if has_serial_no:
			continue
		lots = (
			[(b.batch_no, b.qty) for b in get_batch_stock(bin.item_code, warehouse)]
			if has_batch_no
			else [(None, bin.actual_qty)]
		)
		for batch_no, qty in lots:
			warranty = item_warranty(bin.item_code, batch_no)
			units.append(frappe._dict(item_code=bin.item_code, serial_no=None, batch_no=batch_no, qty=flt(qty), warranty=warranty))

	rates = dict(
		frappe.get_all("Bin", filters={"warehouse": warehouse}, fields=["item_code", "valuation_rate"], as_list=True)
	)
	result = []
	for unit in units:
		warranty = unit.pop("warranty")
		row = frappe._dict(
			item_code=unit.item_code,
			item_name=frappe.get_cached_value("Item", unit.item_code, "item_name"),
			serial_no=unit.serial_no,
			batch_no=unit.batch_no,
			qty=unit.qty,
			uom=frappe.get_cached_value("Item", unit.item_code, "stock_uom"),
			warehouse=warehouse,
			warranty=warranty.warranty if warranty else None,
			purchase_receipt=warranty.purchase_receipt if warranty else None,
			warranty_expiry_date=warranty.warranty_expiry_date if warranty else None,
			warranty_status=warranty.warranty_status if warranty else NO_WARRANTY,
			rate=(warranty.rate if warranty and warranty.rate else flt(rates.get(unit.item_code))),
		)
		result.append(row)
	return result


def get_batch_stock(item_code, warehouse):
	from erpnext.stock.doctype.batch.batch import get_batch_qty

	return [b for b in (get_batch_qty(warehouse=warehouse, item_code=item_code) or []) if flt(b.qty) > 0]


@frappe.whitelist()
def move_to_scrap(claim):
	"""Move to Scrap: a Material Transfer of the ticked items from the Damaged to the Scrap Warehouse."""
	doc = frappe.get_doc("Supplier Warranty Claim", claim)
	doc.check_permission("write")
	frappe.has_permission("Stock Entry", "create", throw=True)
	if doc.docstatus != 0:
		frappe.throw(_("Items can be moved to scrap only before Replace."))

	rows = [row for row in doc.pending_items() if row.scrap]
	if not rows:
		frappe.throw(_("Tick Move to Scrap on the items to scrap first."))
	if not doc.scrap_warehouse:
		frappe.throw(_("Set the Scrap Warehouse."))
	for row in rows:
		validate_scrappable(row)

	se = frappe.new_doc("Stock Entry")
	se.stock_entry_type = "Material Transfer"
	se.purpose = "Material Transfer"
	se.company = doc.company
	se.set(CLAIM_FIELD, doc.name)
	se.remarks = _("Scrapped from Supplier Warranty Claim {0}").format(doc.name)
	for row in rows:
		se.append(
			"items",
			{
				"item_code": row.item_code,
				"qty": row.qty,
				"s_warehouse": row.warehouse,
				"t_warehouse": doc.scrap_warehouse,
				"use_serial_batch_fields": 0,
				"serial_and_batch_bundle": make_outward_bundle(doc.company, row),
				CLAIM_ITEM_FIELD: row.name,
			},
		)
	# Serial No / Batch No on Stock Entry rows are customised to fetch the item's naming series, which
	# would sit beside the bundle above; the rows are built from the validated claim
	se.flags.ignore_links = True
	se.insert()
	se.submit()

	for row in rows:
		row.scrap_stock_entry = se.name
		row.row_status = SCRAPPED
	doc.save()

	if not doc.pending_items():
		# nothing left to claim from the supplier
		doc.submit()
	return se.name


@frappe.whitelist()
def replace(claim):
	"""Replace: claim the remaining items from the supplier (submits the claim, status In Progress)."""
	doc = frappe.get_doc("Supplier Warranty Claim", claim)
	doc.check_permission("submit")
	if doc.docstatus != 0:
		frappe.throw(_("This claim is already sent for replacement."))
	if not doc.pending_items():
		frappe.throw(_("There are no items left to replace."))
	doc.submit()
	return doc.status


@frappe.whitelist()
def get_replacement_details(claim):
	"""For the Create Stock Entry button: an existing draft, or the items that need a Batch."""
	doc = frappe.get_doc("Supplier Warranty Claim", claim)
	doc.check_permission("read")
	items = sorted({row.item_code for row in doc.pending_items()})
	return {
		"draft": get_replacement_stock_entry(doc.name, docstatus=0),
		"batch_items": [item for item in items if frappe.get_cached_value("Item", item, "has_batch_no")],
	}


@frappe.whitelist()
def make_replacement_stock_entry(claim, batches=None):
	"""Create Stock Entry: a "Replace Items" Stock Entry (Material Receipt) for the replacement units.

	batches: {item_code: Batch} for batch items. Serial Nos are new numbers from the Item's Serial No series."""
	doc = frappe.get_doc("Supplier Warranty Claim", claim)
	doc.check_permission("write")
	frappe.has_permission("Stock Entry", "create", throw=True)

	if doc.docstatus != 1 or doc.status != IN_PROGRESS:
		frappe.throw(_("Click Replace on the claim first."))
	if existing := get_replacement_stock_entry(doc.name, docstatus=0):
		return existing

	batches = frappe.parse_json(batches) if isinstance(batches, str) else (batches or {})
	se = frappe.new_doc("Stock Entry")
	se.stock_entry_type = REPLACE_ITEMS
	se.purpose = "Material Receipt"
	se.company = doc.company
	se.set(CLAIM_FIELD, doc.name)
	se.remarks = _("Replacement from Supplier {0} for Supplier Warranty Claim {1}").format(doc.supplier_name or doc.supplier, doc.name)
	for row in doc.pending_items():
		item = frappe.get_cached_value(
			"Item", row.item_code, ["name", "has_serial_no", "serial_no_series", "has_batch_no"], as_dict=True
		)
		batch_no = batches.get(row.item_code) if item.has_batch_no else None
		if item.has_batch_no:
			if not batch_no:
				frappe.throw(_("Select the Batch for the replacement {0}.").format(frappe.bold(row.item_code)))
			if frappe.db.get_value("Batch", batch_no, "item") != row.item_code:
				frappe.throw(_("Batch {0} is not a batch of Item {1}.").format(batch_no, row.item_code))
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
				"use_serial_batch_fields": 1,
				"serial_no": "\n".join(new_serial_nos(item, row.qty)),
				"batch_no": batch_no,
				CLAIM_ITEM_FIELD: row.name,
			},
		)
	se.set_missing_values()
	# keep the new Serial Nos and the chosen Batch: the Stock Entry Detail customisation fetches the
	# item's naming series into them (restore_replacement_numbers keeps them on later saves)
	se.flags.ignore_links = True
	se.insert()
	return se.name


def new_serial_nos(item, qty):
	if not item.has_serial_no:
		return []
	if not item.serial_no_series:
		frappe.throw(
			_("Set the Serial No Series on Item {0} so new Serial Nos can be made for the replacement.").format(
				frappe.bold(item.name)
			)
		)
	from erpnext.stock.doctype.serial_no.serial_no import get_available_serial_nos

	return get_available_serial_nos(item.serial_no_series, cint(qty))


# ---------------------------------------------------------------- Stock Entry hooks


def restore_replacement_numbers(doc, method=None):
	"""doc_events hook: Stock Entry -> before_validate

	Saving a "Replace Items" Stock Entry fetches the item's naming series into Serial No / Batch No (a
	Stock Entry Detail customisation), replacing the numbers set by Create Stock Entry: put them back."""
	if doc.stock_entry_type != REPLACE_ITEMS or doc.is_new():
		return
	before = doc.get_doc_before_save()
	if not before:
		return
	saved = {row.name: row for row in before.items}
	for row in doc.items:
		old = saved.get(row.name)
		if not old or old.item_code != row.item_code:
			continue
		for field in ("serial_no", "batch_no"):
			value = row.get(field) or ""
			if old.get(field) and ("#" in value or not value):
				row.set(field, old.get(field))


def validate_replacement_serials(doc, method=None):
	"""doc_events hook: Stock Entry -> before_submit"""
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
	if not claim or not frappe.db.exists("Supplier Warranty Claim", claim):
		return
	submitted = doc.docstatus == 1

	if doc.stock_entry_type == REPLACE_ITEMS:
		if frappe.db.get_value("Supplier Warranty Claim", claim, "docstatus") != 1:
			return
		for row in doc.items:
			if not row.get(CLAIM_ITEM_FIELD):
				continue
			frappe.db.set_value(
				"Supplier Warranty Claim Item",
				row.get(CLAIM_ITEM_FIELD),
				{
					"row_status": REPLACED if submitted else PENDING,
					"replacement_serial_no": get_row_serial_nos(row) if submitted else None,
					"replacement_batch_no": get_row_batch_no(row) if submitted else None,
				},
			)
		frappe.db.set_value(
			"Supplier Warranty Claim",
			claim,
			{"status": COMPLETED if submitted else IN_PROGRESS, "replacement_stock_entry": doc.name if submitted else None},
		)
	elif not submitted:
		# a scrap transfer was cancelled: the items are back in the Damaged Warehouse
		for row in doc.items:
			if row.get(CLAIM_ITEM_FIELD):
				frappe.db.set_value(
					"Supplier Warranty Claim Item",
					{"name": row.get(CLAIM_ITEM_FIELD), "scrap_stock_entry": doc.name},
					{"scrap_stock_entry": None, "row_status": PENDING},
				)


def get_row_serial_nos(row):
	bundle = row.serial_and_batch_bundle or frappe.db.get_value(row.doctype, row.name, "serial_and_batch_bundle")
	if bundle:
		return "\n".join(
			frappe.get_all("Serial and Batch Entry", filters={"parent": bundle, "serial_no": ("is", "set")}, pluck="serial_no")
		)
	return row.serial_no


def get_row_batch_no(row):
	bundle = row.serial_and_batch_bundle or frappe.db.get_value(row.doctype, row.name, "serial_and_batch_bundle")
	if bundle:
		return frappe.db.get_value("Serial and Batch Entry", {"parent": bundle, "batch_no": ("is", "set")}, "batch_no")
	return row.batch_no


# ---------------------------------------------------------------- helpers


def get_damaged_warehouse(company):
	return frappe.db.get_value("Warehouse", {"company": company, "is_group": 0, "warehouse_name": DAMAGED_WAREHOUSE_NAME})


def get_scrap_warehouse(company):
	return frappe.db.get_value("Warehouse", {"company": company, "is_group": 0, "warehouse_name": SCRAP_WAREHOUSE_NAME})


def get_stock_qty(item_code, warehouse, batch_no=None):
	if batch_no:
		from erpnext.stock.doctype.batch.batch import get_batch_qty

		return flt(get_batch_qty(batch_no, warehouse, item_code) or 0)
	return flt(frappe.db.get_value("Bin", {"item_code": item_code, "warehouse": warehouse}, "actual_qty"))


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


def unit_key(serial_no, item_code=None, batch_no=None):
	"""A unit in the Damaged Warehouse: its Serial No, or the item and batch of non-serial stock."""
	return serial_no or f"{item_code}|{batch_no or ''}"


def get_claim_of(claimed, row):
	"""Claim a unit is already in. Older claims saved a serialized item's warranty without its
	Serial No; such a row claims every unit of that warranty."""
	return claimed.get(unit_key(row.serial_no, row.item_code, row.batch_no)) or (
		row.get("warranty") and claimed.get(("warranty", row.warranty))
	)


def get_claimed_units(exclude_claim=None):
	"""Unit key -> the Supplier Warranty Claim the unit is already in."""
	claim = frappe.qb.DocType("Supplier Warranty Claim")
	item = frappe.qb.DocType("Supplier Warranty Claim Item")
	query = (
		frappe.qb.from_(item)
		.join(claim)
		.on(claim.name == item.parent)
		.select(item.serial_no, item.item_code, item.batch_no, item.warranty, claim.name)
		.where((item.parenttype == "Supplier Warranty Claim") & (claim.docstatus < 2))
	)
	if exclude_claim:
		query = query.where(claim.name != exclude_claim)
	claimed = {}
	for serial_no, item_code, batch_no, warranty, name in query.run():
		if not serial_no and warranty and frappe.get_cached_value("Item", item_code, "has_serial_no"):
			claimed[("warranty", warranty)] = name
		else:
			claimed[unit_key(serial_no, item_code, batch_no)] = name
	return claimed


def get_replacement_stock_entry(claim, docstatus):
	return frappe.db.get_value(
		"Stock Entry", {CLAIM_FIELD: claim, "stock_entry_type": REPLACE_ITEMS, "docstatus": docstatus}, "name"
	)


def get_warranty_details(warranties=None, posting_date=None, supplier=None, company=None):
	"""Supplier warranties (avera Warranty records from Purchase Receipts), one row per unit for
	serialized items, with the unit's current warehouse, qty, purchase rate and warranty status on
	posting_date."""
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
		query = query.where(warranty.name.isin(list(set(warranties))))
	if supplier:
		query = query.where((receipt.supplier == supplier) | (warranty.supplier == supplier))
	if company:
		query = query.where(warranty.company.isnull() | (warranty.company == company))

	rows = expand_serial_nos(query.run(as_dict=True))
	on_date = getdate(posting_date)
	serial_warehouses = dict(
		frappe.get_all(
			"Serial No",
			filters={"name": ("in", list({row.serial_no for row in rows if row.serial_no}) or [""])},
			fields=["name", "warehouse"],
			as_list=True,
		)
	)
	receipt_rows = {}
	for row in rows:
		receipt_key = (row.purchase_receipt, row.item_code, row.batch_no)
		if receipt_key not in receipt_rows:
			receipt_rows[receipt_key] = get_receipt_row(row)
		receipt_row = receipt_rows[receipt_key]
		row.uom = frappe.get_cached_value("Item", row.item_code, "stock_uom")
		row.rate = flt(receipt_row.valuation_rate) if receipt_row else 0
		if row.serial_no:
			row.qty = 1
			row.warehouse = serial_warehouses.get(row.serial_no)
		else:
			row.qty = flt(receipt_row.stock_qty) if receipt_row else 1
			row.warehouse = receipt_row.warehouse if receipt_row else None
		if not row.warranty_expiry_date:
			row.warranty_status = "No Expiry Date"
		else:
			row.warranty_status = "Valid" if getdate(row.warranty_expiry_date) >= on_date else "Expired"
	return rows


def expand_serial_nos(rows):
	"""One row per unit for serialized items.

	Warranty records made before the receipt's serials were saved on them stand for a whole Purchase
	Receipt line; list each Serial No of that line (from its Serial and Batch Bundle) instead."""
	pending = {}
	for row in rows:
		if not row.serial_no and row.purchase_receipt and frappe.get_cached_value("Item", row.item_code, "has_serial_no"):
			pending.setdefault((row.purchase_receipt, row.item_code), []).append(row)
	if not pending:
		return rows

	units = {}
	for (receipt, item_code), warranties in pending.items():
		lines = frappe.get_all(
			"Purchase Receipt Item",
			filters={"parent": receipt, "parenttype": "Purchase Receipt", "item_code": item_code},
			fields=["serial_and_batch_bundle", "serial_no", "batch_no"],
			order_by="idx",
		)
		# the warranties of a receipt line were created in line order
		for warranty, line in zip(sorted(warranties, key=lambda w: w.warranty), lines):
			units[warranty.warranty] = get_line_units(line)

	expanded = []
	for row in rows:
		if not units.get(row.warranty):
			expanded.append(row)
			continue
		for serial_no, batch_no in units[row.warranty]:
			expanded.append(frappe._dict(row, serial_no=serial_no, batch_no=batch_no or row.batch_no))
	return expanded


def get_line_units(line):
	"""(Serial No, Batch No) of each unit received on a Purchase Receipt line."""
	if line.serial_and_batch_bundle:
		return frappe.get_all(
			"Serial and Batch Entry",
			filters={"parent": line.serial_and_batch_bundle, "serial_no": ("is", "set")},
			fields=["serial_no", "batch_no"],
			order_by="idx",
			as_list=True,
		)
	return [(serial_no.strip(), line.batch_no) for serial_no in (line.serial_no or "").split("\n") if serial_no.strip()]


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
