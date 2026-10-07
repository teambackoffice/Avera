"""Console helpers to test the marketplace order flow without a marketplace account.

	bench --site <site> console
	from avera.marketplace.simulate import *
	send("T1", ("SKU1", 2500, C, ACK))

Each unit is (partner_sku, price, C or X, ACK or SHIP). Sending the same order number
again updates that order, e.g. to mark units shipped or cancelled.
"""

import frappe

from avera.marketplace.noon import normalize_order
from avera.marketplace.orders import upsert_order

C, X = "MP_ITEM_STATUS_CONFIRMED", "MP_ITEM_STATUS_CANCELLED"
ACK, SHIP = "INTEGRATION_ITEM_STATUS_ACKNOWLEDGED", "INTEGRATION_ITEM_STATUS_SHIPPED"

__all__ = ["ACK", "C", "SHIP", "X", "send"]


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
	doc = upsert_order("Noon", normalize_order(order))
	doc.reload()
	frappe.db.commit()
	print(doc.name, doc.status, doc.sales_order, doc.sales_invoice, doc.payment_entry)
	if doc.error:
		print(doc.error.strip().splitlines()[-1])
