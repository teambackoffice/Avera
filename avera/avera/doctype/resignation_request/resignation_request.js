// Copyright (c) 2026, Avera and contributors
// For license information, please see license.txt

const HR_ROLES = ["HR User", "HR Manager", "System Manager"];

frappe.ui.form.on("Resignation Request", {
	onload(frm) {
		// ESS: default to the logged-in user's own Employee record
		if (frm.is_new() && !frm.doc.employee) {
			frappe.db.get_value("Employee", { user_id: frappe.session.user }, "name").then(({ message }) => {
				if (message && message.name) frm.set_value("employee", message.name);
			});
		}
	},

	refresh(frm) {
		const is_hr = HR_ROLES.some((role) => frappe.user.has_role(role));
		frm.toggle_enable("employee", is_hr);
		// reviewed requests are closed (set_read_only takes no argument, it always locks the form)
		if (frm.doc.status !== "Pending") frm.set_read_only();

		if (frm.is_new() || !is_hr) return;

		if (frm.doc.status === "Pending") {
			frm.add_custom_button(__("Accept"), () => review(frm, "accept"));
			frm.add_custom_button(__("Reject"), () => review(frm, "reject"));
		}

		if (frm.doc.status === "Accepted") {
			frappe.db
				.get_value("Employee Separation", { employee: frm.doc.employee, docstatus: ["<", 2] }, "name")
				.then(({ message }) => {
					if (message && message.name) {
						frm.add_custom_button(__("Employee Separation"), () =>
							frappe.set_route("Form", "Employee Separation", message.name)
						);
						return;
					}
					frm.add_custom_button(__("Create Employee Separation"), () =>
						frappe.model.open_mapped_doc({
							method: "avera.avera.doctype.resignation_request.resignation_request.make_employee_separation",
							frm,
						})
					).addClass("btn-primary");
				});
		}
	},
});

function review(frm, method) {
	const fields = [{ fieldname: "hr_remarks", fieldtype: "Small Text", label: __("HR Remarks") }];
	if (method === "accept") {
		fields.unshift({
			fieldname: "relieving_date",
			fieldtype: "Date",
			label: __("Relieving Date"),
			reqd: 1,
			default: frm.doc.requested_relieving_date,
		});
	}

	frappe.prompt(
		fields,
		(values) => frm.call(method, values).then(() => frm.reload_doc()),
		method === "accept" ? __("Accept Resignation") : __("Reject Resignation"),
		method === "accept" ? __("Accept") : __("Reject")
	);
}
