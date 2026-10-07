import frappe
from frappe import _
from frappe.model.document import Document

from avera.marketplace.amazon import TOKEN_CACHE_KEY
from avera.marketplace.orders import validate_payment_account


class AmazonSettings(Document):
	def validate(self):
		self.validate_warehouses()
		validate_payment_account(self)

	def validate_warehouses(self):
		if not self.company:
			return
		for fieldname in ("fbm_warehouse", "fba_warehouse"):
			warehouse = self.get(fieldname)
			if warehouse and frappe.db.get_value("Warehouse", warehouse, "company") != self.company:
				frappe.throw(
					_("{0} {1} does not belong to company {2}.").format(
						self.meta.get_label(fieldname), warehouse, self.company
					)
				)
		if self.fbm_warehouse and self.fbm_warehouse == self.fba_warehouse:
			frappe.throw(_("Use different warehouses for FBM and FBA."))

	def on_update(self):
		credentials = ("lwa_client_id", "lwa_client_secret", "refresh_token", "use_sandbox")
		if any(self.has_value_changed(fieldname) for fieldname in credentials):
			frappe.cache.delete_value(TOKEN_CACHE_KEY)
