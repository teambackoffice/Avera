// Copyright (c) 2026, Avera and contributors
// For license information, please see license.txt

const HR_ROLES = ["HR User", "HR Manager", "System Manager"];
const PENDING_STATUSES = ["Pending Manager Review", "Pending HR Review"];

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
		frm.toggle_enable(["employee", "separation_type"], is_hr);
		// reviewed requests are closed (set_read_only takes no argument, it always locks the form)
		if (!frm.is_new() && !PENDING_STATUSES.includes(frm.doc.status)) frm.set_read_only();

		if (frm.is_new()) return;

		// HR may also review on the Reporting Manager's behalf
		const is_manager = frappe.session.user === frm.doc.reporting_manager_user || is_hr;
		if (frm.doc.status === "Pending Manager Review" && is_manager) {
			frm.add_custom_button(__("Approve"), () => review(frm, "manager_approve"));
			frm.add_custom_button(__("Reject"), () => review(frm, "manager_reject"));
		}

		if (!is_hr) return;

		if (frm.doc.status === "Pending HR Review") {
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

const REVIEW_DIALOGS = {
	manager_approve: { title: __("Approve Resignation"), action: __("Approve"), remarks: "manager_remarks" },
	manager_reject: { title: __("Reject Resignation"), action: __("Reject"), remarks: "manager_remarks" },
	accept: { title: __("Accept Resignation"), action: __("Accept"), remarks: "hr_remarks" },
	reject: { title: __("Reject Resignation"), action: __("Reject"), remarks: "hr_remarks" },
};

function review(frm, method) {
	const dialog = REVIEW_DIALOGS[method];
	const fields = [{ fieldname: dialog.remarks, fieldtype: "Small Text", label: __("Remarks") }];
	if (method === "accept") {
		fields.unshift({
			fieldname: "relieving_date",
			fieldtype: "Date",
			label: __("Relieving Date"),
			reqd: 1,
			default: frm.doc.requested_relieving_date,
		});
	}

	frappe.prompt(fields, (values) => frm.call(method, values).then(() => frm.reload_doc()), dialog.title, dialog.action);
}
