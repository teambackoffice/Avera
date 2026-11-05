const AVERA_SWC = "avera.avera.doctype.supplier_warranty_claim.supplier_warranty_claim";

frappe.ui.form.on("Supplier Warranty Claim", {
    setup(frm) {
        ["damaged_warehouse", "scrap_warehouse", "replacement_warehouse"].forEach((field) =>
            frm.set_query(field, () => ({ filters: { company: frm.doc.company, is_group: 0 } }))
        );
    },

    refresh(frm) {
        avera_swc_set_actions(frm);
        if (frm.doc.docstatus === 0 && !frm.is_new() && !frm.is_dirty()) {
            // Replace submits the claim; the plain Submit would skip the replacement step's checks in the UI
            setTimeout(() => !frm.is_dirty() && frm.page.clear_primary_action(), 0);
        }
    },

    supplier(frm) {
        frm.clear_table("items");
        frm.refresh_field("items");
        avera_swc_set_actions(frm);
    },

    onload(frm) {
        if (frm.is_new()) avera_swc_set_warehouses(frm);
    },

    company(frm) {
        frm.set_value({ damaged_warehouse: "", scrap_warehouse: "", replacement_warehouse: "" });
        frm.clear_table("items");
        frm.refresh_field("items");
        avera_swc_set_warehouses(frm);
    },
});

frappe.ui.form.on("Supplier Warranty Claim Item", {
    scrap(frm, cdt, cdn) {
        const row = locals[cdt][cdn];
        if (row.scrap_stock_entry && !row.scrap) {
            frappe.model.set_value(cdt, cdn, "scrap", 1);
            frappe.show_alert({ message: __("{0} is already moved to scrap.", [row.serial_no || row.item_code]), indicator: "orange" });
            return;
        }
        if (row.scrap && row.warranty_status === "Valid") {
            frappe.model.set_value(cdt, cdn, "scrap", 0);
            frappe.msgprint({
                title: __("Supplier Warranty Still Valid"),
                message: __("The supplier warranty of {0} is valid until {1}. Only items not under a valid supplier warranty can be moved to scrap; this one goes for replacement.", [
                    frappe.utils.escape_html(row.serial_no || row.item_code),
                    frappe.datetime.str_to_user(row.warranty_expiry_date),
                ]),
                indicator: "orange",
            });
            return;
        }
        avera_swc_set_actions(frm);
    },

    items_remove(frm) {
        avera_swc_set_actions(frm);
    },
});

function avera_swc_set_warehouses(frm) {
    if (!frm.doc.company || frm.doc.docstatus !== 0) return;
    frappe
        .call({ method: `${AVERA_SWC}.get_default_warehouses`, args: { company: frm.doc.company } })
        .then(({ message }) => {
            const values = {};
            Object.entries(message || {}).forEach(([field, value]) => {
                if (value && !frm.doc[field]) values[field] = value;
            });
            if (Object.keys(values).length) frm.set_value(values);
        });
}

function avera_swc_unit_key(row) {
    return row.serial_no || `${row.item_code}|${row.batch_no || ""}`;
}

function avera_swc_pending(frm) {
    return (frm.doc.items || []).filter((row) => row.row_status !== "Scrapped" && !row.scrap_stock_entry && row.row_status !== "Replaced");
}

function avera_swc_set_actions(frm) {
    frm.clear_custom_buttons();
    frm.dashboard.clear_headline();
    const doc = frm.doc;

    if (doc.docstatus === 0) {
        if (doc.supplier && doc.company) {
            frm.add_custom_button(__("Get Items from Damaged Warehouse"), () => avera_swc_get_items(frm));
        }

        const pending = avera_swc_pending(frm);
        const to_scrap = pending.filter((row) => row.scrap);
        if (to_scrap.length) {
            frm.add_custom_button(__("Move to Scrap"), () => avera_swc_move_to_scrap(frm, to_scrap))
                .removeClass("btn-default")
                .addClass("btn-danger");
        } else if (pending.length && !frm.is_new()) {
            frm.add_custom_button(__("Replace"), () => avera_swc_replace(frm)).addClass("btn-primary");
        }
        if (!(doc.items || []).length && doc.supplier) {
            frm.dashboard.set_headline_alert(__("Click Get Items from Damaged Warehouse."), "blue");
        }
    }

    if (doc.docstatus === 1 && doc.status === "In Progress") {
        frm.add_custom_button(__("Create Stock Entry"), () => avera_swc_create_stock_entry(frm)).addClass("btn-primary");
        frm.dashboard.set_headline_alert(
            __("Waiting for the replacement from the supplier. Click Create Stock Entry to receive it."),
            "blue"
        );
    }
}

function avera_swc_get_items(frm) {
    const run = () =>
        frappe
            .call({
                method: `${AVERA_SWC}.get_damaged_items`,
                args: {
                    supplier: frm.doc.supplier,
                    company: frm.doc.company,
                    damaged_warehouse: frm.doc.damaged_warehouse,
                    posting_date: frm.doc.posting_date,
                    claim: frm.is_new() ? null : frm.doc.name,
                },
                freeze: true,
            })
            .then(({ message: rows }) => {
                const scrapped = (frm.doc.items || []).filter((row) => row.scrap_stock_entry);
                const have = new Set(scrapped.map(avera_swc_unit_key));
                frm.clear_table("items");
                scrapped.forEach((row) => frm.add_child("items", row));
                (rows || [])
                    .filter((row) => !have.has(avera_swc_unit_key(row)))
                    .forEach((row) => frm.add_child("items", { ...row, scrap: 0, row_status: "Pending" }));
                frm.refresh_field("items");
                avera_swc_set_actions(frm);
                if (!(rows || []).length) {
                    frappe.msgprint(
                        __("No items to claim in {1} for Supplier {0}.", [
                            frm.doc.supplier,
                            frm.doc.damaged_warehouse || __("the Damaged Warehouse"),
                        ])
                    );
                }
            });

    if (avera_swc_pending(frm).length) {
        frappe.confirm(__("Reload the items from the Damaged Warehouse? Unsaved changes in the table are lost."), run);
    } else {
        run();
    }
}

function avera_swc_move_to_scrap(frm, rows) {
    const names = rows.map((row) => frappe.utils.escape_html(row.serial_no || row.item_code)).join(", ");
    frappe.confirm(
        __("Move {0} to {1}? A Stock Entry is created and submitted.", [names, frm.doc.scrap_warehouse || __("the Scrap Warehouse")]),
        () => {
            const go = () =>
                frappe
                    .call({ method: `${AVERA_SWC}.move_to_scrap`, args: { claim: frm.doc.name }, freeze: true })
                    .then(({ message }) => {
                        frappe.show_alert({ message: __("Moved to scrap by {0}", [message]), indicator: "green" });
                        frm.reload_doc();
                    });
            frm.is_dirty() || frm.is_new() ? frm.save().then(go) : go();
        }
    );
}

function avera_swc_replace(frm) {
    const pending = avera_swc_pending(frm);
    frappe.confirm(
        __("Claim the replacement of {0} item(s) from {1}? The claim is submitted and goes In Progress.", [
            pending.length,
            frappe.utils.escape_html(frm.doc.supplier_name || frm.doc.supplier),
        ]),
        () => {
            const go = () =>
                frappe
                    .call({ method: `${AVERA_SWC}.replace`, args: { claim: frm.doc.name }, freeze: true })
                    .then(() => frm.reload_doc());
            frm.is_dirty() ? frm.save().then(go) : go();
        }
    );
}

function avera_swc_create_stock_entry(frm) {
    frappe.call({ method: `${AVERA_SWC}.get_replacement_details`, args: { claim: frm.doc.name } }).then(({ message }) => {
        if (message.draft) {
            frappe.set_route("Form", "Stock Entry", message.draft);
            return;
        }
        if (!message.batch_items.length) {
            avera_swc_make_stock_entry(frm, {});
            return;
        }

        const dialog = new frappe.ui.Dialog({
            title: __("Batch for the Replacement Items"),
            fields: [
                {
                    fieldtype: "HTML",
                    options: `<p class="text-muted">${__(
                        "Select an existing batch of each item, or create a new one from the Batch field."
                    )}</p>`,
                },
                ...message.batch_items.map((item, idx) => ({
                    fieldname: `batch_${idx}`,
                    fieldtype: "Link",
                    options: "Batch",
                    label: __("Batch for {0}", [item]),
                    reqd: 1,
                    get_query: () => ({ filters: { item, disabled: 0 } }),
                })),
            ],
            primary_action_label: __("Create Stock Entry"),
            primary_action(values) {
                const batches = {};
                message.batch_items.forEach((item, idx) => (batches[item] = values[`batch_${idx}`]));
                dialog.hide();
                avera_swc_make_stock_entry(frm, batches);
            },
        });
        // "+ Create a new Batch" from a Batch field fills in the item
        message.batch_items.forEach((item, idx) => {
            const field = dialog.fields_dict[`batch_${idx}`];
            field.df.get_route_options_for_new_doc = () => ({ item });
        });
        dialog.show();
    });
}

function avera_swc_make_stock_entry(frm, batches) {
    frappe
        .call({
            method: `${AVERA_SWC}.make_replacement_stock_entry`,
            args: { claim: frm.doc.name, batches },
            freeze: true,
            freeze_message: __("Creating the replacement Stock Entry..."),
        })
        .then(({ message }) => message && frappe.set_route("Form", "Stock Entry", message));
}
