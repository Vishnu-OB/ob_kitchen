import frappe
from frappe import _
from frappe.utils import flt


def execute(filters=None):
	filters = frappe._dict(filters or {})
	data = get_data(filters)
	return get_columns(), data, None, get_chart(data)


def get_columns():
	return [
		{"label": _("Work Order"), "fieldname": "work_order", "fieldtype": "Link", "options": "Work Order", "width": 145},
		{"label": _("Production Item"), "fieldname": "production_item", "fieldtype": "Link", "options": "Item", "width": 155},
		{"label": _("Category"), "fieldname": "kitchen_category", "fieldtype": "Data", "width": 115},
		{"label": _("WO Status"), "fieldname": "status", "fieldtype": "Data", "width": 110},
		{"label": _("Planned Qty"), "fieldname": "planned_qty", "fieldtype": "Float", "width": 100},
		{"label": _("Completed Qty"), "fieldname": "produced_qty", "fieldtype": "Float", "width": 110},
		{"label": _("Pending Qty"), "fieldname": "pending_qty", "fieldtype": "Float", "width": 105},
		{"label": _("Operation"), "fieldname": "operation", "fieldtype": "Link", "options": "Operation", "width": 125},
		{"label": _("Workstation"), "fieldname": "workstation", "fieldtype": "Link", "options": "Workstation", "width": 140},
		{"label": _("Planned Mins"), "fieldname": "planned_mins", "fieldtype": "Float", "width": 105},
		{"label": _("Actual Mins"), "fieldname": "actual_mins", "fieldtype": "Float", "width": 100},
		{"label": _("Utilisation %"), "fieldname": "utilisation_pct", "fieldtype": "Percent", "width": 105},
		{"label": _("Operating Cost"), "fieldname": "operating_cost", "fieldtype": "Currency", "width": 120},
	]


def get_data(filters):
	conds = ["wo.docstatus = 1"]
	values = {}
	if filters.get("company"):
		conds.append("wo.company = %(company)s")
		values["company"] = filters.company
	if filters.get("from_date"):
		conds.append("DATE(wo.creation) >= %(from_date)s")
		values["from_date"] = filters.from_date
	if filters.get("to_date"):
		conds.append("DATE(wo.creation) <= %(to_date)s")
		values["to_date"] = filters.to_date
	if filters.get("workstation"):
		conds.append("woo.workstation = %(workstation)s")
		values["workstation"] = filters.workstation

	rows = frappe.db.sql(
		f"""
		SELECT
			wo.name AS work_order, wo.production_item,
			COALESCE(it.ob_kitchen_category, '-') AS kitchen_category,
			wo.status, wo.qty AS planned_qty, wo.produced_qty,
			woo.operation, woo.workstation,
			COALESCE(woo.time_in_mins, 0) AS planned_mins,
			COALESCE(woo.actual_operation_time, 0) AS actual_mins,
			COALESCE(woo.actual_operating_cost, woo.planned_operating_cost, 0) AS operating_cost,
			COALESCE(woo.completed_qty, 0) AS op_completed_qty
		FROM `tabWork Order` wo
		INNER JOIN `tabItem` it ON it.name = wo.production_item
		LEFT JOIN `tabWork Order Operation` woo ON woo.parent = wo.name
		WHERE {" AND ".join(conds)}
		ORDER BY wo.creation DESC, woo.sequence_id ASC
		""",
		values,
		as_dict=True,
	)
	for row in rows:
		planned_qty = flt(row.planned_qty, 3)
		completed = flt(row.op_completed_qty or row.produced_qty, 3)
		row["planned_qty"] = planned_qty
		row["produced_qty"] = flt(row.produced_qty, 3)
		row["pending_qty"] = max(0.0, flt(planned_qty - completed, 3))
		planned_mins = flt(row.planned_mins, 2)
		actual_mins = flt(row.actual_mins, 2)
		row["planned_mins"] = planned_mins
		row["actual_mins"] = actual_mins
		row["utilisation_pct"] = flt((actual_mins / planned_mins) * 100.0, 2) if planned_mins > 0 and actual_mins > 0 else 0.0
		row["operating_cost"] = flt(row.operating_cost, 2)
	return rows


def get_chart(data):
	by_item: dict[str, dict] = {}
	for row in data:
		entry = by_item.setdefault(row["work_order"], {"planned": row["planned_qty"], "completed": row["produced_qty"]})
		entry["planned"] = max(entry["planned"], flt(row["planned_qty"]))
		entry["completed"] = max(entry["completed"], flt(row["produced_qty"]))
	if not by_item:
		return None
	labels = list(by_item.keys())[:10]
	return {
		"data": {
			"labels": labels,
			"datasets": [
				{"name": _("Planned Qty"), "values": [by_item[k]["planned"] for k in labels]},
				{"name": _("Completed Qty"), "values": [by_item[k]["completed"] for k in labels]},
			],
		},
		"type": "bar",
		"colors": ["#94A3B8", "#0F766E"],
	}
