# Copyright (c) 2026, reshma and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import date_diff, flt, getdate


class EndofService(Document):
	def validate(self):
		self.validate_dates()
		self.validate_duplicate()
		self.set_years_of_service()
		self.set_status()

	def on_submit(self):
		self.set_status()

	def on_cancel(self):
		self.set_status()

	def set_status(self):
		self.status = {0: "Draft", 1: "Submitted", 2: "Cancelled"}[self.docstatus or 0]
		if self.docstatus:
			self.db_set("status", self.status, update_modified=False)

	def validate_dates(self):
		if (
			self.date_of_joining
			and self.last_working_date
			and getdate(self.last_working_date) < getdate(self.date_of_joining)
		):
			frappe.throw(_("Last Working Date cannot be before the Date of Joining."))

	def validate_duplicate(self):
		existing = frappe.db.get_value(
			"End of Service",
			{"employee": self.employee, "docstatus": 1, "name": ("!=", self.name)},
		)
		if existing:
			frappe.throw(
				_("A submitted End of Service {0} already exists for employee {1}.").format(
					frappe.bold(existing), frappe.bold(self.employee)
				)
			)

	def set_years_of_service(self):
		if self.date_of_joining and self.last_working_date:
			days = date_diff(self.last_working_date, self.date_of_joining) + 1
			self.years_of_service = flt(days / 365.0, 2)
		else:
			self.years_of_service = 0
