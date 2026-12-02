import frappe
from frappe import _, bold
from frappe.utils import flt


def get_settings():
	"""Return cached OB Kitchen Settings or safe defaults before migration completes."""
	if not frappe.db.exists("DocType", "OB Kitchen Settings"):
		return frappe._dict(
			max_rejection_percentage=3.0,
			block_rejected_warehouse_release=1,
			block_bom_for_traded_items=1,
			enforce_qc_before_packing=1,
			prevent_duplicate_scrap_and_loss=1,
			notify_supervisor_on_excess_rejection=1,
			supervisor_role="Manufacturing Manager",
		)
	return frappe.get_cached_doc("OB Kitchen Settings")


def is_rejected_warehouse(warehouse: str | None) -> bool:
	"""Return True when the warehouse is marked as a Rejected warehouse or role is Rejected Goods."""
	if not warehouse:
		return False
	is_rej = frappe.get_cached_value("Warehouse", warehouse, "is_rejected_warehouse")
	role = frappe.get_cached_value("Warehouse", warehouse, "ob_warehouse_role")
	return bool(is_rej or role == "Rejected Goods")


def is_scrap_warehouse(warehouse: str | None) -> bool:
	"""Return True when the warehouse role is Scrap."""
	if not warehouse:
		return False
	return frappe.get_cached_value("Warehouse", warehouse, "ob_warehouse_role") == "Scrap"


def row_batches(row) -> list[str]:
	"""Extract batch numbers from direct batch_no or Serial and Batch Bundle."""
	if row.get("batch_no"):
		return [row.batch_no]
	if row.get("serial_and_batch_bundle"):
		return frappe.get_all(
			"Serial and Batch Entry",
			filters={"parent": row.serial_and_batch_bundle, "batch_no": ("is", "set")},
			pluck="batch_no",
		)
	return []


def latest_batch_qi(item_code: str, batch_no: str):
	"""Return the latest submitted Quality Inspection for a specific item and batch."""
	rows = frappe.get_all(
		"Quality Inspection",
		filters={"item_code": item_code, "batch_no": batch_no, "docstatus": 1},
		fields=["name", "status"],
		order_by="creation desc",
		limit=1,
	)
	return rows[0] if rows else None


def has_accepted_qi(row, doc_name: str | None = None) -> bool:
	"""Check whether row, batch, or document has an Accepted submitted Quality Inspection."""
	if row.get("quality_inspection"):
		return (
			frappe.db.get_value(
				"Quality Inspection",
				{"name": row.quality_inspection, "docstatus": 1, "status": "Accepted"},
				"name",
			)
			is not None
		)

	batches = row_batches(row)
	if batches:
		for batch_no in batches:
			qi = latest_batch_qi(row.item_code, batch_no)
			if not qi or qi.status != "Accepted":
				return False
		return True

	if doc_name and frappe.db.exists(
		"Quality Inspection",
		{"item_code": row.item_code, "reference_name": doc_name, "docstatus": 1, "status": "Accepted"},
	):
		return True

	latest_item_qi = frappe.get_all(
		"Quality Inspection",
		filters={"item_code": row.item_code, "docstatus": 1},
		fields=["status"],
		order_by="creation desc",
		limit=1,
	)
	return bool(latest_item_qi and latest_item_qi[0].status == "Accepted")


def validate_not_rejected_qi_batch(row, action_label: str):
	"""Block using, transferring, or selling a batch whose latest submitted QI is Rejected."""
	for batch_no in row_batches(row):
		qi = latest_batch_qi(row.item_code, batch_no)
		if qi and qi.status == "Rejected":
			frappe.throw(
				_(
					"Row #{0}: Batch {1} failed Quality Inspection ({2}) and cannot be {3} until a newer Accepted inspection is submitted."
				).format(row.idx, bold(batch_no), bold(qi.name), action_label)
			)


def validate_not_traded_only_item(item_code: str | None, doc_label: str):
	"""Prevent creating BOMs or Work Orders for Trading-only items."""
	if not item_code or not get_settings().block_bom_for_traded_items:
		return
	source_type, item_group = frappe.db.get_value(
		"Item", item_code, ["ob_source_type", "item_group"]
	) or (None, None)
	is_traded_only = source_type == "Traded" or (item_group == "Trading Goods" and source_type != "Both")
	if is_traded_only:
		frappe.throw(
			_(
				"Item {0} is configured as a Traded product and cannot be used in a {1}. "
				"Purchase it directly into Trading Goods, or set Business Source to Both if also manufactured."
			).format(bold(item_code), bold(doc_label))
		)


def _warehouse_role_stock_value(role: str) -> float:
	total = frappe.db.sql(
		"""
		SELECT COALESCE(SUM(b.stock_value), 0)
		FROM `tabBin` b
		INNER JOIN `tabWarehouse` w ON w.name = b.warehouse
		WHERE w.ob_warehouse_role = %s
		""",
		(role,),
	)[0][0]
	return flt(total, 2)


@frappe.whitelist()
def get_trading_stock_value_card(filters=None):
	"""Return total stock value in Trading Goods warehouses."""
	return {
		"value": _warehouse_role_stock_value("Trading Goods"),
		"fieldtype": "Currency",
		"route": ["query-report", "Kitchen Stock Summary"],
	}


@frappe.whitelist()
def get_finished_stock_value_card(filters=None):
	"""Return total stock value in Finished Goods warehouses."""
	return {
		"value": _warehouse_role_stock_value("Finished Goods"),
		"fieldtype": "Currency",
		"route": ["query-report", "Kitchen Stock Summary"],
	}


@frappe.whitelist()
def get_rejected_stock_qty_card(filters=None):
	"""Return total quantity held in Rejected Goods warehouses."""
	total = frappe.db.sql(
		"""
		SELECT COALESCE(SUM(b.actual_qty), 0)
		FROM `tabBin` b
		INNER JOIN `tabWarehouse` w ON w.name = b.warehouse
		WHERE w.is_rejected_warehouse = 1 OR w.ob_warehouse_role = 'Rejected Goods'
		"""
	)[0][0]
	return {
		"value": flt(total, 2),
		"fieldtype": "Float",
		"route": ["query-report", "Kitchen Quality Rejection and Subcontracting"],
	}
