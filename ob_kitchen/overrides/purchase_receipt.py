import frappe
from frappe import _, bold
from frappe.utils import flt

from ob_kitchen.overrides.utils import get_settings, is_rejected_warehouse


def validate_purchase_receipt(doc, method=None):
	"""Ensure rejected purchase quantities go only to Rejected Warehouses and accepted stock never lands there."""
	if doc.get("is_return") or not get_settings().block_rejected_warehouse_release:
		return

	for row in doc.get("items") or []:
		if row.warehouse and is_rejected_warehouse(row.warehouse):
			frappe.throw(
				_(
					"Row #{0}: Accepted warehouse {1} cannot be a Rejected Warehouse. "
					"Record rejected pieces in Rejected Qty and Rejected Warehouse instead."
				).format(row.idx, bold(row.warehouse))
			)

		if flt(row.get("rejected_qty")) > 0:
			if not row.get("rejected_warehouse"):
				frappe.throw(
					_("Row #{0}: Rejected Warehouse is required when Rejected Qty ({1}) is greater than 0.").format(
						row.idx, bold(row.rejected_qty)
					)
				)
			if not is_rejected_warehouse(row.rejected_warehouse):
				frappe.throw(
					_(
						"Row #{0}: Rejected Warehouse {1} must have Is Rejected Warehouse checked "
						"or Kitchenware Warehouse Role set to Rejected Goods."
					).format(row.idx, bold(row.rejected_warehouse))
				)
