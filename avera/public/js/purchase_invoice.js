frappe.ui.form.on("Purchase Invoice", {
    refresh(frm) {
        frm.set_df_property("status", "hidden", 0);

        const item_grid = frm.fields_dict.items?.grid;
        if (!item_grid) {
            return;
        }

        item_grid.update_docfield_property("item_name", "in_list_view", 1);
        item_grid.update_docfield_property("purchase_order", "in_list_view", 1);
    },
});