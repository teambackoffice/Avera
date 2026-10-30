// Bulk Holiday List Assignment, like Payroll Entry: Get Employees, remove the ones not needed, Assign.
frappe.ui.form.on("Holiday List", {
	refresh(frm) {
		if (frm.is_new() || !frappe.model.can_submit("Holiday List Assignment")) return;
		frm.add_custom_button(__("Assign to Employees"), () => show_assign_dialog(frm));
	},
});

const HOLIDAY_LIST_METHOD = "avera.payroll.holiday_list";
const EMPLOYEE_FILTERS = ["company", "branch", "department", "designation", "employment_type"];

function show_assign_dialog(frm) {
	const dialog = new frappe.ui.Dialog({
		title: __("Assign {0} to Employees", [frm.doc.name]),
		size: "large",
		fields: [
			{
				fieldname: "from_date",
				fieldtype: "Date",
				label: __("Assignment From Date"),
				default: frm.doc.from_date,
				reqd: 1,
			},
			{ fieldname: "company", fieldtype: "Link", options: "Company", label: __("Company") },
			{ fieldtype: "Column Break" },
			{ fieldname: "branch", fieldtype: "Link", options: "Branch", label: __("Branch") },
			{ fieldname: "department", fieldtype: "Link", options: "Department", label: __("Department") },
			{ fieldtype: "Column Break" },
			{ fieldname: "designation", fieldtype: "Link", options: "Designation", label: __("Designation") },
			{
				fieldname: "employment_type",
				fieldtype: "Link",
				options: "Employment Type",
				label: __("Employment Type"),
			},
			{ fieldtype: "Section Break" },
			{
				fieldname: "get_employees",
				fieldtype: "Button",
				label: __("Get Employees"),
				click: () => get_employees(dialog),
			},
			{ fieldname: "summary", fieldtype: "HTML" },
			{
				fieldname: "employees",
				fieldtype: "Table",
				label: __("Employees"),
				cannot_add_rows: true,
				in_place_edit: false,
				data: [],
				fields: [
					{ fieldname: "employee", fieldtype: "Link", options: "Employee", label: __("Employee"), in_list_view: 1, read_only: 1 },
					{ fieldname: "employee_name", fieldtype: "Data", label: __("Employee Name"), in_list_view: 1, read_only: 1 },
					{ fieldname: "department", fieldtype: "Link", options: "Department", label: __("Department"), in_list_view: 1, read_only: 1 },
					{ fieldname: "designation", fieldtype: "Link", options: "Designation", label: __("Designation"), in_list_view: 1, read_only: 1 },
				],
			},
		],
		primary_action_label: __("Assign"),
		primary_action(values) {
			const employees = (values.employees || []).map((row) => row.employee).filter(Boolean);
			if (!employees.length) {
				frappe.msgprint(__("Click Get Employees first."));
				return;
			}
			frappe
				.xcall(
					`${HOLIDAY_LIST_METHOD}.assign_holiday_list`,
					{ holiday_list: frm.doc.name, from_date: values.from_date, employees },
					"POST",
					{ freeze: true, freeze_message: __("Creating Holiday List Assignments...") }
				)
				.then((r) => {
					dialog.hide();
					show_result(r);
				});
		},
	});

	// changing a filter or the date makes the fetched list stale
	["from_date", ...EMPLOYEE_FILTERS].forEach((fieldname) => {
		dialog.fields_dict[fieldname].df.onchange = () => set_employees(dialog, [], "");
	});
	dialog.show();
}

function get_employees(dialog) {
	const values = dialog.get_values(true);
	if (!values.from_date) {
		frappe.msgprint(__("Set the Assignment From Date first."));
		return;
	}
	frappe
		.xcall(`${HOLIDAY_LIST_METHOD}.get_employees`, {
			from_date: values.from_date,
			filters: Object.fromEntries(EMPLOYEE_FILTERS.map((f) => [f, values[f]])),
		})
		.then((r) => {
			let summary = __("{0} active employee(s). Select and delete the rows you do not want, then click Assign.", [
				r.employees.length,
			]);
			if (r.already_assigned) {
				summary +=
					"<br>" +
					__(
						"{0} employee(s) are not listed: they already have an assignment from this date ({1}). To change it, cancel those Holiday List Assignments first.",
						[r.already_assigned, r.assigned_lists.map((name) => frappe.utils.escape_html(name)).join(", ")]
					);
			}
			set_employees(dialog, r.employees, summary);
		});
}

function set_employees(dialog, employees, summary) {
	const field = dialog.fields_dict.employees;
	field.df.data = employees;
	field.grid.refresh();
	dialog.fields_dict.summary.$wrapper.html(summary ? `<p class="text-muted">${summary}</p>` : "");
}

function show_result(r) {
	let message = __("{0} Holiday List Assignment(s) created and submitted.", [r.created.length]);
	if (r.skipped) {
		message += "<br>" + __("{0} employee(s) skipped: already assigned from this date.", [r.skipped]);
	}
	if (r.failed.length) {
		message +=
			"<br><br>" +
			__("Not assigned:") +
			"<br>" +
			r.failed.map((f) => `${f.employee}: ${frappe.utils.escape_html(f.error)}`).join("<br>");
	}
	frappe.msgprint({ title: __("Holiday List Assignment"), message });
}
