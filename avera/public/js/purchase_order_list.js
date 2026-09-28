frappe.listview_settings["Purchase Order"] = {
    add_fields: [
        "base_grand_total",
        "company",
        "currency",
        "supplier",
        "supplier_name",
        "per_received",
        "per_billed",
        "status",
        "advance_payment_status",
        "custom_po_status_tracking",
    ],
    get_indicator(doc) {
        if (doc.status === "Closed") {
            return [__("Closed"), "green", "status,=,Closed"];
        } else if (doc.status === "On Hold") {
            return [__("On Hold"), "orange", "status,=,On Hold"];
        } else if (doc.status === "Delivered") {
            return [__("Delivered"), "green", "status,=,Closed"];
        } else if (doc.advance_payment_status === "Initiated") {
            return [__("To Pay"), "gray", "advance_payment_status,=,Initiated"];
        } else if (flt(doc.per_received) < 100 && doc.status !== "Closed") {
            if (flt(doc.per_billed) < 100) {
                return [
                    __("To Receive and Bill"),
                    "orange",
                    "per_received,<,100|per_billed,<,100|status,!=,Closed|docstatus,=,1",
                ];
            }
            return [
                __("To Receive"),
                "orange",
                "per_received,<,100|per_billed,=,100|status,!=,Closed|docstatus,=,1",
            ];
        } else if (flt(doc.per_received) >= 100 && flt(doc.per_billed) < 100 && doc.status !== "Closed") {
            return [
                __("To Bill"),
                "orange",
                "per_received,=,100|per_billed,<,100|status,!=,Closed|docstatus,=,1",
            ];
        } else if (flt(doc.per_received) >= 100 && flt(doc.per_billed) === 100 && doc.status !== "Closed") {
            return [
                __("Completed"),
                "green",
                "per_received,=,100|per_billed,=,100|status,!=,Closed|docstatus,=,1",
            ];
        }
    },
    onload(listview) {
        const get_field_column = (fieldname) =>
            listview.columns.find(
                (column) => column.type === "Field" && column.df.fieldname === fieldname
            );

        const supplier_name =
            listview.columns.find(
                (column) => column.type === "Subject" && column.df.fieldname === "supplier_name"
            ) || get_field_column("supplier_name");
        const outstanding_amount = get_field_column("grand_total");
        const status = listview.columns.find((column) => column.type === "Status");
        const id = get_field_column("name") || {
            type: "Field",
            df: {
                fieldname: "name",
                label: __("Order ID"),
            },
        };
        const date = get_field_column("transaction_date");

        listview.columns = [supplier_name, id, status, date, outstanding_amount].filter(Boolean);
        listview.render_header();

        const method = "erpnext.buying.doctype.purchase_order.purchase_order.close_or_unclose_purchase_orders";

        listview.page.add_action_item(__("Close"), () => {
            listview.call_for_selected_items(method, { status: "Closed" });
        });

        listview.page.add_action_item(__("Reopen"), () => {
            listview.call_for_selected_items(method, { status: "Submitted" });
        });

        if (frappe.model.can_create("Purchase Invoice")) {
            listview.page.add_action_item(__("Purchase Invoice"), () => {
                erpnext.bulk_transaction_processing.create(listview, "Purchase Order", "Purchase Invoice");
            });
        }

        if (frappe.model.can_create("Purchase Receipt")) {
            listview.page.add_action_item(__("Purchase Receipt"), () => {
                erpnext.bulk_transaction_processing.create(listview, "Purchase Order", "Purchase Receipt");
            });
        }

        if (frappe.model.can_create("Payment Entry")) {
            listview.page.add_action_item(__("Advance Payment"), () => {
                erpnext.bulk_transaction_processing.create(listview, "Purchase Order", "Payment Entry");
            });
        }

        listview.page.add_action_item(__("Change Status"), () => {
            const selected = listview.get_checked_items().filter((row) => row.docstatus === 1);
            if (!selected.length) {
                frappe.msgprint(__("Please select at least one submitted Purchase Order."));
                return;
            }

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
                            names: selected.map((row) => row.name),
                            status: values.status,
                        },
                        callback(response) {
                            if (response.message) {
                                listview.refresh();
                            }
                        },
                    });
                },
                __("Change Status"),
                __("Update")
            );
        });
    },
};
