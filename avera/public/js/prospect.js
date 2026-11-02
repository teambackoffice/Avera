// A Prospect opened from a Lead's Create -> Quotation continues to the Quotation once it is first saved
frappe.ui.form.on("Prospect", {
    before_save(frm) {
        frm.avera_was_new = frm.is_new();
    },

    after_save(frm) {
        if (!frm.avera_was_new || !frm.doc.custom_open_quotation || !frm.doc.custom_opportunity_for_lead) return;
        frm.avera_was_new = false;

        frappe
            .xcall("avera.api.lead_opportunity.make_quotation_for_lead", {
                lead: frm.doc.custom_opportunity_for_lead,
                prospect: frm.doc.name,
            })
            .then((quotation) => {
                frappe.model.sync(quotation);
                frappe.set_route("Form", "Quotation", quotation.name);
            });
    },
});
