import frappe

SALARY_PAYABLE = "Salary Payable"


def execute():
	"""Salary Payable is the default Payroll Payable Account: HRMS fills Salary Structure Assignment and
	Payroll Entry from the Company's Default Payroll Payable Account."""
	for company in frappe.get_all("Company", pluck="name"):
		account = set_company_default(company)
		if account:
			fill_blank_assignments(company, account)


def set_company_default(company):
	default = frappe.db.get_value("Company", company, "default_payroll_payable_account")
	if default:
		return default

	account = frappe.db.get_value(
		"Account", {"company": company, "account_name": SALARY_PAYABLE, "is_group": 0, "disabled": 0}, "name"
	)
	if account:
		frappe.db.set_value("Company", company, "default_payroll_payable_account", account)
	return account


def fill_blank_assignments(company, account):
	"""Payroll Entry only lists employees whose assignment has its payable account, so a blank one is left out."""
	frappe.db.set_value(
		"Salary Structure Assignment",
		{"company": company, "docstatus": ("<", 2), "payroll_payable_account": ("is", "not set")},
		"payroll_payable_account",
		account,
		update_modified=False,
	)
