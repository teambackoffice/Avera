// The custom Quotation Status (Submitted / Approved / Rejected) replaces ERPNext's status indicator;
// Ordered / Partially Ordered still show, as they come after the customer's approval.
(() => {
	const settings = frappe.listview_settings["Quotation"] || {};
	const standard_indicator = settings.get_indicator;
	const colors = { Submitted: "blue", Approved: "green", Rejected: "red" };

	settings.add_fields = [...(settings.add_fields || []), "custom_quotation_status"];
	settings.get_indicator = function (doc) {
		const status = doc.custom_quotation_status;
		if (status && !["Ordered", "Partially Ordered"].includes(doc.status)) {
			return [__(status), colors[status], `custom_quotation_status,=,${status}`];
		}
		return standard_indicator && standard_indicator(doc);
	};
	frappe.listview_settings["Quotation"] = settings;
})();
