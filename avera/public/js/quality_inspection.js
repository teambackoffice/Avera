frappe.ui.form.on('Quality Inspection', {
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

// Main status is read-only and derived from the parameter (reading) statuses;
// it stays blank until every parameter has a status
function avera_set_qc_status_from_readings(frm) {
    const readings = frm.doc.readings || [];
    if (!readings.length) return;

    if (readings.some(row => !row.status)) {
        frm.set_value('status', '');
        return;
    }

    const all_accepted = readings.every(row => row.status === "Accepted");
    frm.set_value('status', all_accepted ? "Accepted" : "Rejected");
}
