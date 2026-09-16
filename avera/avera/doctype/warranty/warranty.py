import frappe
from frappe.utils import getdate, today
from frappe.model.document import Document


class Warranty(Document):

	def validate(self):
		if self.warranty_expiry_date and getdate(self.warranty_expiry_date) < getdate(today()):
			frappe.msgprint(
				"Warning: Warranty expired on {0}.".format(
					frappe.utils.formatdate(self.warranty_expiry_date)
				),
				title="Warranty Expired",
				indicator="orange",
			)

		if self.batch_expiry_date and getdate(self.batch_expiry_date) < getdate(today()):
			frappe.msgprint(
				"Warning: Batch expired on {0}.".format(
					frappe.utils.formatdate(self.batch_expiry_date)
				),
				title="Batch Expired",
				indicator="red",
			)

	def before_submit(self):
		if (
			self.batch_expiry_date
			and self.warranty_expiry_date
			and getdate(self.batch_expiry_date) > getdate(self.warranty_expiry_date)
		):
			frappe.msgprint(
				"The Supplier Warranty expires after the Customer Warranty. "
				"Please review the warranty dates before submitting.",
				title="Warranty Notice",
				indicator="orange",
			)