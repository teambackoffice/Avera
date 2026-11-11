"""Employee Exit: settlement amounts that reach the final Salary Slip.

Leave Encashment and Gratuity both pay through an Additional Salary dated on or before the
relieving date, so the final payroll picks each one up exactly once.
"""

import frappe
from frappe import _
from frappe.desk.form.assign_to import add as assign_to
from frappe.utils import flt, get_link_to_form, getdate
from frappe.utils.user import get_users_with_role

from hrms.payroll.doctype.salary_structure_assignment.salary_structure_assignment import (
	get_employee_currency,
)

FINANCE_ROLE = "Accounts Manager"
FINAL_SLIP_FIELD = "custom_is_final_salary_slip"
SEPARATION_TYPE_FIELD = "custom_separation_type"
SEPARATION_TYPES = ("Resignation", "Termination", "Deceased")
# a day's salary for leave encashment is the monthly total salary over 30 days
DAYS_PER_MONTH = 30


def create_leave_encashments(doc, method=None):
	"""doc_events hook: Employee -> on_update

	When HR saves the Exit tab with Leave Encashed = "No" and a relieving date, create a draft
	Leave Encashment, dated on the relieving date, for each encashable leave balance and assign it
	to Finance. Submitting it adds the amount to the final payroll (standard Additional Salary).
	"""
	if doc.leave_encashed != "No" or not doc.relieving_date:
		return
	if not (doc.has_value_changed("leave_encashed") or doc.has_value_changed("relieving_date")):
		return

	created = []
	for allocation in get_encashable_allocations(doc.name, doc.relieving_date):
		if frappe.db.exists(
			"Leave Encashment",
			{"employee": doc.name, "leave_allocation": allocation.name, "docstatus": ("<", 2)},
		):
			continue

		if not allocation.earning_component:
			frappe.throw(
				_("Set the Earning Component on Leave Type {0} so its encashment can be paid through payroll.").format(
					get_link_to_form("Leave Type", allocation.leave_type)
				)
			)
		validate_settlement_component(allocation.earning_component)

		encashment = frappe.get_doc(
			{
				"doctype": "Leave Encashment",
				"employee": doc.name,
				"company": doc.company,
				"leave_type": allocation.leave_type,
				"leave_period": get_leave_period(doc.company, doc.relieving_date),
				"encashment_date": doc.relieving_date,
				"currency": get_employee_currency(doc.name),
			}
		)
		encashment.get_leave_details_for_encashment()
		set_encashment_amount_from_salary(encashment)
		if encashment.encashment_amount <= 0:
			continue

		encashment.insert(ignore_permissions=True)
		assign_to_finance(encashment)
		created.append(get_link_to_form("Leave Encashment", encashment.name))

	if created:
		frappe.msgprint(
			_("Leave Encashment {0} created and sent to Finance.").format(", ".join(created)),
			indicator="green",
			alert=True,
		)


def set_encashment_amount_from_salary(doc, method=None):
	"""doc_events hook: Leave Encashment -> validate

	Each encashed day is paid at a day's total salary: the base of the employee's Salary Structure
	Assignment on the encashment date over 30 days (instead of HRMS's fixed amount per day).
	"""
	base = frappe.db.get_value(
		"Salary Structure Assignment",
		{"employee": doc.employee, "docstatus": 1, "from_date": ("<=", doc.encashment_date or getdate())},
		"base",
		order_by="from_date desc",
	)
	if base:
		doc.encashment_amount = flt(
			flt(doc.encashment_days) * flt(base) / DAYS_PER_MONTH, doc.precision("encashment_amount")
		)


def link_additional_salary(doc, method=None):
	"""doc_events hook: Leave Encashment -> on_submit

	HRMS creates the Additional Salary without storing it on the encashment, so its on_cancel
	never cancels it; link it so a cancelled encashment also leaves the final payroll.
	"""
	if doc.pay_via_payment_entry or doc.additional_salary:
		return
	additional_salary = frappe.db.get_value(
		"Additional Salary", {"ref_doctype": doc.doctype, "ref_docname": doc.name, "docstatus": 1}
	)
	if additional_salary:
		doc.db_set("additional_salary", additional_salary)


def validate_settlement_component(salary_component):
	"""A settlement amount is already final; prorating it by payment days would underpay the last month."""
	if frappe.db.get_value("Salary Component", salary_component, "depends_on_payment_days"):
		frappe.throw(
			_("Untick Depends on Payment Days on Salary Component {0}: settlement amounts must be paid in full in the final payroll.").format(
				get_link_to_form("Salary Component", salary_component)
			)
		)


def get_encashable_allocations(employee, relieving_date):
	allocation = frappe.qb.DocType("Leave Allocation")
	leave_type = frappe.qb.DocType("Leave Type")
	return (
		frappe.qb.from_(allocation)
		.join(leave_type)
		.on(leave_type.name == allocation.leave_type)
		.select(allocation.name, allocation.leave_type, leave_type.earning_component)
		.where(
			(allocation.employee == employee)
			& (allocation.docstatus == 1)
			& (allocation.from_date <= relieving_date)
			& (allocation.to_date >= relieving_date)
			& (leave_type.allow_encashment == 1)
		)
	).run(as_dict=True)


def get_leave_period(company, date):
	leave_period = frappe.db.get_value(
		"Leave Period", {"company": company, "from_date": ("<=", date), "to_date": (">=", date)}
	)
	if not leave_period:
		frappe.throw(_("No Leave Period found for company {0} covering {1}.").format(company, date))
	return leave_period


def assign_to_finance(doc):
	users = [user for user in get_users_with_role(FINANCE_ROLE) if user not in ("Administrator", "Guest")]
	if not users:
		frappe.msgprint(_("No user has the {0} role to process {1}.").format(FINANCE_ROLE, doc.name), alert=True)
		return

	assign_to(
		{
			"doctype": doc.doctype,
			"name": doc.name,
			"assign_to": users,
			"description": _("Final settlement: review and submit the leave encashment for {0}.").format(
				doc.employee_name or doc.employee
			),
		}
	)


def set_final_salary_slip(doc, method=None):
	"""doc_events hook: Salary Slip -> validate

	The slip whose period holds the employee's relieving date is their final one; HR is emailed when it
	is submitted (Notification "Final Salary Slip Submitted").
	"""
	relieving_date = frappe.db.get_value("Employee", doc.employee, "relieving_date")
	doc.set(
		FINAL_SLIP_FIELD,
		int(bool(relieving_date) and getdate(doc.start_date) <= getdate(relieving_date) <= getdate(doc.end_date)),
	)


def validate_employee_separation_submitted(doc, method=None):
	"""doc_events hook: Salary Slip -> before_submit

	Final payroll comes after HR has completed the exit: the Employee Separation must be submitted first.
	"""
	if not doc.get(FINAL_SLIP_FIELD):
		return
	if not frappe.db.exists("Employee Separation", {"employee": doc.employee, "docstatus": 1}):
		frappe.throw(
			_("Submit the Employee Separation of {0} before submitting their final Salary Slip.").format(
				frappe.bold(doc.employee_name or doc.employee)
			),
			title=_("Employee Separation Pending"),
		)


def get_separation_type(employee):
	"""Separation Type of the employee's latest submitted Employee Separation."""
	separations = frappe.get_all(
		"Employee Separation",
		filters={"employee": employee, "docstatus": 1},
		fields=[SEPARATION_TYPE_FIELD],
		order_by="creation desc",
		limit=1,
	)
	return separations[0].get(SEPARATION_TYPE_FIELD) if separations else None


def validate_separation_for_gratuity(doc, method=None):
	"""doc_events hook: Gratuity -> before_submit

	Submitting the Gratuity closes the employee's exit, so the Employee Separation must be submitted
	with its Separation Type first.
	"""
	if not get_separation_type(doc.employee):
		frappe.throw(
			_("Submit the Employee Separation of {0}, with its Separation Type, before submitting the Gratuity.").format(
				frappe.bold(doc.employee_name or doc.employee)
			),
			title=_("Employee Separation Pending"),
		)


def set_employee_left(doc, method=None):
	"""doc_events hook: Gratuity -> on_submit

	The employee has left: Status "Left" (the status ERPNext and HRMS treat as exited) and the
	Separation Type (Resignation / Termination / Deceased) from the Employee Separation.
	"""
	employee = frappe.get_doc("Employee", doc.employee)
	employee.status = "Left"
	employee.set(SEPARATION_TYPE_FIELD, get_separation_type(doc.employee))
	employee.flags.ignore_permissions = True
	employee.save()


def reset_employee_left(doc, method=None):
	"""doc_events hook: Gratuity -> on_cancel: the exit is reopened."""
	if frappe.db.exists("Gratuity", {"employee": doc.employee, "docstatus": 1, "name": ("!=", doc.name)}):
		return
	employee = frappe.get_doc("Employee", doc.employee)
	if employee.status != "Left":
		return
	employee.status = "Active"
	employee.set(SEPARATION_TYPE_FIELD, None)
	employee.flags.ignore_permissions = True
	employee.save()
