// Desk-wide alert when a customer sends a WhatsApp message to one of the user's Leads:
// on-screen pop-up, a sound, and a browser notification when the tab is in the background.
const AVERA_WA_SOUND = "/assets/frappe/sounds/chime.mp3";

frappe.realtime.on("avera_whatsapp_alert", (data) => {
    avera_whatsapp_play_sound();

    // Chat already open for this Lead: the message shows up there
    const dialog = window.avera_whatsapp_dialog;
    const chat_open = dialog && dialog.display && dialog.lead === data.lead;

    if (!chat_open) {
        frappe.show_alert(
            {
                message: __("WhatsApp: {0}", [frappe.utils.escape_html(data.sender)]),
                subtitle: `${frappe.utils.escape_html(data.preview || "")}
                    <div><a data-action="open_lead">${__("Open Lead")}</a></div>`,
                indicator: "green",
            },
            20,
            { open_lead: () => frappe.set_route("Form", "Lead", data.lead) }
        );
    }

    if (document.hidden) avera_whatsapp_browser_notification(data);
});

function avera_whatsapp_play_sound() {
    if (frappe.boot.user.mute_sounds) return;
    try {
        const audio = new Audio(AVERA_WA_SOUND);
        audio.volume = 1;
        audio.play().catch(() => {});
    } catch (e) {
        // Browser blocked audio; the pop-up still shows
    }
}

function avera_whatsapp_browser_notification(data) {
    if (!("Notification" in window) || Notification.permission !== "granted") return;
    const n = new Notification(__("WhatsApp: {0}", [data.sender]), {
        body: data.preview || "",
        tag: `avera-wa-${data.lead}`,
    });
    n.onclick = () => {
        window.focus();
        frappe.set_route("Form", "Lead", data.lead);
        n.close();
    };
}

// Ask once for permission to show browser notifications (needs a user click in most browsers)
$(document).one("click", () => {
    if ("Notification" in window && Notification.permission === "default") {
        Notification.requestPermission();
    }
});
