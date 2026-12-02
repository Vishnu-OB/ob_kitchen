import frappe
from frappe import _
from frappe.utils import flt


def execute(filters=None):
	filters = frappe._dict(filters or {})
	data = get_data(filters)
	return get_columns(), data, None, get_chart(data)


def get_columns():
	return [
		{"label": _("Posting Date"), "fieldname": "posting_date", "fieldtype": "Date", "width": 100},
		{"label": _("Track"), "fieldname": "record_type", "fieldtype": "Data", "width": 135},
		{"label": _("DocType"), "fieldname": "ref_doctype", "fieldtype": "Data", "width": 130},
		{"label": _("Reference"), "fieldname": "ref_name", "fieldtype": "Dynamic Link", "options": "ref_doctype", "width": 145},
		{"label": _("Item Code"), "fieldname": "item_code", "fieldtype": "Link", "options": "Item", "width": 150},
		{"label": _("Operation / Supplier"), "fieldname": "op_or_supplier", "fieldtype": "Data", "width": 145},
		{"label": _("Planned / Ordered Qty"), "fieldname": "planned_qty", "fieldtype": "Float", "width": 120},
		{"label": _("Accepted / Recd Qty"), "fieldname": "accepted_qty", "fieldtype": "Float", "width": 120},
		{"label": _("Rejected Qty"), "fieldname": "rejected_qty", "fieldtype": "Float", "width": 100},
		{"label": _("Rework Qty"), "fieldname": "rework_qty", "fieldtype": "Float", "width": 95},
		{"label": _("Rejection %"), "fieldname": "rejection_pct", "fieldtype": "Percent", "width": 100},
		{"label": _("Scrap (Kg)"), "fieldname": "scrap_weight_kg", "fieldtype": "Float", "width": 95},
		{"label": _("Disposition / Status"), "fieldname": "disposition", "fieldtype": "Data", "width": 135},
		{"label": _("Reason"), "fieldname": "reason", "fieldtype": "Data", "width": 150},
	]


def _append_date_company(conds: list[str], alias: str, date_col: str, filters, values: dict):
	if filters.get("company"):
		conds.append(f"{alias}.company = %(company)s")
		values["company"] = filters.company
	if filters.get("from_date"):
		conds.append(f"{alias}.{date_col} >= %(from_date)s")
		values["from_date"] = filters.from_date
	if filters.get("to_date"):
		conds.append(f"{alias}.{date_col} <= %(to_date)s")
		values["to_date"] = filters.to_date


def get_data(filters):
	rows = []
	values = {}
	rec_filter = filters.get("record_type")

	if rec_filter in (None, "", "Quality & Rejection"):
		jc_conds = ["jc.docstatus = 1"]
		_append_date_company(jc_conds, "jc", "posting_date", filters, values)
		for jc in frappe.db.sql(
			f"""
			SELECT
				jc.posting_date, jc.name AS ref_name, jc.production_item AS item_code,
				jc.operation AS op_or_supplier, jc.for_quantity, jc.total_completed_qty,
				jc.ob_rejected_qty, jc.ob_rework_qty, jc.process_loss_qty,
				jc.ob_scrap_weight_kg, jc.ob_rejection_rate_pct,
				jc.ob_disposition, jc.ob_rejection_reason
			FROM `tabJob Card` jc
			WHERE {" AND ".join(jc_conds)}
			ORDER BY jc.posting_date DESC, jc.creation DESC
			""",
			values,
			as_dict=True,
		):
			rej = max(flt(jc.ob_rejected_qty), flt(jc.process_loss_qty))
			rew = flt(jc.ob_rework_qty)
			scrap = flt(jc.ob_scrap_weight_kg)
			if rej == 0 and rew == 0 and scrap == 0:
				continue
			rows.append(
				{
					"posting_date": jc.posting_date,
					"record_type": "Quality & Rejection",
					"ref_doctype": "Job Card",
					"ref_name": jc.ref_name,
					"item_code": jc.item_code,
					"op_or_supplier": jc.op_or_supplier or "-",
					"planned_qty": flt(jc.for_quantity, 3),
					"accepted_qty": flt(jc.total_completed_qty, 3),
					"rejected_qty": flt(rej, 3),
					"rework_qty": flt(rew, 3),
					"rejection_pct": flt(jc.ob_rejection_rate_pct, 2),
					"scrap_weight_kg": flt(scrap, 3),
					"disposition": jc.ob_disposition or "-",
					"reason": jc.ob_rejection_reason or "-",
				}
			)

		se_conds = ["se.docstatus = 1", "se.purpose = 'Manufacture'"]
		_append_date_company(se_conds, "se", "posting_date", filters, values)
		for se in frappe.db.sql(
			f"""
			SELECT
				se.posting_date, se.name AS ref_name, sed.item_code,
				se.fg_completed_qty, se.process_loss_qty,
				se.ob_rejected_qty, se.ob_rework_qty, se.ob_scrap_weight_kg,
				se.ob_rejection_rate_pct, se.ob_disposition, se.ob_rejection_reason
			FROM `tabStock Entry` se
			INNER JOIN `tabStock Entry Detail` sed ON sed.parent = se.name AND sed.is_finished_item = 1
			WHERE {" AND ".join(se_conds)}
			ORDER BY se.posting_date DESC, se.creation DESC
			""",
			values,
			as_dict=True,
		):
			rej = max(flt(se.ob_rejected_qty), flt(se.process_loss_qty))
			rew = flt(se.ob_rework_qty)
			scrap = flt(se.ob_scrap_weight_kg)
			if rej == 0 and rew == 0 and scrap == 0:
				continue
			rows.append(
				{
					"posting_date": se.posting_date,
					"record_type": "Quality & Rejection",
					"ref_doctype": "Stock Entry",
					"ref_name": se.ref_name,
					"item_code": se.item_code,
					"op_or_supplier": "Manufacture",
					"planned_qty": flt(flt(se.fg_completed_qty) + flt(se.process_loss_qty), 3),
					"accepted_qty": flt(se.fg_completed_qty, 3),
					"rejected_qty": flt(rej, 3),
					"rework_qty": flt(rew, 3),
					"rejection_pct": flt(se.ob_rejection_rate_pct, 2),
					"scrap_weight_kg": flt(scrap, 3),
					"disposition": se.ob_disposition or "-",
					"reason": se.ob_rejection_reason or "-",
				}
			)

		qi_conds = ["qi.docstatus = 1", "qi.status = 'Rejected'"]
		_append_date_company(qi_conds, "qi", "report_date", filters, values)
		for qi in frappe.db.sql(
			f"""
			SELECT
				qi.report_date AS posting_date, qi.name AS ref_name, qi.item_code,
				qi.inspection_type, qi.sample_size, qi.status, qi.remarks
			FROM `tabQuality Inspection` qi
			WHERE {" AND ".join(qi_conds)}
			ORDER BY qi.report_date DESC, qi.creation DESC
			""",
			values,
			as_dict=True,
		):
			rows.append(
				{
					"posting_date": qi.posting_date,
					"record_type": "Quality & Rejection",
					"ref_doctype": "Quality Inspection",
					"ref_name": qi.ref_name,
					"item_code": qi.item_code,
					"op_or_supplier": qi.inspection_type or "-",
					"planned_qty": flt(qi.sample_size, 3),
					"accepted_qty": 0.0,
					"rejected_qty": flt(qi.sample_size, 3),
					"rework_qty": 0.0,
					"rejection_pct": 100.0 if flt(qi.sample_size) > 0 else 0.0,
					"scrap_weight_kg": 0.0,
					"disposition": qi.status,
					"reason": (qi.remarks or "Rejected Quality Inspection")[:140],
				}
			)

	if rec_filter in (None, "", "Subcontracting") and frappe.db.exists("DocType", "Subcontracting Order"):
		sco_conds = ["sco.docstatus = 1"]
		_append_date_company(sco_conds, "sco", "transaction_date", filters, values)
		for sco in frappe.db.sql(
			f"""
			SELECT
				sco.transaction_date AS posting_date, sco.name AS ref_name,
				scoi.item_code, sco.supplier AS op_or_supplier,
				scoi.qty AS planned_qty, scoi.received_qty AS accepted_qty,
				sco.status
			FROM `tabSubcontracting Order` sco
			INNER JOIN `tabSubcontracting Order Item` scoi ON scoi.parent = sco.name
			WHERE {" AND ".join(sco_conds)}
			ORDER BY sco.transaction_date DESC, sco.creation DESC
			""",
			values,
			as_dict=True,
		):
			rows.append(
				{
					"posting_date": sco.posting_date,
					"record_type": "Subcontracting",
					"ref_doctype": "Subcontracting Order",
					"ref_name": sco.ref_name,
					"item_code": sco.item_code,
					"op_or_supplier": sco.op_or_supplier or "-",
					"planned_qty": flt(sco.planned_qty, 3),
					"accepted_qty": flt(sco.accepted_qty, 3),
					"rejected_qty": 0.0,
					"rework_qty": 0.0,
					"rejection_pct": 0.0,
					"scrap_weight_kg": 0.0,
					"disposition": sco.status or "-",
					"reason": _("Pending Qty: {0}").format(
						max(0.0, flt(sco.planned_qty) - flt(sco.accepted_qty))
					),
				}
			)

	rows.sort(key=lambda r: str(r.get("posting_date") or ""), reverse=True)
	return rows


def get_chart(data):
	by_label: dict[str, list[float]] = {}
	for row in data:
		if row["record_type"] != "Quality & Rejection":
			continue
		key = row["op_or_supplier"]
		vals = by_label.setdefault(key, [0.0, 0.0])
		vals[0] += flt(row["rejected_qty"])
		vals[1] += flt(row["rework_qty"])
	if not by_label:
		return None
	labels = list(by_label.keys())
	return {
		"data": {
			"labels": labels,
			"datasets": [
				{"name": _("Rejected Qty"), "values": [by_label[k][0] for k in labels]},
				{"name": _("Rework Qty"), "values": [by_label[k][1] for k in labels]},
			],
		},
		"type": "bar",
		"colors": ["#DC2626", "#D97706"],
	}
