frappe.ui.form.on("Leave Allocation", {
    refresh(frm) {
        // HRMS hides every Leave Without Pay type here; Unpaid Leave still
        // needs a 120-day allocation, so use a query that includes it.
        frm.set_query("leave_type", () => ({
            query: "avera.overrides.leave_allocation.leave_type_query",
        }));
    },
});
