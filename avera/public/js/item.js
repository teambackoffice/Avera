frappe.ui.form.on("Item", {
    custom_margin_percentage(frm) {
        if (!flt(frm.doc.custom_margin_percentage)) return;
        if (frm.is_new()) {
            // the buying Item Price links to the Item, so it can only be created once the Item exists
            frappe.msgprint(__("Save the Item first, then set the Margin Percentage."));
            frm.set_value("custom_margin_percentage", 0);
            return;
        }

        frappe
            .xcall("avera.api.margin.get_margin_price_details", { item_code: frm.doc.name })
            .then(({ price_list, item_price }) => {
                if (!flt(item_price)) {
                    ask_for_item_price(frm, price_list);
                }
            });
    },
});

// Margin Percentage needs an Item Price in the default buying price list: offer to create it here
function ask_for_item_price(frm, price_list) {
    const dialog = new frappe.ui.Dialog({
        title: __("Create Item Price"),
        fields: [
            {
                fieldtype: "HTML",
                options: `<p class="text-muted">${__(
                    "The margin is calculated on the Item Price in {0}. Enter the buying rate to create it.",
                    [frappe.utils.escape_html(price_list || "")]
                )}</p>`,
            },
            {
                fieldtype: "Currency",
                fieldname: "rate",
                label: __("Buying Rate"),
                reqd: 1,
            },
        ],
        primary_action_label: __("Create"),
        primary_action({ rate }) {
            if (flt(rate) <= 0) {
                frappe.msgprint(__("Buying Rate must be greater than zero."));
                return;
            }
            dialog.hide();
            frappe
                .xcall("avera.api.margin.create_margin_item_price", { item_code: frm.doc.name, rate })
                .then((name) => {
                    frappe.show_alert({
                        message: __("Item Price {0} created", [name]),
                        indicator: "green",
                    });
                });
        },
        secondary_action_label: __("Cancel"),
        secondary_action() {
            dialog.hide();
            frm.set_value("custom_margin_percentage", 0);
        },
    });
    dialog.show();
}
