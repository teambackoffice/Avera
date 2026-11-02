// Quotation progress in the CRM list (avera.api.crm_status): sent yellow, rejected red, accepted green
(() => {
	const settings = frappe.listview_settings["Opportunity"] || {};
	const standard_indicator = settings.get_indicator;
	const colors = { "Quotation Sent": "yellow", "Quotation Rejected": "red", "Quotation Accepted": "green" };

	settings.get_indicator = function (doc) {
		if (colors[doc.status]) {
			return [__(doc.status), colors[doc.status], "status,=," + doc.status];
		}
		return standard_indicator && standard_indicator(doc);
	};
	frappe.listview_settings["Opportunity"] = settings;
})();
