from frappe.model.document import Document


class MarketplaceOrder(Document):
	def autoname(self):
		from avera.marketplace.orders import get_order_name

		self.name = get_order_name(self.marketplace, self.marketplace_order_id)
