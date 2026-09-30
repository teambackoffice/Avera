frappe.ui.form.on('Quality Inspection', {
    refresh: function(frm) {
        // Main status is derived from the parameter (reading) statuses
        frm.set_df_property('status', 'read_only', (frm.doc.readings || []).length ? 1 : 0);
    },
    readings_remove: function(frm) {
        avera_set_qc_status_from_readings(frm);
    }
});

frappe.ui.form.on('Quality Inspection Reading', {
    status: function(frm, cdt, cdn) {
        // Keep the user's choice; don't let ERPNext re-evaluate this row on save
        frappe.model.set_value(cdt, cdn, 'manual_inspection', 1);
        avera_set_qc_status_from_readings(frm);
    }
});

function avera_set_qc_status_from_readings(frm) {
    const readings = frm.doc.readings || [];
    frm.set_df_property('status', 'read_only', readings.length ? 1 : 0);
    if (!readings.length) return;

    const all_accepted = readings.every(row => row.status === "Accepted");
    frm.set_value('status', all_accepted ? "Accepted" : "Rejected");
}
