import frappe
from frappe import _, bold
from frappe.utils import date_diff, flt, getdate

from avera.payroll.employee_exit import validate_settlement_component
from hrms.payroll.doctype.gratuity.gratuity import Gratuity as StandardGratuity
from hrms.payroll.doctype.gratuity.gratuity import get_last_salary_slip

MIN_SERVICE_YEARS = 1
DAYS_PER_YEAR = 365
DAYS_PER_MONTH = 30  # daily basic wage = monthly basic / 30

BASIC_COMPONENT = "Basic"
UNPAID_LEAVE_TYPES = {"Unpaid Leave"}  # in addition to Leave Types flagged is_lwp

FIRST_BAND_YEARS = 5
FIRST_BAND_DAYS = 21  # days of basic per year for years 1-5
LATER_BAND_DAYS = 30  # days of basic per year beyond 5 years
MAX_MONTHS_OF_BASIC = 24


class Gratuity(StandardGratuity):
	"""UAE end-of-service gratuity.

	Replaces the Gratuity Rule slab calculation, so resignation and termination
	use the same bands:
	- at least 1 year of continuous service (unpaid absences excluded)
	- 21 days of last drawn basic salary per year for years 1-5, 30 days beyond
	- capped at 24 months of basic salary
	"""

	def validate(self):
		self.validate_duplicate()
		self.set_final_payroll_date()
		super().validate()

	def validate_duplicate(self):
		"""Final settlement pays gratuity once per employee."""
		existing = frappe.db.get_value(
			"Gratuity", {"employee": self.employee, "docstatus": ("<", 2), "name": ("!=", self.name)}
		)
		if existing:
			frappe.throw(
				_("Gratuity {0} already exists for employee {1}.").format(bold(existing), bold(self.employee))
			)

	def set_final_payroll_date(self):
		"""Paid through the Salary Slip: default to the relieving date so it lands in the final payroll."""
		if not self.pay_via_salary_slip:
			return
		if not self.payroll_date:
			self.payroll_date = frappe.db.get_value("Employee", self.employee, "relieving_date")
		if self.salary_component:
			validate_settlement_component(self.salary_component)

	def on_cancel(self):
		"""HRMS always reverses GL entries, which a Gratuity paid through the Salary Slip never made, so
		its cancel fails; cancel its Additional Salary instead, so the amount leaves the final payroll."""
		if not self.pay_via_salary_slip:
			return super().on_cancel()

		self.ignore_linked_doctypes = ["GL Entry", "Payment Ledger Entry", "Advance Payment Ledger Entry"]
		for name in frappe.get_all(
			"Additional Salary", {"ref_doctype": self.doctype, "ref_docname": self.name, "docstatus": 1}, pluck="name"
		):
			# HR Manager cannot cancel Additional Salary; this one follows the Gratuity
			additional_salary = frappe.get_doc("Additional Salary", name)
			additional_salary.flags.ignore_permissions = True
			additional_salary.cancel()
		self.set_status(update=True)

	@frappe.whitelist()
	def calculate_work_experience_and_amount(self) -> dict:
		current_work_experience = self.get_work_experience()
		return {
			"current_work_experience": current_work_experience,
			"amount": self.get_gratuity_amount(current_work_experience),
		}

	def get_work_experience(self) -> float:
		return flt(self.get_total_working_days() / DAYS_PER_YEAR, self.precision("current_work_experience"))

	def get_total_working_days(self) -> float:
		joining_date, relieving_date = frappe.db.get_value(
			"Employee", self.employee, ["date_of_joining", "relieving_date"]
		)
		last_working_date = relieving_date or self.posting_date

		if not (joining_date and last_working_date):
			frappe.throw(_("Employee {0} needs a joining date and a relieving date.").format(self.employee))

		service_days = date_diff(getdate(last_working_date), getdate(joining_date)) + 1
		return service_days - self.get_unpaid_absence_days(last_working_date)

	def get_unpaid_absence_days(self, last_working_date) -> float:
		unpaid_leave_types = set(frappe.get_all("Leave Type", filters={"is_lwp": 1}, pluck="name"))
		unpaid_leave_types |= UNPAID_LEAVE_TYPES

		attendance = frappe.qb.DocType("Attendance")
		days = (
			frappe.qb.from_(attendance)
			.select(attendance.name)
			.where(
				(attendance.docstatus == 1)
				& (attendance.employee == self.employee)
				& (attendance.attendance_date <= getdate(last_working_date))
				& (
					(attendance.status == "Absent")
					| ((attendance.status == "On Leave") & attendance.leave_type.isin(list(unpaid_leave_types)))
				)
			)
		).run()
		return len(days)

	def get_gratuity_amount(self, experience: float) -> float:
		if experience < MIN_SERVICE_YEARS:
			frappe.msgprint(
				_("Not eligible: {0} has only {1} years of service (minimum is {2} year).").format(
					self.employee, experience, MIN_SERVICE_YEARS
				),
				indicator="orange",
			)
			return 0

		monthly_basic = self.get_total_component_amount()
		daily_basic = monthly_basic / DAYS_PER_MONTH

		first_band_years = min(experience, FIRST_BAND_YEARS)
		later_band_years = max(experience - FIRST_BAND_YEARS, 0)
		gratuity_days = first_band_years * FIRST_BAND_DAYS + later_band_years * LATER_BAND_DAYS

		amount = min(daily_basic * gratuity_days, monthly_basic * MAX_MONTHS_OF_BASIC)
		return flt(amount, self.precision("amount"))

	def get_total_component_amount(self) -> float:
		"""Last drawn monthly basic salary, excluding all allowances."""
		salary_slip = get_last_salary_slip(self.employee)
		if not salary_slip:
			frappe.throw(_("No Salary Slip found for Employee: {0}").format(bold(self.employee)))

		basic = sum(
			flt(row.default_amount) for row in salary_slip.earnings if row.salary_component == BASIC_COMPONENT
		)
		if not basic:
			frappe.throw(
				_("No {0} component found in the last Salary Slip {1}").format(
					bold(BASIC_COMPONENT), bold(salary_slip.name)
				)
			)
		return basic
