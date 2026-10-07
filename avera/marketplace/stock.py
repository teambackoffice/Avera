"""Near real-time stock sync to marketplaces.

Bin quantities are written with direct SQL, so Bin doc events never fire. Instead the
documents that change actual or reserved qty (Stock Ledger Entry, Sales Order) queue
their items in a Redis set after commit, and `push_queued_stock` (every minute) sends
those items to every enabled marketplace. A periodic full sync in each marketplace
module covers anything missed (reposting, manual Bin corrections).
"""

import frappe
from frappe.utils import flt

STOCK_QUEUE = "avera:marketplace_stock_queue"

# Marketplace modules exposing push_stock(item_codes)
MARKETPLACES = ("noon", "amazon")


def queue_stock_update(doc, method=None):
	if doc.doctype in ("Stock Ledger Entry", "Item"):
		item_codes = {doc.get("item_code") or doc.name}
	else:
		item_codes = {row.item_code for row in doc.get("items") or [] if row.get("item_code")}

	if item_codes:
		frappe.db.after_commit.add(lambda: frappe.cache.sadd(STOCK_QUEUE, *item_codes))


def push_queued_stock():
	item_codes = [frappe.safe_decode(code) for code in frappe.cache.smembers(STOCK_QUEUE)]
	if not item_codes:
		return

	# Remove before reading quantities: anything committed after this is queued again
	frappe.cache.srem(STOCK_QUEUE, *item_codes)
	for marketplace in MARKETPLACES:
		try:
			frappe.get_attr(f"avera.marketplace.{marketplace}.push_stock")(item_codes)
		except Exception:
			frappe.cache.sadd(STOCK_QUEUE, *item_codes)
			frappe.log_error(title=f"{marketplace.title()} stock push failed")


def get_available_qty(item_codes, warehouses):
	"""{(item_code, warehouse): actual qty minus qty reserved for open Sales Orders}"""
	bins = frappe.get_all(
		"Bin",
		filters={"item_code": ("in", item_codes), "warehouse": ("in", warehouses)},
		fields=["item_code", "warehouse", "actual_qty", "reserved_qty"],
	)
	return {
		(row.item_code, row.warehouse): flt(row.actual_qty) - flt(row.reserved_qty) for row in bins
	}
