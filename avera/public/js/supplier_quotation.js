frappe.ui.form.on("Supplier Quotation", {
    refresh(frm) {
        if (frm.doc.docstatus !== 0) return;

        // Replace ERPNext's button so RFQs this supplier already quoted on are hidden
        setTimeout(() => {
            frm.remove_custom_button(__("Request for Quotation"), __("Get Items From"));
            frm.add_custom_button(
                __("Request for Quotation"),
                () => {
                    if (!frm.doc.supplier) {
                        frappe.throw({ message: __("Please select a Supplier"), title: __("Mandatory") });
                    }
                    erpnext.utils.map_current_doc({
                        method: "erpnext.buying.doctype.request_for_quotation.request_for_quotation.make_supplier_quotation_from_rfq",
                        source_doctype: "Request for Quotation",
                        target: frm,
                        setters: {
                            transaction_date: null,
                        },
                        get_query_filters: {
                            supplier: frm.doc.supplier,
                            company: frm.doc.company,
                        },
                        get_query_method: "avera.api.supplier_quotation.get_rfq_containing_supplier",
                    });
                },
                __("Get Items From")
            );
        }, 0);
    },
});
