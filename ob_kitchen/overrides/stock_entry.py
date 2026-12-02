import frappe
from frappe import _, bold
from frappe.utils import flt

from ob_kitchen.overrides.notifications import notify_supervisor_excess_rejection
from ob_kitchen.overrides.utils import (
	get_settings,
	has_accepted_qi,
	is_rejected_warehouse,
	row_batches,
	validate_not_rejected_qi_batch,
)


def validate_stock_entry(doc, method=None):
	"""Enforce rejected warehouse quarantine, QC/Packing caps, no scrap+loss double counting, and rejection alerts."""
	settings = get_settings()
	if settings.block_rejected_warehouse_release:
		_validate_rejected_quarantine(doc)

	_validate_rejection_fields(doc, settings)

	if doc.purpose != "Manufacture":
		return

	if settings.enforce_qc_before_packing and doc.work_order:
		_validate_approved_manufacture_qty(doc)

	_compute_manufacture_rejection_rate(doc, settings)


def on_submit_stock_entry(doc, method=None):
	if doc.purpose != "Manufacture":
		return
	_propagate_source_batches(doc)
	settings = get_settings()
	if not settings.notify_supervisor_on_excess_rejection:
		return
	limit = flt(settings.max_rejection_percentage)
	rate = flt(doc.get("ob_rejection_rate_pct"))
	if limit > 0 and rate > limit:
		notify_supervisor_excess_rejection(doc, rejection_pct=rate, limit_pct=limit, settings=settings)


def _validate_rejected_quarantine(doc):
	if doc.purpose == "Material Issue":
		return
	for row in doc.get("items") or []:
		if not row.s_warehouse:
			continue
		if is_rejected_warehouse(row.s_warehouse):
			if not has_accepted_qi(row, doc.name):
				frappe.throw(
					_(
						"Row #{0}: Cannot release {1} from Rejected Warehouse {2} until an Accepted Quality Inspection is recorded."
					).format(row.idx, bold(row.item_code), bold(row.s_warehouse))
				)
		else:
			validate_not_rejected_qi_batch(row, _("transferred or consumed"))


def _validate_rejection_fields(doc, settings):
	rejected = flt(doc.get("ob_rejected_qty"))
	rework = flt(doc.get("ob_rework_qty"))
	scrap_kg = flt(doc.get("ob_scrap_weight_kg"))
	process_loss = flt(doc.get("process_loss_qty"))
	if rejected < 0 or rework < 0 or scrap_kg < 0:
		frappe.throw(_("Rejected Qty, Rework Qty, and Scrap Weight (Kg) cannot be negative."))

	has_loss = any(v > 0 for v in (rejected, rework, scrap_kg, process_loss))
	if not has_loss:
		return

	if not doc.get("ob_disposition"):
		frappe.throw(_("Rejection / Scrap Disposition is required when rejection, rework, loss, or scrap is recorded."))
	if not doc.get("ob_rejection_reason"):
		frappe.throw(_("Rejection / Loss Reason is required when rejection, rework, loss, or scrap is recorded."))

	if not settings.prevent_duplicate_scrap_and_loss or doc.purpose != "Manufacture":
		return

	disposition = doc.get("ob_disposition")
	if disposition == "Scrap (Kg)" and process_loss > 0:
		frappe.throw(
			_(
				"Cannot record Process Loss Qty ({0}) when Disposition is Scrap (Kg) — avoid counting the same material as both scrap and process loss."
			).format(bold(process_loss))
		)

	finished_items = {row.item_code for row in (doc.get("items") or []) if row.is_finished_item}
	rejected_target_rows = [
		row
		for row in (doc.get("items") or [])
		if row.t_warehouse and not row.is_finished_item and is_rejected_warehouse(row.t_warehouse)
	]
	if disposition == "Process Loss" and process_loss > 0 and any(r.item_code in finished_items for r in rejected_target_rows):
		frappe.throw(
			_(
				"Cannot move finished item into Rejected Goods and also post Process Loss Qty ({0}) — choose Rejected Stock or Process Loss, not both."
			).format(bold(process_loss))
		)


def _validate_approved_manufacture_qty(doc):
	ops = frappe.get_all(
		"Work Order Operation",
		fields=["operation", "completed_qty"],
		filters={"parent": doc.work_order, "docstatus": 1},
		order_by="sequence_id asc, idx asc",
	)
	if not ops:
		return

	packing_ops = [op for op in ops if op.operation == "Packing"]
	qc_ops = [op for op in ops if op.operation == "Quality Check"]
	if packing_ops:
		approved_cap = min(flt(op.completed_qty) for op in packing_ops)
		stage_label = "Packing"
	elif qc_ops:
		approved_cap = min(flt(op.completed_qty) for op in qc_ops)
		stage_label = "Quality Check"
	else:
		return

	finished_in_entry = sum(flt(row.transfer_qty or row.qty) for row in doc.items if row.is_finished_item)
	already_produced = flt(frappe.db.get_value("Work Order", doc.work_order, "produced_qty"))
	if doc.docstatus == 1:
		submitted_entries = frappe.db.sql(
			"""
			SELECT COALESCE(SUM(sed.transfer_qty), 0)
			FROM `tabStock Entry Detail` sed
			INNER JOIN `tabStock Entry` se ON se.name = sed.parent
			WHERE se.work_order = %s
			  AND se.purpose = 'Manufacture'
			  AND se.docstatus = 1
			  AND se.name != %s
			  AND sed.is_finished_item = 1
			""",
			(doc.work_order, doc.name or ""),
		)
		already_produced = flt(submitted_entries[0][0]) if submitted_entries else 0.0

	precision = doc.precision("fg_completed_qty")
	if flt(finished_in_entry + already_produced, precision) > flt(approved_cap, precision):
		frappe.throw(
			_(
				"Finished goods qty ({0}) + already manufactured ({1}) exceeds {2} approved qty ({3}) for Work Order {4}."
			).format(
				bold(finished_in_entry),
				bold(already_produced),
				bold(stage_label),
				bold(approved_cap),
				bold(doc.work_order),
			)
		)


def _compute_manufacture_rejection_rate(doc, settings):
	actual_fg = sum(flt(row.transfer_qty or row.qty) for row in (doc.get("items") or []) if row.is_finished_item)
	rejected = max(flt(doc.get("ob_rejected_qty")), flt(doc.get("process_loss_qty")))
	rework = flt(doc.get("ob_rework_qty"))
	total_non_pass = rejected + rework
	denom = actual_fg + flt(doc.get("process_loss_qty"))
	if denom <= 0:
		denom = flt(doc.fg_completed_qty) or (actual_fg + rejected + rework)
	rate = flt((total_non_pass / denom) * 100.0, 2) if denom > 0 and total_non_pass > 0 else 0.0
	doc.ob_rejection_rate_pct = rate

	limit = flt(settings.max_rejection_percentage)
	if limit > 0 and rate > limit:
		frappe.msgprint(
			_("Rejection rate ({0}%) exceeds approved limit ({1}%). Supervisor will be notified.").format(
				bold(rate), bold(limit)
			),
			title=_("Excess Rejection Warning"),
			indicator="orange",
			alert=True,
		)


def _propagate_source_batches(doc):
	"""Link newly manufactured batches back to the primary consumed raw material or semi-finished batch."""
	source_batches = []
	for row in doc.get("items") or []:
		if not row.s_warehouse or row.t_warehouse:
			continue
		cat = frappe.get_cached_value("Item", row.item_code, "ob_kitchen_category")
		if cat == "Packing Material":
			continue
		source_batches.extend(row_batches(row))
	if not source_batches:
		return

	primary_source = source_batches[0]
	for row in doc.get("items") or []:
		if not row.t_warehouse or row.s_warehouse:
			continue
		for target_batch in row_batches(row):
			if target_batch != primary_source and not frappe.db.get_value("Batch", target_batch, "ob_source_batch_no"):
				frappe.db.set_value("Batch", target_batch, "ob_source_batch_no", primary_source)
