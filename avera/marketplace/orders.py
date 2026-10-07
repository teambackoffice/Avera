"""Marketplace-independent order processing.

A marketplace module (e.g. avera.marketplace.noon) turns a marketplace order into a
normalized dict and calls `upsert_order`. From there the same flow applies to every
marketplace:

    order received        -> submitted Sales Order (reserves stock, so the next stock
                             push to every marketplace already excludes it)
    invoice trigger met   -> submitted Sales Invoice with Update Stock (delivers stock)
    payment entry enabled -> submitted Payment Entry against the invoice

Normalized order:
    {
        "order_id": str, "customer_order_no": str, "order_date": datetime,
        "marketplace_warehouse": str, "currency": str, "raw": dict,
        "payment_confirmed": bool (optional),
        "lines": [{"line_id", "sku", "qty", "rate", "marketplace_status",
                   "fulfilment_status", "cancelled": bool, "shipped": bool}],
    }

A line rate of 0 means the marketplace has not sent a price yet (Amazon Pending
orders): the Sales Order then takes the Price List rate, and is updated to the
marketplace price (Update Items) just before the Sales Invoice is made.

Each marketplace module exposes `get_order_config()` returning a frappe._dict with
company, customer, taxes_and_charges, cost_center, invoice_trigger,
create_payment_entry, mode_of_payment, warehouse_map {marketplace code: Warehouse}
and sku_field (the Item field holding the marketplace SKU).
"""

import hashlib
import json
from collections import defaultdict
from zoneinfo import ZoneInfo

import frappe
from frappe import _
from frappe.utils import (
	convert_utc_to_system_timezone,
	flt,
	get_datetime,
	get_link_to_form,
	get_system_timezone,
	getdate,
	now_datetime,
)

INVOICE_ON_ORDER = "On Order Received"
INVOICE_ON_PAYMENT = "On Payment Confirmed"


def get_order_config(marketplace):
	return frappe.get_attr(f"avera.marketplace.{frappe.scrub(marketplace)}.get_order_config")()


def get_order_name(marketplace, order_id):
	return f"{marketplace.upper()}-{order_id}"


def upsert_order(marketplace, order):
	"""Create or update the Marketplace Order and run it through the order flow.

	Unchanged payloads are skipped unless the previous run failed."""
	config = get_order_config(marketplace)
	name = get_order_name(marketplace, order["order_id"])
	payload = json.dumps(order["raw"], sort_keys=True, indent=1, default=str)
	payload_hash = hashlib.sha256(payload.encode()).hexdigest()

	if frappe.db.exists("Marketplace Order", name):
		# Row lock: a webhook and the polling job may deliver the same order at once
		doc = frappe.get_doc("Marketplace Order", name, for_update=True)
		# The lock is held until commit; later reloads must not lock again
		doc.flags.for_update = False
		if doc.payload_hash == payload_hash and doc.status not in ("Pending", "Error"):
			return doc
	else:
		doc = frappe.new_doc("Marketplace Order")
		doc.marketplace = marketplace
		doc.marketplace_order_id = order["order_id"]

	doc.update(
		{
			"customer_order_no": order.get("customer_order_no"),
			"order_date": order.get("order_date"),
			"marketplace_warehouse": order.get("marketplace_warehouse"),
			"warehouse": config.warehouse_map.get(order.get("marketplace_warehouse")),
			"currency": order.get("currency"),
			"payment_confirmed": int(bool(order.get("payment_confirmed"))),
			"payload": payload,
			"payload_hash": payload_hash,
			"last_synced_on": now_datetime(),
		}
	)
	doc.set("items", [])
	for line in order["lines"]:
		doc.append(
			"items",
			{
				"line_id": line["line_id"],
				"sku": line["sku"],
				"item_code": find_item(line["sku"], config.sku_field),
				"qty": flt(line.get("qty")) or 1,
				"rate": flt(line.get("rate")),
				"marketplace_status": line.get("marketplace_status"),
				"fulfilment_status": line.get("fulfilment_status"),
				"cancelled": int(bool(line.get("cancelled"))),
				"shipped": int(bool(line.get("shipped"))),
			},
		)
	doc.flags.ignore_permissions = True
	doc.save()

	process_order(doc, config)
	return doc


def find_item(sku, sku_field):
	if not sku:
		return None
	return frappe.db.get_value("Item", {sku_field: sku}, "name") or frappe.db.get_value(
		"Item", sku, "name"
	)


def process_order(doc, config=None):
	"""Advance the order as far as it can go. A failing step keeps the documents created
	by the earlier steps and marks the order Error, so the next sync retries from there."""
	config = config or get_order_config(doc.marketplace)
	try:
		frappe.db.savepoint("marketplace_order_step")
		_process_order(doc, config)
	except Exception:
		frappe.db.rollback(save_point="marketplace_order_step")
		doc.reload()
		doc.db_set({"status": "Error", "error": frappe.get_traceback(with_context=False)})
	else:
		if doc.status == "Error":
			doc.db_set({"status": status_from_documents(doc), "error": None})
		elif doc.error and doc.status != "Needs Review":
			# a retry that got past the failed step leaves the old error behind
			doc.db_set("error", None)


def status_from_documents(doc):
	if doc.payment_entry:
		return "Paid"
	if doc.sales_invoice:
		return "Invoiced"
	if doc.sales_order:
		return "Order Created"
	return "Pending"


def _process_order(doc, config):
	active = [row for row in doc.items if not row.cancelled]

	if not doc.sales_order:
		if not active:
			doc.db_set("status", "Cancelled")
			return
		validate_order(doc, active)
		so = run_step(make_sales_order, doc, config, active)
		doc.db_set({"sales_order": so.name, "status": "Order Created"})

	if not doc.sales_invoice:
		if not active:
			run_step(cancel_sales_order, doc.sales_order)
			doc.db_set("status", "Cancelled")
			return
		if not invoice_trigger_met(doc, config, active):
			return
		si = run_step(make_sales_invoice, doc, config, active)
		doc.db_set({"sales_invoice": si.name, "status": "Invoiced"})
	elif sum(flt(row.qty) for row in active) < invoiced_qty(doc.sales_invoice):
		doc.db_set(
			{
				"status": "Needs Review",
				"error": _(
					"Items were cancelled on {0} after {1} was created. Create a Sales Return (Credit Note) for them."
				).format(doc.marketplace, get_link_to_form("Sales Invoice", doc.sales_invoice)),
			}
		)
		return

	if config.create_payment_entry and not doc.payment_entry:
		pe = run_step(make_payment_entry, doc, config)
		if pe:
			doc.db_set({"payment_entry": pe.name, "status": "Paid"})


def invoice_trigger_met(doc, config, active):
	if config.invoice_trigger == INVOICE_ON_ORDER:
		return True
	if config.invoice_trigger == INVOICE_ON_PAYMENT:
		return bool(doc.payment_confirmed)
	return all(row.shipped for row in active)


def run_step(fn, *args):
	frappe.db.savepoint("marketplace_order_step")
	return fn(*args)


def validate_order(doc, active):
	if not doc.warehouse:
		frappe.throw(
			_("Marketplace warehouse {0} is not mapped to an ERPNext Warehouse in {1} Settings.").format(
				frappe.bold(doc.marketplace_warehouse), doc.marketplace
			)
		)
	missing = sorted({row.sku for row in active if not row.item_code})
	if missing:
		frappe.throw(
			_("No Item found for SKU(s) {0}. Set the SKU on the Item or use it as the Item Code.").format(
				", ".join(missing)
			)
		)


def make_sales_order(doc, config, active):
	from erpnext.controllers.accounts_controller import get_taxes_and_charges

	order_date = getdate(doc.order_date or now_datetime())
	so = frappe.new_doc("Sales Order")
	so.update(
		{
			"company": config.company,
			"customer": config.customer,
			"transaction_date": order_date,
			"delivery_date": order_date,
			"po_no": doc.customer_order_no or doc.marketplace_order_id,
			"po_date": order_date,
			"currency": doc.currency,
			"set_warehouse": doc.warehouse,
			# keep the marketplace selling price; Pricing Rules must not change it
			"ignore_pricing_rule": 1,
		}
	)

	grouped = defaultdict(float)
	for row in active:
		grouped[(row.item_code, flt(row.rate))] += flt(row.qty)
	for (item_code, rate), qty in grouped.items():
		row = {
			"item_code": item_code,
			"qty": qty,
			"warehouse": doc.warehouse,
			"delivery_date": order_date,
			"cost_center": config.cost_center,
		}
		if rate:
			row["rate"] = rate
		so.append("items", row)

	if config.taxes_and_charges:
		so.taxes_and_charges = config.taxes_and_charges
		so.set("taxes", get_taxes_and_charges("Sales Taxes and Charges Template", config.taxes_and_charges))

	so.flags.ignore_permissions = True
	so.insert()
	so.submit()
	return so


def cancel_sales_order(sales_order):
	so = frappe.get_doc("Sales Order", sales_order)
	if so.docstatus == 1:
		so.flags.ignore_permissions = True
		so.cancel()


def make_sales_invoice(doc, config, active):
	from erpnext.selling.doctype.sales_order.sales_order import make_sales_invoice as map_invoice

	update_sales_order_rates(doc.sales_order, get_marketplace_rates(active))

	remaining = defaultdict(float)
	for row in active:
		remaining[row.item_code] += flt(row.qty)

	si = map_invoice(doc.sales_order, ignore_permissions=True)
	si.update_stock = 1
	si.set_posting_time = 1
	si.posting_date = getdate()

	# Bill only what is still confirmed on the marketplace
	for item in list(si.items):
		item.qty = min(flt(item.qty), remaining[item.item_code])
		remaining[item.item_code] -= item.qty
		if item.qty <= 0:
			si.remove(item)
	if not si.items:
		frappe.throw(_("Nothing left to invoice for Sales Order {0}.").format(doc.sales_order))

	si.flags.ignore_permissions = True
	si.insert()
	si.submit()

	# Release the reservation of items cancelled on the marketplace
	so = frappe.get_doc("Sales Order", doc.sales_order)
	if flt(so.per_billed) < 100:
		so.update_status("Closed")
	return si


def update_sales_order_rates(sales_order, rates):
	"""Set the Sales Order to the marketplace price (the Update Items button), so the
	invoice made from it is billed at that price without over-billing errors."""
	from erpnext.controllers.accounts_controller import update_child_qty_rate

	so = frappe.get_doc("Sales Order", sales_order)
	precision = so.items[0].precision("rate") if so.items else 2
	rows = [
		{
			"docname": row.name,
			"item_code": row.item_code,
			"qty": row.qty,
			"rate": rates.get(row.item_code, row.rate),
			"uom": row.uom,
			"conversion_factor": row.conversion_factor,
			"delivery_date": row.delivery_date,
			"description": row.description,
		}
		for row in so.items
	]
	if any(flt(new["rate"], precision) != flt(row.rate, precision) for new, row in zip(rows, so.items)):
		update_child_qty_rate("Sales Order", json.dumps(rows, default=str), so.name)


def get_marketplace_rates(active):
	"""{item_code: average marketplace unit price} over lines that have a price"""
	amount, qty = defaultdict(float), defaultdict(float)
	for row in active:
		if flt(row.rate):
			amount[row.item_code] += flt(row.rate) * flt(row.qty)
			qty[row.item_code] += flt(row.qty)
	return {item_code: amount[item_code] / qty[item_code] for item_code in amount}


def invoiced_qty(sales_invoice):
	return sum(
		frappe.get_all(
			"Sales Invoice Item", filters={"parent": sales_invoice, "parenttype": "Sales Invoice"}, pluck="qty"
		)
	)


def make_payment_entry(doc, config):
	from erpnext.accounts.doctype.payment_entry.payment_entry import get_payment_entry
	from erpnext.accounts.doctype.sales_invoice.sales_invoice import get_bank_cash_account

	if flt(frappe.db.get_value("Sales Invoice", doc.sales_invoice, "outstanding_amount")) <= 0:
		return None

	account = get_bank_cash_account(config.mode_of_payment, config.company).get("account")
	pe = get_payment_entry("Sales Invoice", doc.sales_invoice, bank_account=account)
	pe.mode_of_payment = config.mode_of_payment
	pe.reference_no = doc.customer_order_no or doc.marketplace_order_id
	pe.reference_date = getdate()
	pe.flags.ignore_permissions = True
	pe.insert()
	pe.submit()
	return pe


def validate_payment_account(settings):
	"""Settings controller helper: the chosen Mode of Payment needs an account for the company."""
	if not (settings.create_payment_entry and settings.mode_of_payment and settings.company):
		return

	if not frappe.db.get_value(
		"Mode of Payment Account",
		{"parent": settings.mode_of_payment, "company": settings.company},
		"default_account",
	):
		frappe.throw(
			_("Set the account for company {0} in Mode of Payment {1} first.").format(
				settings.company, get_link_to_form("Mode of Payment", settings.mode_of_payment)
			)
		)


def from_utc_iso(value):
	"""Marketplace UTC timestamp ('...Z') -> naive datetime in the system time zone"""
	if not value:
		return None
	utc = get_datetime(value.replace("Z", "+00:00")).replace(tzinfo=None)
	return convert_utc_to_system_timezone(utc).replace(tzinfo=None)


def to_utc_iso(value):
	"""Naive system-time-zone datetime -> marketplace UTC timestamp"""
	local = get_datetime(value).replace(tzinfo=ZoneInfo(get_system_timezone()))
	return local.astimezone(ZoneInfo("UTC")).strftime("%Y-%m-%dT%H:%M:%SZ")


@frappe.whitelist()
def retry_order(name):
	"""Re-run the order flow for one Marketplace Order (form button)."""
	frappe.has_permission("Marketplace Order", "write", name, throw=True)
	doc = frappe.get_doc("Marketplace Order", name, for_update=True)
	doc.flags.for_update = False
	process_order(doc)
	return doc.status
