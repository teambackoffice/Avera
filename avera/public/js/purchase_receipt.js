frappe.ui.form.on("Purchase Receipt", {
    refresh(frm) {
        if (frm.is_new()) {
            return;
        }

        frm.add_custom_button(
            __("Warranty"),
            function () {
                frappe.call({
                    method: "avera.api.warranty.make_warranty",
                    args: {
                        source_doctype: "Purchase Receipt",
                        source_name: frm.doc.name
                    },
                    freeze: true,
                    freeze_message: __("Creating Warranty..."),
                    callback: function (r) {
                        if (r.message) {
                            frappe.show_alert({
                                message: __("Warranty {0} created", [r.message]),
                                indicator: "green"
                            });

                            frappe.set_route(
                                "Form",
                                "Warranty",
                                r.message
                            );
                        }
                    }
                });
            },
            __("Create")
        );
    }
});
