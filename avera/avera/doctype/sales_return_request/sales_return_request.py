"""Sales Return Request: approved here (workflow) before the Sales Return (Delivery Note return)
and the Credit Note can be made. The checks on those documents are in avera.api.sales_return_request."""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import add_days, cint, flt, formatdate, getdate

from erpnext.stock.doctype.serial_no.serial_no import get_serial_nos

from avera.api.sales_return_request import LINK_FIELD, RETURN_WINDOW_FIELD


class SalesReturnRequest(Document):
	def validate(self):
		self.validate_delivery_note()
		self.validate_items()
		self.validate_return_window()

	def validate_delivery_note(self):
		dn = frappe.db.get_value(
			"Delivery Note",
			self.delivery_note,
			["customer", "company", "currency", "docstatus", "is_return"],
			as_dict=True,
		)
		if not dn or dn.docstatus != 1 or dn.is_return:
			frappe.throw(_("Delivery Order No. {0} must be a submitted Delivery Note").format(self.delivery_note))
		if dn.customer != self.customer:
			frappe.throw(_("Delivery Note {0} is for customer {1}, not {2}").format(self.delivery_note, dn.customer, self.customer))
		self.company = dn.company
		self.currency = dn.currency

	def validate_items(self):
		returnable = get_returnable_qty(self.delivery_note)
		dn = None
		self.total_qty = self.total = 0
		for row in self.items:
			if not row.dn_detail or row.delivery_note != self.delivery_note:
				frappe.throw(
					_("Row {0}: item {1} is not from Delivery Note {2}. Use Get Items From to fetch the items again.").format(
						row.idx, row.item_code, self.delivery_note
					)
				)
			row.delivered_qty = returnable.get(row.dn_detail, 0)
			if flt(row.qty) <= 0:
				frappe.throw(_("Row {0}: Return Qty must be greater than 0").format(row.idx))
			if flt(row.qty) > row.delivered_qty:
				frappe.throw(
					_("Row {0}: Return Qty {1} for item {2} is more than the returnable qty {3}").format(
						row.idx, flt(row.qty), row.item_code, row.delivered_qty
					)
				)
			if row.serial_no or frappe.get_cached_value("Item", row.item_code, "has_serial_no"):
				dn = dn or frappe.get_doc("Delivery Note", self.delivery_note)
				self.validate_serial_nos(row, dn)
			row.amount = flt(row.qty) * flt(row.rate)
			self.total_qty += flt(row.qty)
			self.total += row.amount

	def validate_serial_nos(self, row, dn):
		serial_nos = get_serial_nos(row.serial_no)
		if len(serial_nos) != flt(row.qty):
			frappe.throw(
				_("Row {0}: enter {1} Serial No(s) for item {2}, one for each unit returned ({3} entered)").format(
					row.idx, flt(row.qty), row.item_code, len(serial_nos)
				)
			)
		returnable = get_returnable_serial_nos(dn, row.dn_detail)
		if invalid := [serial_no for serial_no in serial_nos if serial_no not in returnable]:
			frappe.throw(
				_("Row {0}: Serial No {1} was not delivered on {2} or is already returned").format(
					row.idx, ", ".join(invalid), self.delivery_note
				)
			)
		row.serial_no = "\n".join(serial_nos)

	def validate_return_window(self):
		if not frappe.get_meta("Customer").has_field(RETURN_WINDOW_FIELD):
			# the field comes from the avera.patches.add_sales_return_request patch (bench migrate)
			return
		days = cint(frappe.db.get_value("Customer", self.customer, RETURN_WINDOW_FIELD))
		if not days:
			# no Return Window set on the customer: no limit
			self.return_window_till = None
			return

		delivered_on = frappe.db.get_value("Delivery Note", self.delivery_note, "posting_date")
		self.return_window_till = add_days(delivered_on, days)
		if getdate(self.transaction_date) > getdate(self.return_window_till):
			frappe.throw(
				_("The return window for {0} is {1} days from delivery ({2}); it ended on {3}.").format(
					self.customer_name or self.customer, days, formatdate(delivered_on), formatdate(self.return_window_till)
				),
				title=_("Return Window Expired"),
			)


def get_returnable_serial_nos(dn, dn_detail):
	from erpnext.controllers.sales_and_purchase_return import get_returned_serial_nos
	from erpnext.stock.serial_batch_bundle import get_serial_nos as get_bundle_serial_nos

	row = dn.getone("items", {"name": dn_detail})
	if not row:
		return []
	delivered = get_bundle_serial_nos(row.serial_and_batch_bundle) if row.serial_and_batch_bundle else get_serial_nos(row.serial_no)
	returned = set(get_returned_serial_nos(row, dn))
	return [serial_no for serial_no in delivered if serial_no not in returned]


def get_returnable_qty(delivery_note):
	"""Delivery Note Item name -> qty delivered and not yet returned."""
	rows = frappe.get_all(
		"Delivery Note Item", filters={"parent": delivery_note, "parenttype": "Delivery Note"}, fields=["name", "qty"]
	)
	returned = dict(
		frappe.db.sql(
			"""select dni.dn_detail, sum(abs(dni.qty))
			from `tabDelivery Note Item` dni join `tabDelivery Note` dn on dn.name = dni.parent
			where dn.docstatus = 1 and dn.is_return = 1 and dn.return_against = %s
			group by dni.dn_detail""",
			delivery_note,
		)
	)
	return {row.name: flt(row.qty) - flt(returned.get(row.name)) for row in rows}


@frappe.whitelist()
def get_return_details(sales_order=None, delivery_note=None):
	"""Get Items From: the Delivery Note and Sales Invoice of a Sales Order, and the returnable items."""
	if not (sales_order or delivery_note):
		return {}

	if sales_order and not delivery_note:
		delivery_note = next(iter(_get_delivery_notes(sales_order)), None)
		if not delivery_note:
			frappe.throw(_("Sales Order {0} has no submitted Delivery Note to return against").format(sales_order))

	dn = frappe.get_doc("Delivery Note", delivery_note)
	dn.check_permission("read")
	sales_order = sales_order or next((row.against_sales_order for row in dn.items if row.against_sales_order), None)
	returnable = get_returnable_qty(dn.name)

	return {
		"customer": dn.customer,
		"company": dn.company,
		"sales_order": sales_order,
		"delivery_note": dn.name,
		"sales_invoice": _get_sales_invoice(dn, sales_order),
		"items": [
			{
				"item_code": row.item_code,
				"item_name": row.item_name,
				"qty": returnable[row.name],
				"delivered_qty": returnable[row.name],
				"uom": row.uom,
				"serial_no": "\n".join(get_returnable_serial_nos(dn, row.name)),
				"rate": row.rate,
				"sales_order": row.against_sales_order,
				"so_detail": row.so_detail,
				"delivery_note": dn.name,
				"dn_detail": row.name,
			}
			for row in dn.items
			if returnable.get(row.name, 0) > 0
		],
	}


def _get_delivery_notes(sales_order):
	return frappe.get_all(
		"Delivery Note",
		filters=[["Delivery Note Item", "against_sales_order", "=", sales_order], ["docstatus", "=", 1], ["is_return", "=", 0]],
		order_by="posting_date desc, creation desc",
		pluck="name",
		distinct=True,
	)


def _get_sales_invoice(dn, sales_order):
	if invoice := next((row.against_sales_invoice for row in dn.items if row.against_sales_invoice), None):
		return invoice
	for field, value in (("delivery_note", dn.name), ("sales_order", sales_order)):
		if value and (
			invoice := frappe.get_all(
				"Sales Invoice",
				filters=[["Sales Invoice Item", field, "=", value], ["docstatus", "=", 1], ["is_return", "=", 0]],
				order_by="posting_date desc",
				pluck="name",
				limit=1,
			)
		):
			return invoice[0]


@frappe.whitelist()
def make_sales_return(source_name):
	"""Delivery Note return for the approved request's items and quantities."""
	from erpnext.controllers.sales_and_purchase_return import make_return_doc

	request = _get_approved_request(source_name)
	if existing := frappe.db.get_value("Delivery Note", {LINK_FIELD: request.name, "docstatus": ["<", 2]}):
		frappe.throw(_("Sales Return {0} is already made for this request").format(existing))

	requested = {row.dn_detail: row for row in request.items}
	doc = make_return_doc("Delivery Note", request.delivery_note)
	doc.items = [row for row in doc.items if row.dn_detail in requested]
	for row in doc.items:
		row.qty = -flt(requested[row.dn_detail].qty)
		row.stock_qty = row.qty * flt(row.conversion_factor or 1)
		if serial_no := requested[row.dn_detail].serial_no:
			# only the units being returned: the bundle is rebuilt from these serials on save
			row.serial_no = serial_no
			row.serial_and_batch_bundle = None
			row.use_serial_batch_fields = 1
	doc.set(LINK_FIELD, request.name)
	return doc


@frappe.whitelist()
def make_credit_note(source_name):
	"""Credit Note (Sales Invoice return) for the approved request's items and quantities."""
	from erpnext.controllers.sales_and_purchase_return import make_return_doc

	request = _get_approved_request(source_name)
	if not request.sales_invoice:
		frappe.throw(_("Set the Sales Invoice No. on the request first"))
	if existing := frappe.db.get_value("Sales Invoice", {LINK_FIELD: request.name, "docstatus": ["<", 2]}):
		frappe.throw(_("Credit Note {0} is already made for this request").format(existing))

	by_dn = {row.dn_detail: flt(row.qty) for row in request.items}
	by_so = {row.so_detail: flt(row.qty) for row in request.items if row.so_detail}
	doc = make_return_doc("Sales Invoice", request.sales_invoice)
	items = []
	for row in doc.items:
		# invoice rows point at the delivered row (invoice made from the DN) or at the order row
		qty = by_dn.pop(row.dn_detail, None) if row.dn_detail else by_so.pop(row.so_detail, None)
		if qty:
			row.qty = -qty
			row.stock_qty = row.qty * flt(row.conversion_factor or 1)
			items.append(row)
	if not items:
		frappe.throw(_("None of the requested items are on Sales Invoice {0}").format(request.sales_invoice))
	doc.items = items
	doc.set(LINK_FIELD, request.name)
	return doc


def _get_approved_request(name):
	request = frappe.get_doc("Sales Return Request", name)
	request.check_permission("read")
	if request.docstatus != 1:
		frappe.throw(_("Sales Return Request {0} is not approved yet").format(name))
	return request
