frappe.ui.form.on("Salary Structure Assignment", {
    onload(frm) {
        if (frm.is_new()) avera_set_salary_payable(frm);
    },

    company(frm) {
        // after HRMS's own company handler, which sets the Company's default
        if (frm.is_new()) avera_set_salary_payable(frm);
    },
});

function avera_set_salary_payable(frm) {
    if (!frm.doc.company) return;
    frappe
        .xcall("avera.payroll.payroll_payable.get_salary_payable_account", { company: frm.doc.company })
        .then((account) => account && frm.set_value("payroll_payable_account", account));
}
