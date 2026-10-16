// Copyright (c) 2026, Avera and contributors
// For license information, please see license.txt

frappe.ui.form.on("End of Service", {
	employee(frm) {
		if (!frm.doc.employee) return;
		// Re-pull the "fetch if empty" separation fields when the employee changes.
		frappe.db
			.get_value("Employee", frm.doc.employee, [
				"relieving_date",
				"resignation_letter_date",
				"notice_number_of_days",
				"reason_for_leaving",
			])
			.then(({ message: emp }) => {
				if (!emp) return;
				frm.set_value("last_working_date", emp.relieving_date || frm.doc.last_working_date);
				frm.set_value("resignation_letter_date", emp.resignation_letter_date);
				frm.set_value("notice_number_of_days", emp.notice_number_of_days);
				frm.set_value("reason_for_leaving", emp.reason_for_leaving);
			});
	},
});
