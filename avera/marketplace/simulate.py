"""Console helpers to test the marketplace order flow without a marketplace account.

	bench --site <site> console
	from avera.marketplace.simulate import *
	send("T1", ("SKU1", 2500, C, ACK))

Each unit is (partner_sku, price, C or X, ACK or SHIP). Sending the same order number
again updates that order, e.g. to mark units shipped or cancelled.

Amazon orders take a status and (seller_sku, qty, price) lines; Pending orders carry no
price, like the real API:

	amazon("A1", "Pending", ("SKU1", 1, 2500))
	amazon("A1", "Unshipped", ("SKU1", 1, 2500))
"""

import frappe

from avera.marketplace import amazon as amazon_api
from avera.marketplace.noon import normalize_order
from avera.marketplace.orders import upsert_order

C, X = "MP_ITEM_STATUS_CONFIRMED", "MP_ITEM_STATUS_CANCELLED"
ACK, SHIP = "INTEGRATION_ITEM_STATUS_ACKNOWLEDGED", "INTEGRATION_ITEM_STATUS_SHIPPED"

__all__ = ["ACK", "C", "SHIP", "X", "amazon", "send"]


def send(order_nr, *units, warehouse_code="WH-TEST"):
	"""Feed a fake Noon order into the order flow, commit, and print the result."""
	order = {
		"fbpi_order_nr": order_nr,
		"mp_order_nr": "NF" + order_nr,
		"currency_code": "AED",
		"warehouse_code": warehouse_code,
		"order_created_at": "2026-10-06T08:00:00Z",
		"items": [
			{
				"mp_item_nr": f"{order_nr}-{i}",
				"partner_sku": sku,
				"mp_status": mp_status,
				"integration_status": integration_status,
				"delivered_invoice_price": price,
			}
			for i, (sku, price, mp_status, integration_status) in enumerate(units, 1)
		],
	}
	report(upsert_order("Noon", normalize_order(order)))


def amazon(order_id, status, *lines, channel="MFN"):
	"""Feed a fake Amazon order (status Pending, Unshipped, Shipped, Canceled...) into the order flow.

	channel: MFN (you ship, FBM Warehouse) or AFN (Amazon ships, FBA Warehouse)."""
	order = {
		"AmazonOrderId": order_id,
		"PurchaseDate": "2026-10-07T08:00:00Z",
		"OrderStatus": status,
		"FulfillmentChannel": channel,
	}
	items = []
	for i, (sku, qty, price) in enumerate(lines, 1):
		item = {
			"OrderItemId": f"{order_id}-{i}",
			"SellerSKU": sku,
			"QuantityOrdered": 0 if status == "Canceled" else qty,
			"QuantityShipped": qty if status == "Shipped" else 0,
		}
		if status != "Pending":
			item["ItemPrice"] = {"CurrencyCode": "AED", "Amount": str(price * qty)}
		items.append(item)
	report(upsert_order("Amazon", amazon_api.normalize_order(order, items)))


def report(doc):
	doc.reload()
	frappe.db.commit()
	print(doc.name, doc.status, doc.sales_order, doc.sales_invoice, doc.payment_entry)
	if doc.error:
		print(doc.error.strip().splitlines()[-1])
