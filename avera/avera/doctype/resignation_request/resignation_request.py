# Copyright (c) 2026, reshma and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.model.mapper import get_mapped_doc
from frappe.utils import getdate, today

from avera.payroll.employee_exit import SEPARATION_TYPE_FIELD

HR_ROLES = ("HR User", "HR Manager", "System Manager")

PENDING_MANAGER = "Pending Manager Review"
PENDING_HR = "Pending HR Review"
OPEN_STATUSES = (PENDING_MANAGER, PENDING_HR, "Accepted")


def is_hr_user() -> bool:
	return bool(set(HR_ROLES) & set(frappe.get_roles()))


class ResignationRequest(Document):
	"""Employee Exit, step 1: the employee raises it from ESS, the Reporting Manager reviews it,
	then HR accepts or rejects it. Each step emails the next reviewer (standard Notifications
	in avera/avera/notification, sent on the methods run by notify()).

	Accepting copies the dates and reason to the Employee's Exit tab; HR then creates the
	Employee Separation. Separate from End of Service, which is not part of this flow.
	"""

	def validate(self):
		self.validate_own_request()
		self.validate_dates()
		self.set_reporting_manager()
		self.validate_status_change()
		self.validate_duplicate()

	def after_insert(self):
		if self.status == PENDING_MANAGER:
			# the manager only has the Employee role, which reads its own requests
			frappe.share.add_docshare(
				self.doctype, self.name, self.reporting_manager_user, write=1, flags={"ignore_share_permission": True}
			)
			self.notify("notify_manager_review")
		else:
			self.notify("notify_hr_review")

	def validate_own_request(self):
		# reviewers (Reporting Manager, HR) save it later through the review buttons
		if not self.is_new() or is_hr_user():
			return
		if frappe.db.get_value("Employee", self.employee, "user_id") != frappe.session.user:
			frappe.throw(_("You can only raise a resignation request for yourself."), frappe.PermissionError)
		# only HR records a Termination or Deceased separation
		self.separation_type = "Resignation"

	def validate_dates(self):
		if getdate(self.requested_relieving_date) < getdate(self.resignation_letter_date):
			frappe.throw(_("Requested Last Working Date cannot be before the Resignation Letter Date."))

	def set_reporting_manager(self):
		if not self.is_new():
			return
		self.reporting_manager = frappe.db.get_value("Employee", self.employee, "reports_to")
		self.reporting_manager_user = self.reporting_manager and frappe.db.get_value(
			"Employee", self.reporting_manager, "user_id"
		)

	def validate_status_change(self):
		"""Status only moves through the review buttons, and a reviewed request is closed."""
		if self.is_new():
			# no Reporting Manager with a user to review it: straight to HR
			self.status = PENDING_MANAGER if self.reporting_manager_user else PENDING_HR
			return
		if self.get_db_value("status") not in (PENDING_MANAGER, PENDING_HR) and not self.flags.reviewing:
			frappe.throw(_("This resignation request is already {0}.").format(_(self.get_db_value("status"))))
		if self.has_value_changed("status") and not self.flags.reviewing:
			frappe.throw(_("Use the review buttons to change the status."))

	def validate_duplicate(self):
		existing = frappe.db.get_value(
			"Resignation Request",
			{"employee": self.employee, "status": ("in", OPEN_STATUSES), "name": ("!=", self.name)},
		)
		if existing and self.status != "Rejected":
			frappe.throw(
				_("Resignation request {0} is already open for employee {1}.").format(
					frappe.bold(existing), frappe.bold(self.employee)
				)
			)

	@frappe.whitelist()
	def manager_approve(self, manager_remarks: str | None = None):
		self.check_manager()
		self.update({"manager_remarks": manager_remarks, "manager_reviewed_by": frappe.session.user})
		self.set_status(PENDING_HR)
		self.notify("notify_hr_review")

	@frappe.whitelist()
	def manager_reject(self, manager_remarks: str | None = None):
		self.check_manager()
		self.update({"manager_remarks": manager_remarks, "manager_reviewed_by": frappe.session.user})
		self.set_status("Rejected")
		self.notify("notify_resignation_rejected")

	@frappe.whitelist()
	def accept(self, relieving_date: str, hr_remarks: str | None = None):
		self.check_hr()
		if getdate(relieving_date) < getdate(self.resignation_letter_date):
			frappe.throw(_("Relieving Date cannot be before the Resignation Letter Date."))

		self.update({"relieving_date": relieving_date, "hr_remarks": hr_remarks, "reviewed_by": frappe.session.user})
		self.set_status("Accepted")

		employee = frappe.get_doc("Employee", self.employee)
		employee.resignation_letter_date = self.resignation_letter_date
		employee.relieving_date = self.relieving_date
		employee.reason_for_leaving = self.reason_for_leaving
		employee.save()
		self.notify("notify_resignation_accepted")

	@frappe.whitelist()
	def reject(self, hr_remarks: str | None = None):
		self.check_hr()
		self.update({"hr_remarks": hr_remarks, "reviewed_by": frappe.session.user})
		self.set_status("Rejected")
		self.notify("notify_resignation_rejected")

	def check_manager(self):
		if self.status != PENDING_MANAGER:
			frappe.throw(_("This resignation request is {0}, not waiting for the Reporting Manager.").format(_(self.status)))
		if frappe.session.user != self.reporting_manager_user and not is_hr_user():
			frappe.throw(_("Only the Reporting Manager can review this resignation request."), frappe.PermissionError)

	def check_hr(self):
		frappe.only_for(HR_ROLES)
		if self.status != PENDING_HR:
			frappe.throw(_("This resignation request is {0}, not waiting for HR.").format(_(self.status)))

	def set_status(self, status):
		self.status = status
		self.flags.reviewing = True
		self.save(ignore_permissions=True)

	def notify(self, method):
		# runs the standard Notifications whose event is "Method" with this method name
		self.run_method(method)


@frappe.whitelist()
def make_employee_separation(source_name: str, target_doc=None):
	"""Accepted request -> Employee Separation (employee, company, department, designation, dates)."""

	def set_missing_values(source, target):
		target.boarding_begins_on = today()
		target.set(SEPARATION_TYPE_FIELD, source.separation_type or "Resignation")

	return get_mapped_doc(
		"Resignation Request",
		source_name,
		{"Resignation Request": {"doctype": "Employee Separation", "validation": {"status": ["=", "Accepted"]}}},
		target_doc,
		set_missing_values,
	)
