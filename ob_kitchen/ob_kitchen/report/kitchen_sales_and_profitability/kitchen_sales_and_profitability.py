import frappe
from frappe import _
from frappe.utils import flt


def execute(filters=None):
	filters = frappe._dict(filters or {})
	data = get_data(filters)
	return get_columns(), data, None, get_chart(data)


def get_columns():
	return [
		{"label": _("Item Code"), "fieldname": "item_code", "fieldtype": "Link", "options": "Item", "width": 160},
		{"label": _("Item Name"), "fieldname": "item_name", "fieldtype": "Data", "width": 170},
		{"label": _("Category"), "fieldname": "kitchen_category", "fieldtype": "Data", "width": 115},
		{"label": _("Sales Source"), "fieldname": "sales_source", "fieldtype": "Data", "width": 120},
		{"label": _("Sold Qty"), "fieldname": "sold_qty", "fieldtype": "Float", "width": 95},
		{"label": _("UOM"), "fieldname": "stock_uom", "fieldtype": "Link", "options": "UOM", "width": 70},
		{"label": _("Sales Revenue"), "fieldname": "revenue", "fieldtype": "Currency", "width": 125},
		{"label": _("Cost of Goods"), "fieldname": "cogs", "fieldtype": "Currency", "width": 125},
		{"label": _("Gross Profit"), "fieldname": "gross_profit", "fieldtype": "Currency", "width": 125},
		{"label": _("Margin %"), "fieldname": "margin_pct", "fieldtype": "Percent", "width": 95},
		{"label": _("Outstanding"), "fieldname": "outstanding", "fieldtype": "Currency", "width": 115},
		{"label": _("Movement"), "fieldname": "movement", "fieldtype": "Data", "width": 110},
	]


def _classify_sales_source(wh_role: str | None, source_type: str | None, item_group: str | None) -> str:
	if wh_role == "Trading Goods" or source_type == "Traded" or (item_group == "Trading Goods" and source_type != "Both"):
		return "Trading"
	if wh_role in ("Finished Goods", "Dispatch") or source_type == "Manufactured" or item_group == "Finished Goods":
		return "Manufacturing"
	return "Mixed / Other"


def _get_item_cost_map(item_codes: list[str]) -> dict[str, float]:
	if not item_codes:
		return {}
	sle_rows = frappe.db.sql(
		"""
		SELECT item_code, ABS(SUM(stock_value_difference)) / NULLIF(ABS(SUM(actual_qty)), 0) AS avg_cost
		FROM `tabStock Ledger Entry`
		WHERE is_cancelled = 0 AND actual_qty < 0 AND item_code IN %(items)s
		GROUP BY item_code
		""",
		{"items": item_codes},
		as_dict=True,
	)
	costs = {r.item_code: flt(r.avg_cost) for r in sle_rows if flt(r.avg_cost) > 0}
	for code in item_codes:
		if code not in costs:
			costs[code] = flt(frappe.db.get_value("Item", code, "valuation_rate"))
	return costs


def get_data(filters):
	si_conds = ["si.docstatus = 1", "si.is_return = 0"]
	values = {}
	if filters.get("company"):
		si_conds.append("si.company = %(company)s")
		values["company"] = filters.company
	if filters.get("from_date"):
		si_conds.append("si.posting_date >= %(from_date)s")
		values["from_date"] = filters.from_date
	if filters.get("to_date"):
		si_conds.append("si.posting_date <= %(to_date)s")
		values["to_date"] = filters.to_date

	si_rows = frappe.db.sql(
		f"""
		SELECT
			sii.item_code, it.item_name, it.item_group, it.stock_uom,
			it.ob_kitchen_category AS kitchen_category, it.ob_source_type AS source_type,
			w.ob_warehouse_role AS wh_role,
			sii.stock_qty AS sold_qty, sii.base_net_amount AS revenue,
			CASE WHEN si.base_grand_total > 0
				THEN (sii.base_net_amount / si.base_grand_total) * si.outstanding_amount
				ELSE 0 END AS outstanding
		FROM `tabSales Invoice Item` sii
		INNER JOIN `tabSales Invoice` si ON si.name = sii.parent
		INNER JOIN `tabItem` it ON it.name = sii.item_code
		LEFT JOIN `tabWarehouse` w ON w.name = sii.warehouse
		WHERE {" AND ".join(si_conds)}
		""",
		values,
		as_dict=True,
	)

	dn_conds = ["dn.docstatus = 1", "dn.is_return = 0", "COALESCE(dni.billed_amt, 0) = 0"]
	if filters.get("company"):
		dn_conds.append("dn.company = %(company)s")
	if filters.get("from_date"):
		dn_conds.append("dn.posting_date >= %(from_date)s")
	if filters.get("to_date"):
		dn_conds.append("dn.posting_date <= %(to_date)s")

	dn_rows = frappe.db.sql(
		f"""
		SELECT
			dni.item_code, it.item_name, it.item_group, it.stock_uom,
			it.ob_kitchen_category AS kitchen_category, it.ob_source_type AS source_type,
			w.ob_warehouse_role AS wh_role,
			dni.stock_qty AS sold_qty, dni.base_net_amount AS revenue,
			0 AS outstanding
		FROM `tabDelivery Note Item` dni
		INNER JOIN `tabDelivery Note` dn ON dn.name = dni.parent
		INNER JOIN `tabItem` it ON it.name = dni.item_code
		LEFT JOIN `tabWarehouse` w ON w.name = dni.warehouse
		WHERE {" AND ".join(dn_conds)}
		""",
		values,
		as_dict=True,
	)

	merged: dict[tuple[str, str], dict] = {}
	for row in si_rows + dn_rows:
		source = _classify_sales_source(row.wh_role, row.source_type, row.item_group)
		if filters.get("sales_source") and source != filters.sales_source:
			continue
		key = (row.item_code, source)
		entry = merged.setdefault(
			key,
			{
				"item_code": row.item_code,
				"item_name": row.item_name,
				"kitchen_category": row.kitchen_category or row.item_group or "-",
				"sales_source": source,
				"stock_uom": row.stock_uom,
				"sold_qty": 0.0,
				"revenue": 0.0,
				"outstanding": 0.0,
			},
		)
		entry["sold_qty"] += flt(row.sold_qty)
		entry["revenue"] += flt(row.revenue)
		entry["outstanding"] += flt(row.outstanding)

	cost_map = _get_item_cost_map(list({k[0] for k in merged}))
	result = []
	for (item_code, _source), row in sorted(merged.items(), key=lambda x: -x[1]["revenue"]):
		qty = flt(row["sold_qty"], 3)
		rev = flt(row["revenue"], 2)
		cogs = flt(qty * cost_map.get(item_code, 0.0), 2)
		profit = flt(rev - cogs, 2)
		movement = "Fast Moving" if qty >= 20 else ("Moderate" if qty >= 5 else "Slow Moving")
		result.append(
			{
				"item_code": item_code,
				"item_name": row["item_name"],
				"kitchen_category": row["kitchen_category"],
				"sales_source": row["sales_source"],
				"sold_qty": qty,
				"stock_uom": row["stock_uom"],
				"revenue": rev,
				"cogs": cogs,
				"gross_profit": profit,
				"margin_pct": flt((profit / rev) * 100.0, 2) if rev > 0 else 0.0,
				"outstanding": flt(row["outstanding"], 2),
				"movement": movement,
			}
		)
	return result


def get_chart(data):
	by_source: dict[str, list[float]] = {}
	for row in data:
		vals = by_source.setdefault(row["sales_source"], [0.0, 0.0])
		vals[0] += flt(row["revenue"])
		vals[1] += flt(row["gross_profit"])
	if not by_source:
		return None
	labels = list(by_source.keys())
	return {
		"data": {
			"labels": labels,
			"datasets": [
				{"name": _("Sales Revenue"), "values": [flt(by_source[k][0], 2) for k in labels]},
				{"name": _("Gross Profit"), "values": [flt(by_source[k][1], 2) for k in labels]},
			],
		},
		"type": "bar",
		"colors": ["#0F766E", "#16A34A"],
	}
