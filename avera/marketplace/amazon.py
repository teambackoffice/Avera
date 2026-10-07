"""Amazon Selling Partner API (SP-API) integration.

Models: https://github.com/amzn/selling-partner-api-models
- Auth: Login with Amazon (LWA) refresh token -> access token (1 hour), sent as
  `x-amz-access-token`. Private app for the seller's own store; no AWS signing.
- Orders: polled with getOrders (LastUpdatedAfter), items from getOrderItems.
  Pending orders (payment not authorized) come without prices.
- Stock: own (FBM) listings only, via patchListingsItem fulfillment_availability.
  Amazon manages FBA stock itself; `get_fba_stock` only compares it with ERPNext.
- Shipment: FBM orders are confirmed with confirmShipment (carrier + tracking).
"""

import json
import time
from datetime import timedelta

import frappe
import requests
from frappe import _
from frappe.utils import add_days, cint, flt, get_datetime, now_datetime

from avera.marketplace.orders import find_item, from_utc_iso, to_utc_iso, upsert_order
from avera.marketplace.stock import get_available_qty

TOKEN_URL = "https://api.amazon.com/auth/o2/token"
# amazon.ae and amazon.sa are both served by the Europe endpoint
BASE_URL = "https://sellingpartnerapi-eu.amazon.com"
SANDBOX_URL = "https://sandbox.sellingpartnerapi-eu.amazon.com"
MARKETPLACES = {
	"amazon.ae": frappe._dict(id="A2VIGQ35RCS4UG", currency="AED"),
	"amazon.sa": frappe._dict(id="A17E79C6D8DWNP", currency="SAR"),
}
USER_AGENT = "Avera-ERPNext/1.0 (Language=Python)"
TOKEN_CACHE_KEY = "avera:amazon_access_token"
SKU_FIELD = "custom_amazon_seller_sku"
SYNC_FIELD = "custom_sync_to_amazon"

ORDER_STATUSES = ("Pending", "Unshipped", "PartiallyShipped", "Shipped", "Canceled", "Unfulfillable")
PAYMENT_CONFIRMED_STATUSES = ("Unshipped", "PartiallyShipped", "Shipped", "InvoiceUnconfirmed")
CANCELLED_STATUSES = ("Canceled", "Unfulfillable")


def get_settings():
	return frappe.get_cached_doc("Amazon Settings")


def get_marketplace(settings=None):
	return MARKETPLACES[(settings or get_settings()).marketplace or "amazon.ae"]


def get_order_config():
	settings = get_settings()
	return frappe._dict(
		company=settings.company,
		customer=settings.customer,
		taxes_and_charges=settings.taxes_and_charges,
		cost_center=settings.cost_center,
		invoice_trigger=settings.invoice_trigger,
		create_payment_entry=cint(settings.create_payment_entry),
		mode_of_payment=settings.mode_of_payment,
		warehouse_map={"MFN": settings.fbm_warehouse, "AFN": settings.fba_warehouse},
		sku_field=SKU_FIELD,
	)


class AmazonClient:
	def __init__(self, settings=None):
		self.settings = settings or get_settings()
		self.api_url = SANDBOX_URL if cint(self.settings.use_sandbox) else BASE_URL
		self.session = requests.Session()
		self.session.headers.update({"User-Agent": USER_AGENT, "Content-Type": "application/json"})

	def get_access_token(self):
		token = frappe.cache.get_value(TOKEN_CACHE_KEY)
		if token:
			return token

		settings = self.settings
		refresh_token = settings.get_password("refresh_token", raise_exception=False)
		client_secret = settings.get_password("lwa_client_secret", raise_exception=False)
		if not (settings.lwa_client_id and client_secret and refresh_token):
			frappe.throw(_("Fill LWA Client ID, LWA Client Secret and Refresh Token in Amazon Settings."))

		response = requests.post(
			TOKEN_URL,
			data={
				"grant_type": "refresh_token",
				"refresh_token": refresh_token,
				"client_id": settings.lwa_client_id,
				"client_secret": client_secret,
			},
			timeout=30,
		)
		if response.status_code != 200:
			frappe.throw(_("Amazon login failed (HTTP {0}): {1}").format(response.status_code, response.text))

		data = response.json()
		# Tokens last an hour; renew a few minutes early
		frappe.cache.set_value(
			TOKEN_CACHE_KEY, data["access_token"], expires_in_sec=max(int(data.get("expires_in", 3600)) - 300, 60)
		)
		return data["access_token"]

	def request(self, method, path, retries=4, **kwargs):
		for attempt in range(retries + 1):
			response = self.session.request(
				method,
				f"{self.api_url}{path}",
				headers={"x-amz-access-token": self.get_access_token()},
				timeout=60,
				**kwargs,
			)
			if response.status_code == 403 and attempt == 0:
				# expired or revoked access token: get a new one once
				frappe.cache.delete_value(TOKEN_CACHE_KEY)
				continue
			if response.status_code in (429, 500, 503) and attempt < retries:
				# throttled: SP-API rate limits are per operation (getOrders ~1/minute)
				time.sleep(min(2 ** (attempt + 1), 60))
				continue
			break

		if not response.ok:
			frappe.throw(
				_("Amazon API {0} {1} failed (HTTP {2}): {3}").format(
					method, path, response.status_code, response.text[:1000]
				)
			)
		return response.json() if response.content else {}


# ------------------------------------------------------------------ orders


def sync_orders():
	"""Scheduled: import new orders and status changes (payment, shipment, cancellation)."""
	settings = get_settings()
	if not cint(settings.enabled) or not settings.refresh_token:
		return

	started_at = now_datetime()
	last_synced = get_datetime(settings.last_order_sync_on) if settings.last_order_sync_on else None
	# First run looks back 7 days; later runs overlap 15 minutes so no change is missed
	since = last_synced - timedelta(minutes=15) if last_synced else add_days(started_at, -7)

	client = AmazonClient(settings)
	params = {
		"MarketplaceIds": get_marketplace(settings).id,
		"LastUpdatedAfter": to_utc_iso(since),
		"OrderStatuses": ",".join(ORDER_STATUSES),
		"MaxResultsPerPage": 100,
	}
	while True:
		payload = client.request("GET", "/orders/v0/orders", params=params).get("payload") or {}
		for order in payload.get("Orders") or []:
			import_order(client, order)
		if not payload.get("NextToken"):
			break
		params["NextToken"] = payload["NextToken"]

	frappe.db.set_single_value("Amazon Settings", "last_order_sync_on", started_at)
	frappe.db.commit()


def import_order(client, order):
	"""Upsert one order in its own transaction so one bad order does not block the rest."""
	try:
		upsert_order("Amazon", normalize_order(order, get_order_items(client, order["AmazonOrderId"])))
		frappe.db.commit()
	except Exception:
		frappe.db.rollback()
		frappe.log_error(title=f"Amazon order {order.get('AmazonOrderId')} import failed")


def get_order_items(client, order_id):
	items, params = [], {}
	while True:
		payload = client.request("GET", f"/orders/v0/orders/{order_id}/orderItems", params=params).get(
			"payload"
		) or {}
		items += payload.get("OrderItems") or []
		if not payload.get("NextToken"):
			return items
		params = {"NextToken": payload["NextToken"]}


def normalize_order(order, items):
	status = order.get("OrderStatus")
	currency = (order.get("OrderTotal") or {}).get("CurrencyCode")
	lines = []
	for item in items:
		ordered = flt(item.get("QuantityOrdered"))
		shipped = flt(item.get("QuantityShipped"))
		# ItemPrice is for the whole line (price x qty); missing while the order is Pending
		amount = money(item.get("ItemPrice")) - money(item.get("PromotionDiscount"))
		currency = currency or (item.get("ItemPrice") or {}).get("CurrencyCode")
		lines.append(
			{
				"line_id": item.get("OrderItemId"),
				"sku": item.get("SellerSKU"),
				"qty": ordered,
				"rate": amount / ordered if ordered and amount > 0 else 0,
				"marketplace_status": status,
				"fulfilment_status": f"{shipped:g} of {ordered:g} shipped",
				"cancelled": status in CANCELLED_STATUSES,
				"shipped": ordered > 0 and shipped >= ordered,
			}
		)

	return {
		"order_id": order["AmazonOrderId"],
		"customer_order_no": order["AmazonOrderId"],
		"order_date": from_utc_iso(order.get("PurchaseDate")),
		"marketplace_warehouse": order.get("FulfillmentChannel"),
		"currency": currency or get_marketplace().currency,
		"payment_confirmed": status in PAYMENT_CONFIRMED_STATUSES,
		"lines": lines,
		"raw": {"order": order, "items": items},
	}


def money(value):
	return flt((value or {}).get("Amount"))


# ------------------------------------------------------------------ stock


def push_stock(item_codes=None):
	"""Send available qty of the FBM Warehouse for the given items (all synced items when None)."""
	settings = get_settings()
	if (
		not cint(settings.enabled)
		or not cint(settings.sync_stock)
		or not settings.refresh_token
		or not settings.seller_id
		or not settings.fbm_warehouse
	):
		return

	filters = {SYNC_FIELD: 1, "disabled": 0}
	if item_codes is not None:
		filters["name"] = ("in", item_codes)
	items = frappe.get_all("Item", filters=filters, fields=["name", SKU_FIELD])
	if not items:
		return

	available = get_available_qty([item.name for item in items], [settings.fbm_warehouse])
	buffer = flt(settings.stock_buffer)
	marketplace_id = get_marketplace(settings).id
	client = AmazonClient(settings)
	failed = []
	for item in items:
		sku = item.get(SKU_FIELD) or item.name
		qty = max(int(available.get((item.name, settings.fbm_warehouse), 0) - buffer), 0)
		try:
			response = client.request(
				"PATCH",
				f"/listings/2021-08-01/items/{settings.seller_id}/{requests.utils.quote(sku, safe='')}",
				params={"marketplaceIds": marketplace_id},
				json={
					"productType": "PRODUCT",
					"patches": [
						{
							"op": "replace",
							"path": "/attributes/fulfillment_availability",
							"value": [{"fulfillment_channel_code": "DEFAULT", "quantity": qty}],
						}
					],
				},
			)
			if response.get("status") != "ACCEPTED":
				failed.append({"sku": sku, "qty": qty, "response": response})
		except Exception as e:
			failed.append({"sku": sku, "qty": qty, "error": str(e)})
		time.sleep(0.2)  # patchListingsItem allows 5 requests per second

	if failed:
		frappe.log_error(title="Amazon stock update: some SKUs failed", message=json.dumps(failed, indent=1))


def push_all_stock():
	"""Scheduled full resync; one call per SKU, so it runs on the long queue."""
	settings = get_settings()
	if not cint(settings.enabled) or not cint(settings.sync_stock):
		return
	frappe.enqueue(
		"avera.marketplace.amazon.run_full_stock_push",
		queue="long",
		timeout=3600,
		job_id="amazon-stock",
		deduplicate=True,
	)


def run_full_stock_push():
	push_stock()
	frappe.db.set_single_value("Amazon Settings", "last_stock_sync_on", now_datetime())


# ------------------------------------------------------------------ shipment


@frappe.whitelist()
def confirm_shipment(name, carrier_code, tracking_number, carrier_name=None):
	"""Tell Amazon that an order you ship yourself (FBM) has shipped (Marketplace Order button)."""
	frappe.has_permission("Marketplace Order", "write", name, throw=True)
	doc = frappe.get_doc("Marketplace Order", name)

	if doc.marketplace != "Amazon" or doc.marketplace_warehouse != "MFN":
		frappe.throw(_("Only orders you ship yourself (FBM) are confirmed to Amazon."))
	if doc.shipment_confirmed_on:
		frappe.throw(_("This shipment was already confirmed on {0}.").format(doc.shipment_confirmed_on))
	if not doc.payment_confirmed:
		frappe.throw(_("Amazon has not confirmed the payment for this order yet. Do not ship it."))
	if carrier_code == "Other" and not carrier_name:
		frappe.throw(_("Enter the Carrier Name when the Carrier Code is Other."))

	active = [row for row in doc.items if not row.cancelled]
	if not active:
		frappe.throw(_("Every item of this order is cancelled."))

	package = {
		"packageReferenceId": "1",
		"carrierCode": carrier_code,
		"trackingNumber": tracking_number,
		"shipDate": to_utc_iso(now_datetime()),
		"orderItems": [{"orderItemId": row.line_id, "quantity": int(row.qty)} for row in active],
	}
	if carrier_name:
		package["carrierName"] = carrier_name

	settings = get_settings()
	AmazonClient(settings).request(
		"POST",
		f"/orders/v0/orders/{doc.marketplace_order_id}/shipmentConfirmation",
		json={"marketplaceId": get_marketplace(settings).id, "packageDetail": package},
	)
	doc.db_set(
		{
			"carrier_code": carrier_code,
			"carrier_name": carrier_name,
			"tracking_number": tracking_number,
			"shipment_confirmed_on": now_datetime(),
		}
	)
	doc.add_comment("Info", _("Shipment confirmed on Amazon: {0} {1}").format(carrier_code, tracking_number))


# ------------------------------------------------------------------ FBA stock


@frappe.whitelist()
def get_fba_stock():
	"""Amazon's FBA quantities next to the ERPNext FBA Warehouse (read only, nothing is changed)."""
	frappe.only_for(("System Manager", "Stock Manager"))
	settings = get_settings()
	if not settings.fba_warehouse:
		frappe.throw(_("Set the FBA Warehouse in Amazon Settings first."))

	marketplace_id = get_marketplace(settings).id
	client = AmazonClient(settings)
	summaries, params = [], {
		"details": "true",
		"granularityType": "Marketplace",
		"granularityId": marketplace_id,
		"marketplaceIds": marketplace_id,
	}
	while True:
		response = client.request("GET", "/fba/inventory/v1/summaries", params=params)
		summaries += (response.get("payload") or {}).get("inventorySummaries") or []
		next_token = (response.get("pagination") or {}).get("nextToken")
		if not next_token:
			break
		params["nextToken"] = next_token
		time.sleep(0.5)  # getInventorySummaries allows 2 requests per second

	rows = []
	for summary in summaries:
		item_code = find_item(summary.get("sellerSku"), SKU_FIELD)
		details = summary.get("inventoryDetails") or {}
		rows.append(
			frappe._dict(
				sku=summary.get("sellerSku"),
				item_code=item_code,
				product_name=summary.get("productName"),
				amazon_fulfillable=flt(details.get("fulfillableQuantity")),
				amazon_total=flt(summary.get("totalQuantity")),
			)
		)

	item_codes = [row.item_code for row in rows if row.item_code]
	erpnext_qty = dict(
		frappe.get_all(
			"Bin",
			filters={"item_code": ("in", item_codes or [""]), "warehouse": settings.fba_warehouse},
			fields=["item_code", "actual_qty"],
			as_list=True,
		)
	)
	for row in rows:
		row.erpnext_qty = flt(erpnext_qty.get(row.item_code)) if row.item_code else None
		row.difference = row.amazon_fulfillable - row.erpnext_qty if row.item_code else None
	return {"warehouse": settings.fba_warehouse, "rows": rows}


# ------------------------------------------------------------------ form buttons


@frappe.whitelist()
def test_connection():
	frappe.only_for("System Manager")
	frappe.cache.delete_value(TOKEN_CACHE_KEY)
	return AmazonClient().request("GET", "/sellers/v1/marketplaceParticipations")


@frappe.whitelist()
def enqueue_sync(what):
	frappe.only_for("System Manager")
	method = {"orders": "sync_orders", "stock": "run_full_stock_push"}[what]
	frappe.enqueue(
		f"avera.marketplace.amazon.{method}", queue="long", timeout=3600, job_id=f"amazon-{what}", deduplicate=True
	)
