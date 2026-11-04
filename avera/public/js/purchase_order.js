frappe.ui.form.on("Purchase Order", {
    refresh(frm) {
        const settings = frappe.boot.avera_settings || {};
        const fieldname = settings.status_tracking_field || "custom_po_status_tracking";
        frm.set_df_property(fieldname, "read_only", 1);
        frm.remove_custom_button(__("Change Status"), __("Actions"));
        setTimeout(() => {
            frm.remove_custom_button(__("Material Request"), __("Get Items From"));
            frm.remove_custom_button(__("Link to Material Request"), __("Tools"));
            add_supplier_quotation_button(frm);
        }, 0);

        if (!frm.doc.name || frm.is_new()) return;

        Promise.all([
            frappe.xcall("avera.api.is_privileged"),
            frappe.xcall("avera.api.get_purchase_order_access", { name: frm.doc.name }),
        ])
            .then(([privileged, access]) => {

                frm.set_df_property(
                    access.status_tracking_field,
                    "read_only",
                    access.enable_status_restrictions && !privileged ? 1 : 0
                );

                if (privileged && frm.doc.docstatus === 1) {
                    frm.add_custom_button(
                        __("Change Status"),
                        () => {
                            frappe.prompt(
                                {
                                    fieldname: "status",
                                    fieldtype: "Select",
                                    label: __("Custom Status"),
                                    options: frappe.get_meta("Purchase Order")
                                        .fields.find(
                                            (field) => field.fieldname === access.status_tracking_field
                                        )?.options,
                                    reqd: 1,
                                },
                                (values) => {
                                    frappe.call({
                                        method: "avera.api.purchase_order.update_custom_status",
                                        args: {
                                            names: [frm.doc.name],
                                            status: values.status,
                                        },
                                        callback(result) {
                                            if (result.message) frm.reload_doc();
                                        },
                                    });
                                },
                                __("Change Status"),
                                __("Update")
                            );
                        },
                        __("Actions")
                    );
                }

                if (!access.allow_create) {
                    setTimeout(() => {
                        remove_guarded_create_buttons(frm, access.guarded_doctypes);
                    }, 0);
                }
            })
            .catch(() => {
                setTimeout(() => {
                    remove_guarded_create_buttons(frm, [
                        "Purchase Receipt",
                        "Purchase Invoice",
                        "Payment Entry",
                        "Payment Request",
                    ]);
                }, 0);
            });
    },
});

function remove_guarded_create_buttons(frm, doctypes) {
    const button_labels = { "Payment Entry": "Payment" };
    doctypes.forEach((doctype) => {
        frm.remove_custom_button(__(button_labels[doctype] || doctype), __("Create"));
    });
}
// Same as ERPNext's "Get Items From > Supplier Quotation", but hides quotations already on a Purchase Order.
function add_supplier_quotation_button(frm) {
    if (frm.doc.docstatus !== 0) return;
    frm.remove_custom_button(__("Supplier Quotation"), __("Get Items From"));
    frm.add_custom_button(
        __("Supplier Quotation"),
        () => {
            if (!frm.doc.supplier) {
                frappe.msgprint({
                    title: __("Supplier Required"),
                    message: __("Please select a Supplier before fetching items from a Supplier Quotation."),
                    indicator: "orange",
                });
                return;
            }

            frappe
                .xcall("avera.api.supplier_quotation.get_ordered_supplier_quotations", {
                    exclude_purchase_order: frm.is_new() ? null : frm.doc.name,
                })
                .then((ordered) => {
                    const filters = {
                        docstatus: 1,
                        status: ["not in", ["Stopped", "Expired"]],
                    };
                    if (ordered.length) filters.name = ["not in", ordered];

                    erpnext.utils.map_current_doc({
                        method: "erpnext.buying.doctype.supplier_quotation.supplier_quotation.make_purchase_order",
                        source_doctype: "Supplier Quotation",
                        target: frm,
                        setters: {
                            supplier: frm.doc.supplier,
                            valid_till: undefined,
                        },
                        get_query_filters: filters,
                        allow_child_item_selection: true,
                        child_fieldname: "items",
                        child_columns: ["item_code", "item_name", "qty", "rate", "amount"],
                    });
                });
        },
        __("Get Items From")
    );
}
