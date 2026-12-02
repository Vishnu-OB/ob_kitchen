import frappe
from frappe import _
from frappe.utils import flt


def execute(filters=None):
	filters = frappe._dict(filters or {})
	data = get_data(filters)
	return get_columns(), data, None, get_chart(data)


def get_columns():
	return [
		{"label": _("Item Code"), "fieldname": "item_code", "fieldtype": "Link", "options": "Item", "width": 165},
		{"label": _("Item Name"), "fieldname": "item_name", "fieldtype": "Data", "width": 170},
		{"label": _("Category"), "fieldname": "kitchen_category", "fieldtype": "Data", "width": 125},
		{"label": _("Source Type"), "fieldname": "source_type", "fieldtype": "Data", "width": 115},
		{"label": _("Material Grade"), "fieldname": "material_grade", "fieldtype": "Data", "width": 115},
		{"label": _("Specs"), "fieldname": "specs", "fieldtype": "Data", "width": 135},
		{"label": _("Warehouse"), "fieldname": "warehouse", "fieldtype": "Link", "options": "Warehouse", "width": 165},
		{"label": _("Warehouse Role"), "fieldname": "warehouse_role", "fieldtype": "Data", "width": 150},
		{"label": _("Actual Qty"), "fieldname": "actual_qty", "fieldtype": "Float", "width": 100},
		{"label": _("UOM"), "fieldname": "stock_uom", "fieldtype": "Link", "options": "UOM", "width": 70},
		{"label": _("Valuation Rate"), "fieldname": "valuation_rate", "fieldtype": "Currency", "width": 120},
		{"label": _("Stock Value"), "fieldname": "stock_value", "fieldtype": "Currency", "width": 125},
	]


def _format_specs(row) -> str:
	parts = []
	if flt(row.ob_capacity_litres) > 0:
		parts.append(f"{flt(row.ob_capacity_litres, 2):g}L")
	if flt(row.ob_diameter_cm) > 0:
		parts.append(f"{flt(row.ob_diameter_cm, 2):g}cm")
	if flt(row.ob_thickness_mm) > 0:
		parts.append(f"{flt(row.ob_thickness_mm, 2):g}mm")
	return " / ".join(parts) or "-"


def get_data(filters):
	conds = ["b.actual_qty != 0"]
	values = {}
	if filters.get("company"):
		conds.append("w.company = %(company)s")
		values["company"] = filters.company
	if filters.get("kitchen_category"):
		conds.append("it.ob_kitchen_category = %(kitchen_category)s")
		values["kitchen_category"] = filters.kitchen_category
	if filters.get("warehouse_role"):
		conds.append("w.ob_warehouse_role = %(warehouse_role)s")
		values["warehouse_role"] = filters.warehouse_role

	rows = frappe.db.sql(
		f"""
		SELECT
			b.item_code, it.item_name, it.item_group,
			it.ob_kitchen_category AS kitchen_category,
			it.ob_source_type AS source_type,
			it.ob_material_grade AS material_grade,
			it.ob_capacity_litres, it.ob_diameter_cm, it.ob_thickness_mm,
			b.warehouse, w.ob_warehouse_role AS warehouse_role, w.is_rejected_warehouse,
			b.actual_qty, b.stock_uom, b.valuation_rate, b.stock_value
		FROM `tabBin` b
		INNER JOIN `tabItem` it ON it.name = b.item_code
		INNER JOIN `tabWarehouse` w ON w.name = b.warehouse
		WHERE {" AND ".join(conds)}
		ORDER BY w.ob_warehouse_role ASC, it.ob_kitchen_category ASC, b.item_code ASC
		""",
		values,
		as_dict=True,
	)
	for row in rows:
		role = row.warehouse_role or ("Rejected Goods" if row.is_rejected_warehouse else row.item_group)
		row["warehouse_role"] = role
		row["kitchen_category"] = row.kitchen_category or row.item_group or "-"
		row["source_type"] = row.source_type or "-"
		row["material_grade"] = row.material_grade or "-"
		row["specs"] = _format_specs(row)
		row["actual_qty"] = flt(row.actual_qty, 3)
		row["valuation_rate"] = flt(row.valuation_rate, 2)
		row["stock_value"] = flt(row.stock_value, 2)
	return rows


def get_chart(data):
	by_role: dict[str, float] = {}
	for row in data:
		key = row["warehouse_role"]
		by_role[key] = by_role.get(key, 0.0) + flt(row["stock_value"])
	if not by_role:
		return None
	return {
		"data": {
			"labels": list(by_role.keys()),
			"datasets": [{"name": _("Stock Value"), "values": [flt(v, 2) for v in by_role.values()]}],
		},
		"type": "bar",
		"colors": ["#0F766E"],
	}
