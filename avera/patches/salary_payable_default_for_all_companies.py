import frappe

from avera.payroll.payroll_payable import ensure_salary_payable_account


def execute():
	"""Salary Payable as the Default Payroll Payable Account of every company, replacing another default,
	and on the Salary Structure Assignments that have none."""
	for company in frappe.get_all("Company", pluck="name"):
		account = ensure_salary_payable_account(company)
		if not account:
			continue
		frappe.db.set_value("Company", company, "default_payroll_payable_account", account)
		frappe.db.set_value(
			"Salary Structure Assignment",
			{"company": company, "docstatus": ("<", 2), "payroll_payable_account": ("is", "not set")},
			"payroll_payable_account",
			account,
			update_modified=False,
		)
