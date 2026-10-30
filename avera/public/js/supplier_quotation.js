frappe.ui.form.on("Supplier Quotation", {
    refresh(frm) {
        if (frm.doc.docstatus !== 0) return;

        // Replace ERPNext's button so RFQs already quoted by this supplier are hidden
        setTimeout(() => {
            frm.remove_custom_button(__("Request for Quotation"), __("Get Items From"));
            frm.add_custom_button(
                __("Request for Quotation"),
                () => {
                    if (!frm.doc.supplier) {
                        frappe.throw({ message: __("Please select a Supplier"), title: __("Mandatory") });
                    }
                    // RFQs already pulled into this (possibly unsaved) form
                    const rfqs_in_form = [
                        ...new Set((frm.doc.items || []).map((d) => d.request_for_quotation).filter(Boolean)),
                    ];
                    const query_filters = {
                        supplier: frm.doc.supplier,
                        company: frm.doc.company,
                    };
                    if (rfqs_in_form.length) {
                        query_filters.name = ["not in", rfqs_in_form];
                    }

                    erpnext.utils.map_current_doc({
                        method: "erpnext.buying.doctype.request_for_quotation.request_for_quotation.make_supplier_quotation_from_rfq",
                        source_doctype: "Request for Quotation",
                        target: frm,
                        setters: {
                            transaction_date: null,
                        },
                        get_query_filters: query_filters,
                        get_query_method: "avera.api.supplier_quotation.get_rfq_containing_supplier",
                    });
                },
                __("Get Items From")
            );
        }, 0);
    },
});
