"""Salary Payable is the Payroll Payable Account of every Salary Structure Assignment by default."""

import frappe

SALARY_PAYABLE = "Salary Payable"


@frappe.whitelist()
def get_salary_payable_account(company: str) -> str | None:
	return frappe.db.get_value(
		"Account", {"company": company, "account_name": SALARY_PAYABLE, "is_group": 0, "disabled": 0}, "name"
	)


def set_payroll_payable_account(doc, method=None):
	"""doc_events hook: Salary Structure Assignment -> before_validate

	Runs before HRMS's own default (the Company's Default Payroll Payable Account, else "Payroll Payable").
	"""
	if not doc.payroll_payable_account and doc.company:
		doc.payroll_payable_account = get_salary_payable_account(doc.company)


def ensure_salary_payable_account(company):
	"""The company's Salary Payable account, created next to its Default Payable Account when missing."""
	if account := get_salary_payable_account(company):
		return account

	payable = frappe.get_cached_value("Company", company, "default_payable_account")
	parent = payable and frappe.db.get_value("Account", payable, "parent_account")
	parent = parent or frappe.db.get_value(
		"Account", {"company": company, "root_type": "Liability", "is_group": 1, "parent_account": ("is", "set")}, "name"
	)
	if not parent:
		return None

	return (
		frappe.get_doc(
			{
				"doctype": "Account",
				"account_name": SALARY_PAYABLE,
				"company": company,
				"parent_account": parent,
				"is_group": 0,
				"account_currency": frappe.get_cached_value("Company", company, "default_currency"),
			}
		)
		.insert(ignore_permissions=True)
		.name
	)
