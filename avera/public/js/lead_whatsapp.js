// WhatsApp chat on the Lead: read incoming messages and reply from ERPNext
frappe.ui.form.on("Lead", {
    refresh(frm) {
        if (!frm.is_new()) avera_mark_whatsapp_alerts_read(frm.doc.name);
        if (frm.is_new() || !(frm.doc.whatsapp_no || frm.doc.mobile_no)) return;

        frm.add_custom_button(__("WhatsApp Chat"), () => avera_open_whatsapp_chat(frm));

        if (!window.avera_whatsapp_listener) {
            window.avera_whatsapp_listener = true;
            frappe.realtime.on("avera_whatsapp_message", (data) => {
                const dialog = window.avera_whatsapp_dialog;
                if (dialog && dialog.display && dialog.lead === data.lead) {
                    avera_load_whatsapp_messages(dialog);
                }
            });
        }
    },
});

// Clear this Lead's WhatsApp alerts from the bell once the user opens it
function avera_mark_whatsapp_alerts_read(lead) {
    frappe.xcall("avera.api.whatsapp_chat.mark_whatsapp_alerts_read", { lead }).then((names) => {
        if (!names || !names.length) return;
        names.forEach((name) =>
            $(`.notification-item[data-name="${name}"]`).removeClass("unread")
        );
        const bell = frappe.app?.sidebar?.notifications?.tabs?.notifications;
        bell && bell.update_count_badge(Math.max(bell.unread_count - names.length, 0));
    });
}

function avera_open_whatsapp_chat(frm) {
    const dialog = new frappe.ui.Dialog({
        title: __("WhatsApp: {0}", [frm.doc.lead_name]),
        size: "large",
        fields: [
            { fieldtype: "HTML", fieldname: "chat" },
            { fieldtype: "HTML", fieldname: "window_note" },
            { fieldtype: "Small Text", fieldname: "message", label: __("Reply") },
            {
                fieldtype: "Attach",
                fieldname: "attachment",
                label: __("Attachment"),
                description: __("Photo (JPG/PNG, max 5 MB), video (MP4, max 16 MB), audio or document (max 100 MB). The reply text is sent as its caption."),
            },
        ],
        primary_action_label: __("Send"),
        primary_action(values) {
            if (!(values.message || "").trim() && !values.attachment) return;
            dialog.get_primary_btn().prop("disabled", true);
            frappe.call({
                method: "avera.api.whatsapp_chat.send_whatsapp_message",
                args: { lead: frm.doc.name, message: values.message, file_url: values.attachment },
                freeze: !!values.attachment,
                freeze_message: __("Sending attachment..."),
                callback() {
                    dialog.set_value("message", "");
                    dialog.set_value("attachment", "");
                    avera_load_whatsapp_messages(dialog);
                },
                always() {
                    dialog.get_primary_btn().prop("disabled", false);
                },
            });
        },
    });

    dialog.lead = frm.doc.name;
    window.avera_whatsapp_dialog = dialog;
    dialog.show();
    avera_load_whatsapp_messages(dialog);
}

function avera_load_whatsapp_messages(dialog) {
    frappe.call({
        method: "avera.api.whatsapp_chat.get_whatsapp_messages",
        args: { lead: dialog.lead },
        callback(r) {
            const messages = r.message || [];
            const $chat = dialog.fields_dict.chat.$wrapper;

            const html = messages.length
                ? messages.map(avera_whatsapp_bubble).join("")
                : `<div class="text-muted text-center p-4">${__("No WhatsApp messages yet")}</div>`;

            $chat.html(`<div class="avera-wa-chat" style="max-height: 55vh; overflow-y: auto;
                padding: 12px; background: var(--subtle-fg); border-radius: 8px;">${html}</div>`);
            const $box = $chat.find(".avera-wa-chat");
            $box.scrollTop($box[0].scrollHeight);

            dialog.fields_dict.window_note.$wrapper.html(avera_whatsapp_window_note(messages));
        },
    });
}

function avera_whatsapp_bubble(m) {
    const sent = m.sent_or_received === "Sent";
    const ticks = !sent ? "" :
        m.delivery_status === "Read" ? " ✓✓" :
        m.delivery_status === "Error" ? " ⚠" : " ✓";
    const who = frappe.utils.escape_html(m.sender_full_name || "");
    return `<div style="display: flex; justify-content: ${sent ? "flex-end" : "flex-start"}; margin: 6px 0;">
        <div style="max-width: 75%; padding: 8px 12px; border-radius: 10px;
            background: ${sent ? "var(--green-highlight-color, #d9fdd3)" : "var(--card-bg)"};
            border: 1px solid var(--border-color);">
            <div>${m.content}</div>
            <div class="text-muted" style="font-size: 11px; text-align: right; margin-top: 4px;">
                ${who ? who + " · " : ""}${frappe.datetime.str_to_user(m.creation)}${ticks}
            </div>
        </div>
    </div>`;
}

// WhatsApp only allows free-text replies within 24 hours of the customer's last message
function avera_whatsapp_window_note(messages) {
    const last_received = [...messages].reverse().find((m) => m.sent_or_received === "Received");
    const hours = last_received
        ? moment().diff(moment(last_received.creation), "hours", true)
        : null;

    if (hours !== null && hours < 24) return "";

    return `<div class="alert alert-warning" style="margin: 8px 0;">
        ${__("The customer's last WhatsApp message was more than 24 hours ago (or there is none). WhatsApp will not deliver a free-text reply until the customer messages again. Please call the customer instead.")}
    </div>`;
}
