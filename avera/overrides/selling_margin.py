from erpnext.accounts.doctype.sales_invoice.sales_invoice import SalesInvoice as ERPNextSalesInvoice
from erpnext.selling.doctype.quotation.quotation import Quotation as ERPNextQuotation
from erpnext.selling.doctype.sales_order.sales_order import SalesOrder as ERPNextSalesOrder
from erpnext.stock.doctype.delivery_note.delivery_note import DeliveryNote as ERPNextDeliveryNote

from avera.api.margin import keep_manual_rate_above_margin


class KeepManualRateMixin:
	def set_missing_item_details(self, for_validate=False):
		# ERPNext re-applies the pricing rules here on save and resets each row's rate from them, so the
		# Item's margin rule would turn a higher typed rate back into the margin price
		typed_rates = {id(row): row.rate for row in self.get("items")}
		super().set_missing_item_details(for_validate=for_validate)
		keep_manual_rate_above_margin(self, typed_rates)


class Quotation(KeepManualRateMixin, ERPNextQuotation):
	pass


class SalesOrder(KeepManualRateMixin, ERPNextSalesOrder):
	pass


class DeliveryNote(KeepManualRateMixin, ERPNextDeliveryNote):
	pass


class SalesInvoice(KeepManualRateMixin, ERPNextSalesInvoice):
	pass
