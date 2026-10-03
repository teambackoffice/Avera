import frappe
from erpnext.stock.doctype.quality_inspection.quality_inspection import (
    QualityInspection as ERPNextQualityInspection,
)


class QualityInspection(ERPNextQualityInspection):
    @frappe.whitelist()
    def get_item_specification_details(self):
        # Template parameters start without a status; the inspector sets each one
        super().get_item_specification_details()
        for row in self.readings:
            row.status = ""
