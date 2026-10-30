"""Bulk Holiday List Assignment: one submitted assignment per active employee, e.g. for a new year's list."""

import json

import frappe
from frappe import _
from frappe.utils import formatdate, getdate

FILTER_FIELDS = ("company", "branch", "department", "designation", "employment_type")


def _parse(value):
	return json.loads(value) if isinstance(value, str) else (value or {})


def _get_employees(filters):
	conditions = {"status": "Active"}
	conditions.update({field: filters[field] for field in FILTER_FIELDS if filters.get(field)})
	return frappe.get_list(
		"Employee",
		filters=conditions,
		fields=["name", "employee_name", "company", "department", "designation"],
		order_by="name",
		limit_page_length=0,
	)


def _already_assigned(employees, from_date):
	# HRMS allows one submitted assignment per employee and start date
	if not employees:
		return set()
	return set(
		frappe.get_all(
			"Holiday List Assignment",
			filters={"applicable_for": "Employee", "assigned_to": ["in", employees], "from_date": from_date, "docstatus": 1},
			pluck="assigned_to",
		)
	)


@frappe.whitelist()
def get_employees(from_date, filters=None):
	"""Get Employees: active employees matching the filters, without an assignment from this date."""
	employees = _get_employees(_parse(filters))
	assigned = _already_assigned([e.name for e in employees], getdate(from_date))
	return {
		"employees": [
			{
				"employee": e.name,
				"employee_name": e.employee_name,
				"department": e.department,
				"designation": e.designation,
			}
			for e in employees
			if e.name not in assigned
		],
		"already_assigned": len(assigned),
		"assigned_lists": sorted(
			set(
				frappe.get_all(
					"Holiday List Assignment",
					filters={"assigned_to": ["in", list(assigned)], "from_date": getdate(from_date), "docstatus": 1},
					pluck="holiday_list",
				)
			)
		)
		if assigned
		else [],
	}


@frappe.whitelist()
def assign_holiday_list(holiday_list, from_date, employees):
	"""Create and submit a Holiday List Assignment for each of the given active employees."""
	frappe.has_permission("Holiday List Assignment", "submit", throw=True)
	if not frappe.db.exists("Holiday List", holiday_list):
		frappe.throw(_("Holiday List {0} does not exist").format(holiday_list))

	from_date = getdate(from_date)
	start, end = frappe.db.get_value("Holiday List", holiday_list, ["from_date", "to_date"])
	if not (getdate(start) <= from_date <= getdate(end)):
		frappe.throw(_("Assignment From Date must be within the Holiday List dates ({0} to {1})").format(
			formatdate(start), formatdate(end)
		))

	employees = _parse(employees)
	if not employees:
		frappe.throw(_("Click Get Employees first"))
	employees = frappe.get_list(
		"Employee",
		filters={"name": ["in", employees], "status": "Active"},
		fields=["name", "company"],
		order_by="name",
		limit_page_length=0,
	)
	assigned = _already_assigned([e.name for e in employees], from_date)

	created, failed = [], []
	for employee in employees:
		if employee.name in assigned:
			continue
		try:
			frappe.db.savepoint("holiday_list_assignment")
			frappe.get_doc(
				{
					"doctype": "Holiday List Assignment",
					"applicable_for": "Employee",
					"assigned_to": employee.name,
					"employee_company": employee.company,
					"holiday_list": holiday_list,
					"from_date": from_date,
				}
			).submit()
			created.append(employee.name)
		except Exception as e:
			# one employee's error must not stop the others
			frappe.db.rollback(save_point="holiday_list_assignment")
			failed.append({"employee": employee.name, "error": frappe.utils.strip_html(str(e))})
			frappe.clear_messages()

	return {"created": created, "skipped": len(assigned), "failed": failed}
