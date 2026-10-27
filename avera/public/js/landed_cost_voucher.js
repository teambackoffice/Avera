frappe.ui.form.on("Landed Cost Voucher", {
    setup(frm) {
        // a voucher is created before its Purchase Receipt is submitted, so draft receipts are allowed
        frm.set_query("receipt_document", "purchase_receipts", (doc, cdt, cdn) => {
            const d = locals[cdt][cdn];
            const filters = [
                [d.receipt_document_type, "docstatus", d.receipt_document_type === "Purchase Receipt" ? "<" : "=", d.receipt_document_type === "Purchase Receipt" ? 2 : 1],
                [d.receipt_document_type, "company", "=", frm.doc.company],
            ];
            if (d.receipt_document_type === "Purchase Invoice") {
                filters.push(["Purchase Invoice", "update_stock", "=", 1]);
            } else if (d.receipt_document_type === "Stock Entry") {
                filters.push(["Stock Entry", "purpose", "in", ["Manufacture", "Repack"]]);
            }
            return { filters };
        });
    },

    refresh(frm) {
        if (frm.is_new() || frm.doc.docstatus !== 0) return;
        const receipts = (frm.doc.purchase_receipts || [])
            .filter((d) => d.receipt_document_type === "Purchase Receipt" && d.receipt_document)
            .map((d) => d.receipt_document);
        if (!receipts.length) return;

        frappe.db
            .get_list("Purchase Receipt", { filters: { name: ["in", receipts], docstatus: 0 }, pluck: "name" })
            .then((drafts) => {
                if (!drafts.length) return;
                const links = drafts
                    .map((name) => `<a href="/app/purchase-receipt/${encodeURIComponent(name)}">${name}</a>`)
                    .join(", ");
                frm.dashboard.set_headline_alert(
                    __("This voucher is submitted automatically when Purchase Receipt {0} is submitted.", [links]),
                    "blue"
                );
                // submitting the voucher alone is not possible while its receipt is a draft
                if (!frm.is_dirty()) {
                    frm.page.set_primary_action(__("Open Purchase Receipt"), () =>
                        frappe.set_route("Form", "Purchase Receipt", drafts[0])
                    );
                }
            });
    },
});
