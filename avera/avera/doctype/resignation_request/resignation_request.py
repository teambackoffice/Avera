# Copyright (c) 2026, reshma and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.model.mapper import get_mapped_doc
from frappe.utils import getdate, today

HR_ROLES = ("HR User", "HR Manager", "System Manager")


def is_hr_user() -> bool:
	return bool(set(HR_ROLES) & set(frappe.get_roles()))


class ResignationRequest(Document):
	"""Employee Exit, step 1: the employee raises it from ESS, HR accepts or rejects it.

	Accepting copies the dates and reason to the Employee's Exit tab; HR then creates the
	Employee Separation. Separate from End of Service, which is not part of this flow.
	"""

	def validate(self):
		self.validate_own_request()
		self.validate_dates()
		self.validate_status_change()
		self.validate_duplicate()

	def validate_own_request(self):
		if is_hr_user():
			return
		if frappe.db.get_value("Employee", self.employee, "user_id") != frappe.session.user:
			frappe.throw(_("You can only raise a resignation request for yourself."), frappe.PermissionError)

	def validate_dates(self):
		if getdate(self.requested_relieving_date) < getdate(self.resignation_letter_date):
			frappe.throw(_("Requested Last Working Date cannot be before the Resignation Letter Date."))

	def validate_status_change(self):
		"""Status only moves through accept / reject, and a reviewed request is closed."""
		if self.is_new():
			self.status = "Pending"
			return
		if self.get_db_value("status") != "Pending" and not self.flags.reviewing:
			frappe.throw(_("This resignation request is already {0}.").format(_(self.get_db_value("status"))))
		if self.has_value_changed("status") and not self.flags.reviewing:
			frappe.throw(_("Use Accept or Reject to change the status."))

	def validate_duplicate(self):
		existing = frappe.db.get_value(
			"Resignation Request",
			{"employee": self.employee, "status": ("in", ("Pending", "Accepted")), "name": ("!=", self.name)},
		)
		if existing and self.status != "Rejected":
			frappe.throw(
				_("Resignation request {0} is already open for employee {1}.").format(
					frappe.bold(existing), frappe.bold(self.employee)
				)
			)

	@frappe.whitelist()
	def accept(self, relieving_date: str, hr_remarks: str | None = None):
		frappe.only_for(HR_ROLES)
		self.check_pending()
		if getdate(relieving_date) < getdate(self.resignation_letter_date):
			frappe.throw(_("Relieving Date cannot be before the Resignation Letter Date."))

		self.review("Accepted", hr_remarks, relieving_date=relieving_date)

		employee = frappe.get_doc("Employee", self.employee)
		employee.resignation_letter_date = self.resignation_letter_date
		employee.relieving_date = self.relieving_date
		employee.reason_for_leaving = self.reason_for_leaving
		employee.save()

	@frappe.whitelist()
	def reject(self, hr_remarks: str | None = None):
		frappe.only_for(HR_ROLES)
		self.check_pending()
		self.review("Rejected", hr_remarks)

	def check_pending(self):
		if self.status != "Pending":
			frappe.throw(_("This resignation request is already {0}.").format(_(self.status)))

	def review(self, status, hr_remarks, **values):
		self.update({"status": status, "hr_remarks": hr_remarks, "reviewed_by": frappe.session.user, **values})
		self.flags.reviewing = True
		self.save()


@frappe.whitelist()
def make_employee_separation(source_name: str, target_doc=None):
	"""Accepted request -> Employee Separation (employee, company, department, designation, dates)."""

	def set_missing_values(source, target):
		target.boarding_begins_on = today()

	return get_mapped_doc(
		"Resignation Request",
		source_name,
		{"Resignation Request": {"doctype": "Employee Separation", "validation": {"status": ["=", "Accepted"]}}},
		target_doc,
		set_missing_values,
	)
