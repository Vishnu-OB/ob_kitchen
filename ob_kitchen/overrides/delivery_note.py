import frappe
from frappe import _, bold
from frappe.utils import flt

from ob_kitchen.overrides.utils import get_settings, is_rejected_warehouse, validate_not_rejected_qi_batch


def _validate_outward_rows(doc):
	if doc.get("is_return") or not get_settings().block_rejected_warehouse_release:
		return
	for row in (doc.get("items") or []) + (doc.get("packed_items") or []):
		if row.warehouse and is_rejected_warehouse(row.warehouse):
			frappe.throw(
				_(
					"Row #{0}: Warehouse {1} is a Rejected Warehouse and cannot be dispatched or sold directly."
				).format(row.idx, bold(row.warehouse))
			)
		validate_not_rejected_qi_batch(row, _("sold or delivered"))


def validate_delivery_note(doc, method=None):
	"""Block delivery of stock from Rejected Warehouses or batches with Rejected Quality Inspection."""
	_validate_outward_rows(doc)


def validate_sales_invoice(doc, method=None):
	"""Block direct stock-updating Sales Invoices from Rejected Warehouses or Rejected batches."""
	if doc.get("update_stock"):
		_validate_outward_rows(doc)
