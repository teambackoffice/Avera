frappe.ui.form.on('Quality Inspection', {
    status: function(frm) {
        if (frm.doc.status === "Accepted" || frm.doc.status === "Rejected") {
            (frm.doc.readings || []).forEach(function(row) {
                row.status = frm.doc.status;
                row.numeric = frm.doc.status === "Rejected" ? 1 : 0;
            });
            frm.refresh_field('readings');
        }
    }
});