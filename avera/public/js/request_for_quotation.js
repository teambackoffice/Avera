frappe.ui.form.on("Request for Quotation", {
    refresh(frm) {
        if (frm.doc.docstatus !== 1) return;

        // Replace ERPNext's button so suppliers who already quoted on this RFQ are not offered
        setTimeout(() => {
            frm.remove_custom_button(__("Supplier Quotation"), __("Create"));
            frm.add_custom_button(
                __("Supplier Quotation"),
                () => make_supplier_quotation(frm),
                __("Create")
            );
        }, 0);
    },
});

function make_supplier_quotation(frm) {
    frappe
        .xcall("avera.api.supplier_quotation.get_suppliers_to_quote", { rfq: frm.doc.name })
        .then((suppliers) => {
            if (!suppliers.length) {
                frappe.msgprint(__("All suppliers on this Request for Quotation have already quoted."));
                return;
            }

            const dialog = new frappe.ui.Dialog({
                title: __("Create Supplier Quotation"),
                fields: [
                    {
                        fieldtype: "Link",
                        label: __("Supplier"),
                        fieldname: "supplier",
                        options: "Supplier",
                        reqd: 1,
                        get_query: () => ({
                            filters: [["Supplier", "name", "in", suppliers]],
                        }),
                    },
                ],
                primary_action_label: __("Create"),
                primary_action: (args) => {
                    if (!args) return;
                    dialog.hide();

                    return frappe.call({
                        type: "GET",
                        method: "erpnext.buying.doctype.request_for_quotation.request_for_quotation.make_supplier_quotation_from_rfq",
                        args: {
                            source_name: frm.doc.name,
                            for_supplier: args.supplier,
                        },
                        freeze: true,
                        callback: (r) => {
                            if (!r.exc) {
                                frappe.model.sync(r.message);
                                frappe.set_route("Form", r.message.doctype, r.message.name);
                            }
                        },
                    });
                },
            });
            dialog.show();
        });
}
