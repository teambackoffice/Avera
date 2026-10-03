frappe.ui.form.on("Purchase Receipt", {
    refresh(frm) {
        setTimeout(() => {
            frm.remove_custom_button(__("Make Stock Entry"), __("Create"));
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
    }
});