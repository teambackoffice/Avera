frappe.ui.form.on("Issue", {
    refresh(frm) {
        if (frm.is_new() || frm.doc.status === "Closed") return;
        frm.add_custom_button(
            __("Warranty Claim"),
            () =>
                frappe.model.open_mapped_doc({
                    method: "avera.support.warranty_claim.make_warranty_claim",
                    frm: frm,
                }),
            __("Create")
        );
    },
});
