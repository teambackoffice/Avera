// Moving a Lead to status "Opportunity", or making a Quotation for it, goes through a Prospect: the
// Prospect form opens, and saving it creates the Opportunity for the Lead (avera.api.lead_opportunity),
// then opens the Quotation. The Lead's status is set then.
frappe.ui.form.on("Lead", {
    refresh(frm) {
        frm.avera_saved_status = frm.doc.status;

        setTimeout(() => {
            // Prospects are made through the steps above
            frm.remove_custom_button(__("Prospect"), __("Create"));
            frm.remove_custom_button(__("Add to Prospect"), __("Action"));

            if (frm.is_new() || !frm.custom_buttons[__("Quotation")]) return;
            frm.remove_custom_button(__("Quotation"), __("Create"));
            frm.add_custom_button(__("Quotation"), () => make_quotation(frm), __("Create"));
        }, 0);
    },

    status(frm) {
        if (frm.is_new() || frm.doc.status !== "Opportunity" || frm.avera_saved_status === "Opportunity") return;

        frm.doc.status = frm.avera_saved_status;
        frm.refresh_field("status");

        frappe
            .xcall("avera.api.lead_opportunity.get_lead_prospect", { lead: frm.doc.name })
            .then((prospect) => (prospect ? confirm_opportunity(frm, prospect) : open_prospect(frm)));
    },
});

function make_quotation(frm) {
    frappe.xcall("avera.api.lead_opportunity.get_lead_prospect", { lead: frm.doc.name }).then((prospect) => {
        if (!prospect) {
            open_prospect(frm, true);
            return;
        }
        frappe
            .xcall("avera.api.lead_opportunity.make_quotation_for_lead", { lead: frm.doc.name, prospect })
            .then((quotation) => {
                frappe.model.sync(quotation);
                frappe.set_route("Form", "Quotation", quotation.name);
            });
    });
}

function open_prospect(frm, open_quotation = false) {
    const lead = frm.doc;
    frappe.model.with_doctype("Prospect", () => {
        const prospect = frappe.model.get_new_doc("Prospect");
        Object.assign(prospect, {
            company_name: lead.company_name,
            no_of_employees: lead.no_of_employees,
            industry: lead.industry,
            market_segment: lead.market_segment,
            territory: lead.territory,
            fax: lead.fax,
            website: lead.website,
            prospect_owner: lead.lead_owner,
            custom_opportunity_for_lead: lead.name,
            custom_open_quotation: open_quotation ? 1 : 0,
        });
        frappe.model.add_child(prospect, "leads").lead = lead.name;

        frappe.show_alert({
            message: open_quotation
                ? __("Fill in the Prospect details and save to continue to the Quotation.")
                : __("Fill in the Prospect details and save to create the Opportunity."),
            indicator: "blue",
        });
        frappe.set_route("Form", "Prospect", prospect.name);
    });
}

function confirm_opportunity(frm, prospect) {
    frappe.confirm(
        __("Lead {0} is already part of Prospect {1}. Create the Opportunity now?", [frm.doc.name, prospect]),
        () =>
            frappe
                .xcall("avera.api.lead_opportunity.create_opportunity_for_lead", { lead: frm.doc.name })
                .then((opportunity) => frappe.set_route("Form", "Opportunity", opportunity))
    );
}
