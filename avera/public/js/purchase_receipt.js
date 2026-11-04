frappe.ui.form.on("Purchase Receipt", {
    refresh(frm) {
        setTimeout(() => {
            frm.remove_custom_button(__("Make Stock Entry"), __("Create"));
            frm.remove_custom_button(__("Purchase Invoice"), __("Get Items From"));
        }, 0);

        // Fallback: find any element whose exact text is "Quality Inspection(s)"
        // and hide its container. Works whether it's a custom button, a dashboard
        // indicator link, or a connections badge - since we don't rely on the
        // specific API that created it.
        setTimeout(() => {
            frm.page.wrapper
                .find("a, button, .indicator-pill, .btn")
                .filter(function () {
                    return $(this).text().trim() === "Quality Inspection(s)";
                })
                .each(function () {
                    $(this).closest("li, .btn-group, .indicator-pill, a, button").hide();
                });
        }, 500);

        avera_show_lcv_reminder(frm);
    },
});

function avera_get_lcv_status(frm) {
    if (frm.is_new() || frm.doc.docstatus === 2 || frm.doc.is_return) return Promise.resolve(null);
    return frappe
        .call({
            method: "avera.overrides.purchase_receipt.get_landed_cost_voucher_status",
            args: { purchase_receipt: frm.doc.name },
        })
        .then((r) => r.message);
}

function avera_show_lcv_reminder(frm) {
    avera_get_lcv_status(frm).then((status) => {
        if (!status || status.submitted) return;
        if (frm.doc.docstatus === 0) {
            // required before submit; it is submitted together with the receipt
            if (!status.draft) {
                frm.add_custom_button(__("Landed Cost Voucher"), () => frm.events.make_lcv(frm), __("Create"));
            }
            const draft_message = status.draft
                ? __("Landed Cost Voucher {0} will be submitted together with this Purchase Receipt.", [
                      `<a href="/app/landed-cost-voucher/${encodeURIComponent(status.draft)}">${status.draft}</a>`,
                  ])
                : __("Create a Landed Cost Voucher before submitting this Purchase Receipt.");
            frm.dashboard.clear_headline();
            frm.dashboard.set_headline_alert(draft_message, status.draft ? "blue" : "orange");
            return;
        }
        const message = status.draft
            ? __("Landed Cost Voucher {0} is not submitted yet.", [
                  `<a href="/app/landed-cost-voucher/${encodeURIComponent(status.draft)}">${status.draft}</a>`,
              ])
            : __("No Landed Cost Voucher has been created for this Purchase Receipt.");
        frm.dashboard.clear_headline();
        frm.dashboard.set_headline_alert(message, "orange");
    });
}
