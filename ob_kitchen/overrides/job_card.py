import frappe
from frappe import _, bold
from frappe.utils import flt

from ob_kitchen.overrides.notifications import notify_supervisor_excess_rejection
from ob_kitchen.overrides.utils import get_settings


def validate_job_card(doc, method=None):
	"""Validate batch sync, rejections/rework, no scrap+loss double counting, and operation sequence."""
	_sync_batch(doc)
	settings = get_settings()
	_validate_and_sync_quantities(doc, settings)
	_validate_loss_reason_and_disposition(doc)
	_validate_previous_operation_qty(doc, settings)
	_compute_rejection_rate_and_warn(doc, settings)


def on_submit_job_card(doc, method=None):
	settings = get_settings()
	if not settings.notify_supervisor_on_excess_rejection:
		return
	limit = flt(settings.max_rejection_percentage)
	if limit > 0 and flt(doc.ob_rejection_rate_pct) > limit:
		notify_supervisor_excess_rejection(
			doc,
			rejection_pct=flt(doc.ob_rejection_rate_pct),
			limit_pct=limit,
			settings=settings,
		)


def _sync_batch(doc):
	if doc.get("ob_batch_no"):
		doc.batch_no = doc.ob_batch_no
	elif doc.get("batch_no") and not doc.get("ob_batch_no"):
		doc.ob_batch_no = doc.batch_no


def _validate_and_sync_quantities(doc, settings):
	rejected = flt(doc.get("ob_rejected_qty"))
	rework = flt(doc.get("ob_rework_qty"))
	scrap_kg = flt(doc.get("ob_scrap_weight_kg"))
	process_loss = flt(doc.get("process_loss_qty"))
	if rejected < 0 or rework < 0 or scrap_kg < 0:
		frappe.throw(_("Rejected Qty, Rework Qty, and Scrap Weight (Kg) cannot be negative."))

	disposition = doc.get("ob_disposition")
	if settings.prevent_duplicate_scrap_and_loss and disposition == "Scrap (Kg)" and process_loss > 0 and rejected > 0:
		frappe.throw(
			_(
				"Do not record Process Loss Qty ({0}) when Disposition is Scrap (Kg) with Rejected Qty ({1}) "
				"so the same material is not counted as both scrap and process loss."
			).format(bold(process_loss), bold(rejected))
		)

	if disposition == "Process Loss" and rejected > 0 and process_loss == 0:
		doc.process_loss_qty = rejected
		process_loss = rejected

	effective_loss = max(rejected, process_loss) if disposition == "Process Loss" else rejected
	if flt(doc.for_quantity) > 0:
		precision = doc.precision("total_completed_qty")
		overprod_pct = flt(
			frappe.db.get_single_value("Manufacturing Settings", "overproduction_percentage_for_work_order")
		)
		max_for_qty = flt(doc.for_quantity) * (1 + overprod_pct / 100.0)
		accounted = flt(flt(doc.total_completed_qty) + effective_loss + rework, precision)
		if accounted > flt(max_for_qty, precision):
			frappe.throw(
				_(
					"Completed ({0}) + Rejected ({1}) + Rework ({2}) = {3} cannot exceed Qty to Manufacture ({4})."
				).format(
					bold(doc.total_completed_qty),
					bold(effective_loss),
					bold(rework),
					bold(accounted),
					bold(max_for_qty),
				)
			)


def _validate_loss_reason_and_disposition(doc):
	has_loss = any(
		flt(doc.get(f)) > 0
		for f in ("ob_rejected_qty", "ob_rework_qty", "process_loss_qty", "ob_scrap_weight_kg")
	)
	if not has_loss:
		return
	if not doc.get("ob_disposition"):
		frappe.throw(_("Disposition is required when Rejected, Rework, Process Loss, or Scrap Weight is recorded."))
	if not doc.get("ob_rejection_reason"):
		frappe.throw(_("Rejection / Loss Reason is required when Rejected, Rework, Process Loss, or Scrap Weight is recorded."))


def _validate_previous_operation_qty(doc, settings):
	if doc.is_new() or doc.is_corrective_job_card or not (doc.work_order and doc.sequence_id):
		return

	rejected = flt(doc.get("ob_rejected_qty"))
	rework = flt(doc.get("ob_rework_qty"))
	completed = flt(doc.total_completed_qty)
	if (completed + rejected + rework) <= 0:
		return

	other_cards = frappe.get_all(
		"Job Card",
		fields=["total_completed_qty"],
		filters={
			"docstatus": 1,
			"work_order": doc.work_order,
			"operation_id": doc.operation_id,
			"is_corrective_job_card": 0,
			"name": ("!=", doc.name or ""),
		},
	)
	total_completed_for_op = sum(flt(r.total_completed_qty) for r in other_cards) + completed

	prev_ops = frappe.get_all(
		"Work Order Operation",
		fields=["operation", "completed_qty", "sequence_id"],
		filters={"parent": doc.work_order, "docstatus": 1, "sequence_id": ("<", doc.sequence_id)},
		order_by="sequence_id asc, idx asc",
	)

	precision = doc.precision("total_completed_qty")
	for prev in prev_ops:
		prev_completed = flt(prev.completed_qty, precision)
		if prev_completed <= 0:
			frappe.throw(
				_("Cannot complete operation {0}: previous operation {1} has completed 0 quantity.").format(
					bold(doc.operation), bold(prev.operation)
				)
			)
		if flt(total_completed_for_op, precision) > prev_completed:
			frappe.throw(
				_(
					"Operation {0} completed quantity ({1}) cannot exceed previous operation {2} completed quantity ({3})."
				).format(
					bold(doc.operation),
					bold(total_completed_for_op),
					bold(prev.operation),
					bold(prev_completed),
				)
			)

	if settings.enforce_qc_before_packing and doc.operation == "Packing":
		for qc in [op for op in prev_ops if op.operation == "Quality Check"]:
			qc_approved = flt(qc.completed_qty, precision)
			if flt(total_completed_for_op, precision) > qc_approved:
				frappe.throw(
					_("Packing quantity ({0}) cannot exceed Quality Check approved quantity ({1}).").format(
						bold(total_completed_for_op), bold(qc_approved)
					)
				)


def _compute_rejection_rate_and_warn(doc, settings):
	for_qty = flt(doc.for_quantity)
	rejected_units = max(flt(doc.get("ob_rejected_qty")), flt(doc.get("process_loss_qty")))
	rework_units = flt(doc.get("ob_rework_qty"))
	total_non_pass = rejected_units + rework_units
	rate = flt((total_non_pass / for_qty) * 100.0, 2) if for_qty > 0 and total_non_pass > 0 else 0.0
	doc.ob_rejection_rate_pct = rate

	limit = flt(settings.max_rejection_percentage)
	if limit > 0 and rate > limit:
		frappe.msgprint(
			_("Rejection rate ({0}%) on {1} exceeds approved limit ({2}%). Supervisor will be notified.").format(
				bold(rate), bold(doc.operation), bold(limit)
			),
			title=_("Excess Rejection Warning"),
			indicator="orange",
			alert=True,
		)
