"""noon Partner API integration (Fulfilled by Partner Integration - FBPI).

Docs: https://noon-docs.noonpartners.dev
- Auth: RS256 JWT from the service account key -> session cookie (valid 30 days)
- Orders: FBPI::ORDER_SYNC webhook (payload has only order_nr) + polling fallback
- Stock: absolute quantity per partner SKU and integration warehouse
"""

import hmac
import json
import time
import uuid
from datetime import timedelta
from zoneinfo import ZoneInfo

import frappe
import jwt
import requests
from frappe import _
from frappe.utils import (
	add_days,
	cint,
	convert_utc_to_system_timezone,
	flt,
	get_datetime,
	get_system_timezone,
	now_datetime,
)

from avera.marketplace.orders import upsert_order
from avera.marketplace.stock import get_available_qty

BASE_URL = "https://noon-api-gateway.noon.partners"
SANDBOX_URL = "https://noon-sandbox-api-gateway.noon.partners"
USER_AGENT = "Avera-ERPNext/1.0"
SESSION_CACHE_KEY = "avera:noon_session_cookies"
SKU_FIELD = "custom_noon_partner_sku"
SYNC_FIELD = "custom_sync_to_noon"
STOCK_BATCH_SIZE = 100

CANCELLED_STATUS = "MP_ITEM_STATUS_CANCELLED"
OUT_OF_STOCK_STATUS = "INTEGRATION_ITEM_STATUS_OUT_OF_STOCK"
SHIPPED_STATUS = "INTEGRATION_ITEM_STATUS_SHIPPED"


def get_settings():
	return frappe.get_cached_doc("Noon Settings")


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
		warehouse_map={row.noon_warehouse_code: row.warehouse for row in settings.warehouses},
		sku_field=SKU_FIELD,
	)


def load_credentials(file_url):
	file = frappe.get_doc("File", {"file_url": file_url})
	try:
		credentials = json.loads(file.get_content())
	except ValueError:
		frappe.throw(_("The Service Account Key File is not valid JSON."))

	missing = [key for key in ("key_id", "private_key", "project_code") if not credentials.get(key)]
	if missing:
		frappe.throw(_("The Service Account Key File is missing: {0}").format(", ".join(missing)))
	return credentials, file


class NoonClient:
	def __init__(self, settings=None):
		self.settings = settings or get_settings()
		self.session = requests.Session()
		self.session.headers.update({"User-Agent": USER_AGENT})
		# The sandbox has no identity service: login always goes to production
		self.api_url = SANDBOX_URL if cint(self.settings.use_sandbox) else BASE_URL
		cookies = frappe.cache.get_value(SESSION_CACHE_KEY)
		if cookies:
			self.session.cookies.update(cookies)
		else:
			self.login()

	def login(self):
		if not self.settings.credentials_file:
			frappe.throw(_("Attach the Service Account Key File in Noon Settings."))

		credentials, _file = load_credentials(self.settings.credentials_file)
		token = jwt.encode(
			{"sub": credentials["key_id"], "iat": int(time.time()), "jti": str(uuid.uuid4())},
			credentials["private_key"],
			algorithm="RS256",
		)
		self.session.cookies.clear()
		response = self.session.post(
			f"{BASE_URL}/identity/public/v1/api/login",
			json={"token": token, "default_project_code": credentials["project_code"]},
			timeout=30,
		)
		if response.status_code != 200:
			frappe.throw(_("Noon login failed (HTTP {0}): {1}").format(response.status_code, response.text))

		# The session lasts 30 days; re-login earlier to be safe, and on any 401
		frappe.cache.set_value(
			SESSION_CACHE_KEY, self.session.cookies.get_dict(), expires_in_sec=20 * 24 * 60 * 60
		)

	def request(self, method, path, **kwargs):
		response = self.session.request(method, f"{self.api_url}{path}", timeout=60, **kwargs)
		if response.status_code == 401:
			frappe.cache.delete_value(SESSION_CACHE_KEY)
			self.login()
			response = self.session.request(method, f"{self.api_url}{path}", timeout=60, **kwargs)

		if not response.ok:
			frappe.throw(
				_("Noon API {0} {1} failed (HTTP {2}): {3}").format(
					method, path, response.status_code, response.text[:1000]
				)
			)
		return response.json() if response.content else {}


# ------------------------------------------------------------------ orders


@frappe.whitelist(allow_guest=True, methods=["POST"])
def webhook():
	"""FBPI order webhook. Configure in Seller Lab with the Webhook API Key from Noon Settings.

	noon expects a 2xx quickly and retries otherwise, so the order is only queued here."""
	settings = get_settings()
	expected = settings.get_password("webhook_api_key", raise_exception=False)
	if not cint(settings.enabled) or not expected or not hmac.compare_digest(get_request_api_key(), expected):
		raise frappe.AuthenticationError

	data = frappe.request.get_json(silent=True) or {}
	order_nr = (data.get("payload") or {}).get("order_nr")
	if data.get("event_type") == "FBPI::ORDER_SYNC" and order_nr:
		frappe.enqueue(
			"avera.marketplace.noon.sync_order",
			order_nr=order_nr,
			job_id=f"noon-order-{order_nr}",
			deduplicate=True,
		)
	else:
		# Still answer 200 so noon does not retry an event we cannot use
		frappe.log_error(title="Noon webhook: unexpected event", message=json.dumps(data, indent=1))

	return {"status": "ok"}


def get_request_api_key():
	"""The header noon uses for the warehouse API key is not documented; accept the usual ones."""
	headers = frappe.request.headers
	key = headers.get("x-api-key") or headers.get("api-key") or headers.get("Authorization") or ""
	if key.lower().startswith("bearer "):
		key = key[7:]
	return key.strip()


def sync_order(order_nr):
	if frappe.session.user == "Guest":
		frappe.set_user("Administrator")

	order = NoonClient().request("GET", f"/fbpi/v1/fbpi-order/{order_nr}/get")
	upsert_order("Noon", normalize_order(order))


def sync_orders():
	"""Scheduled: import new orders and refresh open ones (shipments, cancellations)."""
	settings = get_settings()
	if not cint(settings.enabled) or not settings.credentials_file or not settings.warehouses:
		return

	started_at = now_datetime()
	last_synced = get_datetime(settings.last_order_sync_on) if settings.last_order_sync_on else None
	# First run looks back 7 days; later runs overlap 1 hour so no order is missed
	since = last_synced - timedelta(hours=1) if last_synced else add_days(started_at, -7)

	client = NoonClient(settings)
	seen = set()
	for row in settings.warehouses:
		filters = {"warehouse_code": row.noon_warehouse_code, "created_after": to_utc_iso(since)}
		next_token = ""
		while True:
			response = client.request(
				"POST", "/fbpi/v1/fbpi-orders/list", params={"next_token": next_token}, json=filters
			)
			for order in response.get("orders") or []:
				seen.add(order["fbpi_order_nr"])
				import_order(order)
			next_token = response.get("next_token")
			if not next_token or not response.get("orders"):
				break

	open_orders = frappe.get_all(
		"Marketplace Order",
		filters={
			"marketplace": "Noon",
			"status": ("in", ("Pending", "Order Created", "Error")),
			"order_date": (">=", add_days(started_at, -60)),
		},
		pluck="marketplace_order_id",
	)
	for order_nr in set(open_orders) - seen:
		try:
			import_order(client.request("GET", f"/fbpi/v1/fbpi-order/{order_nr}/get"))
		except Exception:
			frappe.db.rollback()
			frappe.log_error(title=f"Noon order {order_nr} refresh failed")

	frappe.db.set_single_value("Noon Settings", "last_order_sync_on", started_at)
	frappe.db.commit()


def import_order(order):
	"""Upsert one order in its own transaction so one bad order does not block the rest."""
	try:
		upsert_order("Noon", normalize_order(order))
		frappe.db.commit()
	except Exception:
		frappe.db.rollback()
		frappe.log_error(title=f"Noon order {order.get('fbpi_order_nr')} import failed")


def normalize_order(order):
	lines = []
	for item in order.get("items") or []:
		integration_status = item.get("integration_status")
		lines.append(
			{
				"line_id": item.get("mp_item_nr"),
				"sku": item.get("partner_sku"),
				"qty": 1,  # FBPI has one mp_item_nr per unit
				"rate": flt(item.get("delivered_invoice_price")),
				"marketplace_status": item.get("mp_status"),
				"fulfilment_status": integration_status,
				"cancelled": item.get("mp_status") == CANCELLED_STATUS or integration_status == OUT_OF_STOCK_STATUS,
				"shipped": integration_status == SHIPPED_STATUS,
			}
		)

	return {
		"order_id": order["fbpi_order_nr"],
		"customer_order_no": order.get("mp_order_nr"),
		"order_date": from_utc_iso(order.get("order_created_at")),
		"marketplace_warehouse": order.get("warehouse_code"),
		"currency": (order.get("currency_code") or "").upper() or None,
		"lines": lines,
		"raw": order,
	}


def from_utc_iso(value):
	if not value:
		return None
	utc = get_datetime(value.replace("Z", "+00:00")).replace(tzinfo=None)
	return convert_utc_to_system_timezone(utc).replace(tzinfo=None)


def to_utc_iso(value):
	local = get_datetime(value).replace(tzinfo=ZoneInfo(get_system_timezone()))
	return local.astimezone(ZoneInfo("UTC")).strftime("%Y-%m-%dT%H:%M:%SZ")


# ------------------------------------------------------------------ stock


def push_stock(item_codes=None):
	"""Send available qty for the given items (all synced items when None) to every mapped warehouse."""
	settings = get_settings()
	if not cint(settings.enabled) or not cint(settings.sync_stock) or not settings.credentials_file:
		return

	mappings = [row for row in settings.warehouses if cint(row.sync_stock)]
	if not mappings:
		return

	filters = {SYNC_FIELD: 1, "disabled": 0}
	if item_codes is not None:
		filters["name"] = ("in", item_codes)
	items = frappe.get_all("Item", filters=filters, fields=["name", SKU_FIELD])
	if not items:
		return

	available = get_available_qty([item.name for item in items], [row.warehouse for row in mappings])
	buffer = flt(settings.stock_buffer)
	payload = [
		{
			"warehouse_code": row.noon_warehouse_code,
			"partner_sku": item.get(SKU_FIELD) or item.name,
			"qty": max(int(available.get((item.name, row.warehouse), 0) - buffer), 0),
		}
		for item in items
		for row in mappings
	]

	client = NoonClient(settings)
	failed = []
	for start in range(0, len(payload), STOCK_BATCH_SIZE):
		response = client.request(
			"POST", "/stock/v1/stock-update", json={"items": payload[start : start + STOCK_BATCH_SIZE]}
		)
		failed += [
			row for row in response.get("items") or [] if (row.get("status") or {}).get("status_code", "OK") != "OK"
		]

	if failed:
		frappe.log_error(title="Noon stock update: some SKUs failed", message=json.dumps(failed, indent=1))


def push_all_stock():
	"""Scheduled full resync."""
	settings = get_settings()
	if not cint(settings.enabled) or not cint(settings.sync_stock):
		return
	push_stock()
	frappe.db.set_single_value("Noon Settings", "last_stock_sync_on", now_datetime())


# ------------------------------------------------------------------ form buttons


@frappe.whitelist()
def test_connection():
	frappe.only_for("System Manager")
	frappe.cache.delete_value(SESSION_CACHE_KEY)
	return NoonClient().request("GET", "/identity/v1/whoami")


@frappe.whitelist()
def enqueue_sync(what):
	frappe.only_for("System Manager")
	method = {"orders": "sync_orders", "stock": "push_all_stock"}[what]
	frappe.enqueue(f"avera.marketplace.noon.{method}", queue="long", job_id=f"noon-{what}", deduplicate=True)
