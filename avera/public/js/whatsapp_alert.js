// Desk-wide pop-up when a customer sends a WhatsApp message to one of the user's Leads
frappe.realtime.on("avera_whatsapp_alert", (data) => {
    // Chat already open for this Lead: the message shows up there
    const dialog = window.avera_whatsapp_dialog;
    if (dialog && dialog.display && dialog.lead === data.lead) return;

    frappe.show_alert(
        {
            message: __("WhatsApp: {0}", [frappe.utils.escape_html(data.sender)]),
            subtitle: `${frappe.utils.escape_html(data.preview || "")}
                <div><a data-action="open_lead">${__("Open Lead")}</a></div>`,
            indicator: "green",
        },
        15,
        { open_lead: () => frappe.set_route("Form", "Lead", data.lead) }
    );
    frappe.utils.play_sound("alert");
});
