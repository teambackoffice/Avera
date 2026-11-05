frappe.ui.form.on("Issue", {
    setup(frm) {
        // the customer's submitted invoices that sold this product (avera.support.issue.set_invoice_warranty)
        frm.set_query("custom_invoice_id", () => ({
            query: "avera.support.issue.invoice_query",
            filters: {
                customer: frm.doc.customer,
                product_id: frm.doc.custom_product_id,
                product: frm.doc.custom_product,
            },
        }));
    },

    refresh(frm) {
        // parameters come from the Quality Check Template; only Passed and Remarks are filled in
        const grid = frm.fields_dict.custom_quality_checks && frm.fields_dict.custom_quality_checks.grid;
        if (grid) {
            grid.cannot_add_rows = true;
            grid.cannot_delete_rows = true;
        }

        // one Warranty Claim per Issue: its link is in the Warranty Claim field
        if (frm.is_new() || frm.doc.status === "Closed" || frm.doc.custom_warranty_claim) return;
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

    custom_invoice_id(frm) {
        if (!frm.doc.custom_invoice_id) return;
        frappe.db.get_value("Sales Invoice", frm.doc.custom_invoice_id, "customer").then(({ message }) => {
            if (message && message.customer !== frm.doc.customer) {
                frm.set_value("customer", message.customer);
            }
        });
    },

    custom_quality_check_template(frm) {
        frm.clear_table("custom_quality_checks");
        if (!frm.doc.custom_quality_check_template) {
            frm.refresh_field("custom_quality_checks");
            return;
        }
        frappe
            .xcall("avera.support.issue.get_quality_check_parameters", {
                template: frm.doc.custom_quality_check_template,
            })
            .then((rows) => {
                rows.forEach((row) => frm.add_child("custom_quality_checks", row));
                frm.refresh_field("custom_quality_checks");
            });
    },
});
