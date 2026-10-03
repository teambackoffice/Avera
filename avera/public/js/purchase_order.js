frappe.ui.form.on("Purchase Order", {
    refresh(frm) {
        const settings = frappe.boot.avera_settings || {};
        const fieldname = settings.status_tracking_field || "custom_po_status_tracking";
        frm.set_df_property(fieldname, "read_only", 1);
        frm.remove_custom_button(__("Change Status"), __("Actions"));
        setTimeout(() => {
            frm.remove_custom_button(__("Material Request"), __("Get Items From"));
            frm.remove_custom_button(__("Link to Material Request"), __("Tools"));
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