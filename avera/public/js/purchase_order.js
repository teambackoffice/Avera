frappe.ui.form.on("Purchase Order", {
    refresh(frm) {
        if (frm.doc.docstatus !== 1) {
            return;
        }

        frm.add_custom_button(
            __("Change Status"),
            () => {
                frappe.prompt(
                    {
                        fieldname: "status",
                        fieldtype: "Select",
                        label: __("Custom Status"),
                        options: [
                            "In Production",
                            "Ready for Dispatch",
                            "Shipped",
                            "Under Customs",
                            "Delivered to Warehouse",
                        ],
                        reqd: 1,
                    },
                    (values) => {
                        frappe.call({
                            method: "avera.api.purchase_order.update_custom_status",
                            args: {
                                names: [frm.doc.name],
                                status: values.status,
                            },
                            callback(response) {
                                if (response.message) {
                                    frm.reload_doc();
                                }
                            },
                        });
                    },
                    __("Change Status"),
                    __("Update")
                );
            },
            __("Actions")
        );
    },
});