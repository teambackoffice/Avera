// Shipment, Installation Note, Delivery Trip and Quality Inspection are not used
const AVERA_HIDDEN_DN_CREATE_BUTTONS = ["Shipment", "Installation Note", "Delivery Trip", "Quality Inspection(s)"];

frappe.ui.form.on("Delivery Note", {
    setup(frm) {
        // skip the buttons when ERPNext adds them, so removal does not depend on refresh timing
        const add_custom_button = frm.add_custom_button.bind(frm);
        frm.add_custom_button = (label, click, group) => {
            if (
                group === __("Create") &&
                AVERA_HIDDEN_DN_CREATE_BUTTONS.some((hidden) => __(hidden) === label)
            ) {
                return $();
            }
            return add_custom_button(label, click, group);
        };
    },
});
