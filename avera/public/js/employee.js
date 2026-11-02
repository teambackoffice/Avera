frappe.ui.form.on("Employee", {
    setup(frm) {
        // only assignable, submitted ones (avera.api.employee_setup)
        frm.set_query("custom_salary_structure", () => ({
            filters: { docstatus: 1, is_active: "Yes", company: frm.doc.company },
        }));
    },

    refresh(frm) {
        if (!frm.is_new() && frm.doc.status === "Active") {
            frm.add_custom_button("Create Leave Policy Assignment", () => {
                frappe.db.get_value("Leave Period", { "is_active": 1 }, ["name", "from_date", "to_date"])
                    .then(r => {
                        if (!r.message || !r.message.name) {
                            frappe.msgprint("No active Leave Period found. Please create one under HR > Leave Period first.");
                            return;
                        }
                        const period = r.message;
                        frappe.new_doc("Leave Policy Assignment", {
                            employee: frm.doc.name,
                            employee_name: frm.doc.employee_name,
                            company: frm.doc.company,
                            leave_policy: "UAE Standard Leave Policy",
                            assignment_based_on: "Leave Period",
                            leave_period: period.name,
                            effective_from: period.from_date,
                            effective_to: period.to_date
                        });
                    });
            }, "Actions");
        }

        if (!frm.is_new()) {
            frm.add_custom_button("End of Service", () => {
                frappe.new_doc("End of Service", { employee: frm.doc.name });
            }, "Actions");
        }
    }
});
