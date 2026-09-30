let purchase_order_listview;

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
    button: {
        show(doc) {
            return Boolean(doc._workflow_actions?.length);
        },
        get_label() {
            return __("Next Stage");
        },
        get_description() {
            return __("Move this Purchase Order to the next workflow stage");
        },
        action(doc) {
            const actions = doc._workflow_actions || [];
            if (actions.length === 1) {
                apply_purchase_order_workflow_action(purchase_order_listview, doc, actions[0].action);
                return;
            }
            if (actions.length > 1) {
                frappe.prompt(
                    {
                        fieldname: "action",
                        fieldtype: "Select",
                        label: __("Workflow Action"),
                        options: actions.map((item) => item.action),
                        reqd: 1,
                    },
                    (values) =>
                        apply_purchase_order_workflow_action(
                            purchase_order_listview,
                            doc,
                            values.action
                        ),
                    __("Next Stage"),
                    __("Apply")
                );
            }
        },
    },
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
        purchase_order_listview = listview;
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

        listview.columns = [supplier_name, id, date, outstanding_amount, status].filter(Boolean);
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

        frappe.call({
            method: "avera.api.is_privileged",
            callback(response) {
                if (!response.message) return;
                listview.page.add_action_item(__("Change Status"), () => {
                    const selected = listview.get_checked_items().filter((row) => row.docstatus === 1);
                    if (!selected.length) {
                        frappe.msgprint(__("Please select at least one submitted Purchase Order."));
                        return;
                    }

                    frappe.xcall("avera.api.get_status_tracking_options").then((options) => {
                        frappe.prompt(
                            {
                                fieldname: "status",
                                fieldtype: "Select",
                                label: __("Custom Status"),
                                options,
                                reqd: 1,
                            },
                            (values) => {
                                frappe.call({
                                    method: "avera.api.purchase_order.update_custom_status",
                                    args: {
                                        names: selected.map((row) => row.name),
                                        status: values.status,
                                    },
                                    callback(result) {
                                        if (result.message) listview.refresh();
                                    },
                                });
                            },
                            __("Change Status"),
                            __("Update")
                        );
                    });
                });
            },
        });
    },
    refresh(listview) {
        const names = listview.data.map((doc) => doc.name);
        if (!names.length) return;

        const request_id = (listview.workflow_actions_request_id || 0) + 1;
        listview.workflow_actions_request_id = request_id;
        frappe.call({
            method: "avera.api.purchase_order.get_purchase_order_workflow_actions",
            args: { names },
            callback(response) {
                if (listview.workflow_actions_request_id !== request_id || !response.message) return;
                listview.data.forEach((doc) => {
                    doc._workflow_actions = response.message[doc.name] || [];
                });
                listview.render_list();
            },
        });
    },
};

function apply_purchase_order_workflow_action(listview, row_doc, action) {
    frappe.call({
        method: "avera.api.purchase_order.next_stage",
        args: { name: row_doc.name, action },
        callback(response) {
            const result = response.message;
            if (!result) return;

            const index = listview.data.findIndex((doc) => doc.name === row_doc.name);
            if (index === -1) return;

            const updated_doc = Object.assign(listview.data[index], result.doc);
            updated_doc._workflow_actions = result.actions || [];

            const $checkbox = listview.$result
                .find(".list-row-checkbox")
                .filter((_, checkbox) => checkbox.dataset.name === row_doc.name);
            const was_checked = $checkbox.prop("checked");
            const $row = $checkbox.closest(".list-row-container");
            $row.replaceWith(listview.get_list_row_html(updated_doc));
            if (was_checked) {
                listview.$result
                    .find(".list-row-checkbox")
                    .filter((_, checkbox) => checkbox.dataset.name === row_doc.name)
                    .prop("checked", true);
            }
        },
    });
}
