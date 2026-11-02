// The Customer Response (Customer Accepted / Rejected), else the custom Quotation Status (Submitted /
// Approved / Rejected), replaces ERPNext's status indicator; Ordered / Partially Ordered still show, as
// they come after the customer's approval. The approval workflow lets its submitted state use this
// indicator (avera.patches.quotation_indicator_shows_customer_response).
(() => {
	const settings = frappe.listview_settings["Quotation"] || {};
	const standard_indicator = settings.get_indicator;
	const colors = { Submitted: "blue", Approved: "green", Rejected: "red" };

	const response_colors = { Accepted: "green", Rejected: "red" };

	settings.add_fields = [...(settings.add_fields || []), "custom_quotation_status", "custom_customer_response"];
	settings.get_indicator = function (doc) {
		// the customer's answer to the sent Quotation comes first
		const response = doc.custom_customer_response;
		if (response && doc.docstatus === 1 && !["Ordered", "Partially Ordered", "Lost"].includes(doc.status)) {
			return [__("Customer {0}", [__(response)]), response_colors[response], `custom_customer_response,=,${response}`];
		}
		const status = doc.custom_quotation_status;
		if (status && !["Ordered", "Partially Ordered"].includes(doc.status)) {
			return [__(status), colors[status], `custom_quotation_status,=,${status}`];
		}
		return standard_indicator && standard_indicator(doc);
	};
	// Customer Response (Accepted / Rejected), set from the Actions menu of the list and report view
	const standard_onload = settings.onload;
	settings.onload = function (listview) {
		standard_onload && standard_onload(listview);
		["Accepted", "Rejected"].forEach((response) => {
			listview.page.add_actions_menu_item(__("Mark Customer {0}", [__(response)]), () =>
				set_customer_response(listview, response)
			);
		});
	};

	function set_customer_response(listview, response) {
		const names = listview.get_checked_items(true);
		if (!names.length) {
			frappe.msgprint(__("Please select at least one Quotation."));
			return;
		}
		const done = ({ updated, skipped }) => {
			if (updated.length) {
				frappe.show_alert({
					message: __("{0} Quotation(s) marked {1}", [updated.length, __(response)]),
					indicator: "green",
				});
			}
			if (skipped.length) {
				frappe.msgprint(__("Only submitted Quotations can be marked. Skipped: {0}", [skipped.join(", ")]));
			}
			listview.clear_checked_items();
			listview.refresh();
		};
		frappe.confirm(__("Mark Customer Response as {0} for {1} Quotation(s)?", [__(response), names.length]), () =>
			frappe.require("/assets/avera/js/quotation_response.js", () =>
				avera.quotation.set_customer_response(names, response, done)
			)
		);
	}

	frappe.listview_settings["Quotation"] = settings;
})();
