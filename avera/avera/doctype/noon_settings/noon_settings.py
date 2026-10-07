import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import get_url

from avera.marketplace.noon import SESSION_CACHE_KEY, load_credentials


class NoonSettings(Document):
	@property
	def webhook_url(self):
		return get_url("/api/method/avera.marketplace.noon.webhook")

	def validate(self):
		self.validate_credentials()
		self.validate_warehouses()
		self.validate_mode_of_payment()

	def validate_mode_of_payment(self):
		if not (self.create_payment_entry and self.mode_of_payment and self.company):
			return

		if not frappe.db.get_value(
			"Mode of Payment Account",
			{"parent": self.mode_of_payment, "company": self.company},
			"default_account",
		):
			frappe.throw(
				_("Set the account for company {0} in Mode of Payment {1} first.").format(
					self.company, frappe.utils.get_link_to_form("Mode of Payment", self.mode_of_payment)
				)
			)

	def validate_credentials(self):
		if not self.credentials_file:
			self.project_code = self.key_id = None
			return

		credentials, file = load_credentials(self.credentials_file)
		if not file.is_private:
			frappe.throw(_("Attach the Service Account Key File as a private file, it contains your private key."))
		self.project_code = credentials["project_code"]
		self.key_id = credentials["key_id"]

	def validate_warehouses(self):
		codes = [row.noon_warehouse_code for row in self.warehouses]
		duplicates = {code for code in codes if codes.count(code) > 1}
		if duplicates:
			frappe.throw(_("Noon Warehouse Code {0} is mapped more than once.").format(", ".join(duplicates)))

		if self.company:
			for row in self.warehouses:
				if frappe.db.get_value("Warehouse", row.warehouse, "company") != self.company:
					frappe.throw(
						_("Row #{0}: Warehouse {1} does not belong to company {2}.").format(
							row.idx, row.warehouse, self.company
						)
					)

	def on_update(self):
		if self.has_value_changed("credentials_file"):
			frappe.cache.delete_value(SESSION_CACHE_KEY)
