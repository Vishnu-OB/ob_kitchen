from datetime import timedelta

import frappe
from frappe.utils import add_days, flt, get_datetime, nowdate

from ob_kitchen.setup_masters import (
	resolve_site_company,
	setup_all_masters,
	wh,
)


def _ensure_batch(batch_id: str, item_code: str, source_batch: str | None = None, supplier: str | None = None):
	if frappe.db.exists("Batch", batch_id):
		return batch_id
	return (
		frappe.get_doc(
			{
				"doctype": "Batch",
				"batch_id": batch_id,
				"item": item_code,
				"manufacturing_date": nowdate(),
				"ob_source_batch_no": source_batch,
				"supplier": supplier,
			}
		)
		.insert(ignore_permissions=True)
		.name
	)


def _trading_and_quarantine_flow(company_name: str, abbr: str, today: str):
	from erpnext.buying.doctype.purchase_order.purchase_order import make_purchase_invoice, make_purchase_receipt
	from erpnext.stock.doctype.purchase_receipt.purchase_receipt import make_purchase_return

	po_trd = frappe.get_doc(
		{
			"doctype": "Purchase Order",
			"supplier": "Salem Kitchenware Traders",
			"company": company_name,
			"transaction_date": today,
			"schedule_date": add_days(today, 1),
			"items": [
				{"item_code": "TRD-VEG-PEELER", "qty": 120, "rate": 50.0, "warehouse": wh("Trading Goods", abbr)},
				{"item_code": "TRD-SPOON-SET", "qty": 80, "rate": 120.0, "warehouse": wh("Trading Goods", abbr)},
				{"item_code": "TRD-LUNCH-BOX", "qty": 60, "rate": 320.0, "warehouse": wh("Trading Goods", abbr)},
				{"item_code": "TRD-NONSTICK-TAWA", "qty": 50, "rate": 260.0, "warehouse": wh("Trading Goods", abbr)},
			],
		}
	).insert(ignore_permissions=True)
	po_trd.submit()

	pr_trd = make_purchase_receipt(po_trd.name)
	pr_trd.posting_date = today
	splits = {"TRD-VEG-PEELER": (115, 120, 5), "TRD-SPOON-SET": (76, 80, 4)}
	for row in pr_trd.items:
		row.warehouse = wh("Trading Goods", abbr)
		if row.item_code in splits:
			acc, rec, rej = splits[row.item_code]
			row.qty, row.received_qty, row.rejected_qty = acc, rec, rej
			row.rejected_warehouse = wh("Rejected Goods", abbr)
	pr_trd.insert(ignore_permissions=True)
	pr_trd.submit()

	# Return 2 rejected peelers, leaving 3 peelers + 4 spoon sets in Rejected Goods quarantine
	pr_ret = make_purchase_return(pr_trd.name)
	pr_ret.items = [r for r in pr_ret.items if r.item_code == "TRD-VEG-PEELER"]
	pr_ret.items[0].qty = -2
	pr_ret.items[0].received_qty = -2
	pr_ret.items[0].rejected_qty = 0
	pr_ret.items[0].warehouse = wh("Rejected Goods", abbr)
	pr_ret.insert(ignore_permissions=True)
	pr_ret.submit()

	pi_trd = make_purchase_invoice(po_trd.name)
	pi_trd.bill_no = f"BILL-TRD-{po_trd.name[-4:]}"
	pi_trd.bill_date = today
	for row in pi_trd.items:
		if row.item_code in splits:
			row.qty = splits[row.item_code][0]
	pi_trd.insert(ignore_permissions=True)
	pi_trd.submit()


def _raw_material_purchase_and_qc_flow(company_name: str, abbr: str, today: str) -> tuple[str, str]:
	from erpnext.buying.doctype.purchase_order.purchase_order import make_purchase_invoice, make_purchase_receipt

	ss_batch = _ensure_batch("SS304-DEMO-01", "RM-SS304-SHEET", supplier="Coimbatore Steel & Alloys")
	alu_batch = _ensure_batch("ALU-DEMO-01", "RM-ALU-CIRCLE", supplier="Coimbatore Steel & Alloys")
	ss_rej_batch = _ensure_batch("SS304-REJ-01", "RM-SS304-SHEET", supplier="Coimbatore Steel & Alloys")

	po_rm = frappe.get_doc(
		{
			"doctype": "Purchase Order",
			"supplier": "Coimbatore Steel & Alloys",
			"company": company_name,
			"transaction_date": today,
			"schedule_date": add_days(today, 1),
			"items": [
				{"item_code": "RM-SS304-SHEET", "qty": 500, "rate": 200.0, "warehouse": wh("Raw Materials", abbr)},
				{"item_code": "RM-ALU-CIRCLE", "qty": 200, "rate": 240.0, "warehouse": wh("Raw Materials", abbr)},
				{"item_code": "RM-POLISH-COMP", "qty": 25, "rate": 200.0, "warehouse": wh("Raw Materials", abbr)},
				{"item_code": "CMP-BAKELITE-HANDLE", "qty": 650, "rate": 20.0, "warehouse": wh("Raw Materials", abbr)},
				{"item_code": "CMP-RIVETS", "qty": 1400, "rate": 2.0, "warehouse": wh("Raw Materials", abbr)},
				{"item_code": "CMP-GLASS-LID", "qty": 60, "rate": 65.0, "warehouse": wh("Raw Materials", abbr)},
				{"item_code": "PKG-KADAI-BOX", "qty": 350, "rate": 15.0, "warehouse": wh("Packing Materials", abbr)},
				{"item_code": "PKG-BRAND-STICKER", "qty": 600, "rate": 3.0, "warehouse": wh("Packing Materials", abbr)},
			],
		}
	).insert(ignore_permissions=True)
	po_rm.submit()

	pr_rm = make_purchase_receipt(po_rm.name)
	pr_rm.posting_date = today
	for row in pr_rm.items:
		if row.item_code == "RM-SS304-SHEET":
			row.use_serial_batch_fields, row.batch_no = 1, ss_batch
		elif row.item_code == "RM-ALU-CIRCLE":
			row.use_serial_batch_fields, row.batch_no = 1, alu_batch
		elif row.item_code == "CMP-GLASS-LID":
			row.qty, row.received_qty, row.rejected_qty = 58, 60, 2
			row.rejected_warehouse = wh("Rejected Goods", abbr)
	pr_rm.insert(ignore_permissions=True)
	pr_rm.submit()

	expense_acc = frappe.db.get_value(
		"Account", {"company": company_name, "account_type": "Expenses Included In Valuation", "is_group": 0}, "name"
	) or frappe.db.get_value("Account", {"company": company_name, "root_type": "Expense", "is_group": 0}, "name")
	if expense_acc:
		lcv = frappe.get_doc(
			{
				"doctype": "Landed Cost Voucher",
				"company": company_name,
				"posting_date": today,
				"distribute_charges_based_on": "Distribute Manually",
				"purchase_receipts": [
					{
						"receipt_document_type": "Purchase Receipt",
						"receipt_document": pr_rm.name,
						"supplier": pr_rm.supplier,
						"grand_total": pr_rm.grand_total,
					}
				],
				"taxes": [{"expense_account": expense_acc, "description": "Steel sheet freight & handling", "amount": 1500.0}],
			}
		)
		lcv.get_items_from_purchase_receipts()
		for row in lcv.items:
			row.applicable_charges = 1500.0 if row.item_code == "RM-SS304-SHEET" else 0.0
		lcv.insert(ignore_permissions=True)
		lcv.submit()

	pi_rm = make_purchase_invoice(po_rm.name)
	pi_rm.bill_no = f"BILL-RM-{po_rm.name[-4:]}"
	pi_rm.bill_date = today
	for row in pi_rm.items:
		if row.item_code == "CMP-GLASS-LID":
			row.qty = 58
	pi_rm.insert(ignore_permissions=True)
	pi_rm.submit()

	# Quarantine 5 Kg rejected SS batch + Rejected incoming Quality Inspection
	se_rej = frappe.get_doc(
		{
			"doctype": "Stock Entry",
			"stock_entry_type": "Material Receipt",
			"company": company_name,
			"posting_date": today,
			"items": [
				{
					"item_code": "RM-SS304-SHEET",
					"qty": 5,
					"t_warehouse": wh("Rejected Goods", abbr),
					"basic_rate": 200.0,
					"use_serial_batch_fields": 1,
					"batch_no": ss_rej_batch,
				}
			],
		}
	).insert(ignore_permissions=True)
	se_rej.submit()

	qi = frappe.get_doc(
		{
			"doctype": "Quality Inspection",
			"company": company_name,
			"inspection_type": "Incoming",
			"reference_type": "Stock Entry",
			"reference_name": se_rej.name,
			"item_code": "RM-SS304-SHEET",
			"batch_no": ss_rej_batch,
			"sample_size": 5,
			"status": "Rejected",
			"inspected_by": "Administrator",
			"quality_inspection_template": "Kitchen Incoming Material QC",
			"manual_inspection": 1,
			"remarks": "Sheet gauge below 1.0mm tolerance",
			"readings": [{"specification": "Sheet Thickness (mm)", "numeric": 1, "min_value": 1.0, "max_value": 2.5, "reading_1": "0.75", "status": "Rejected"}],
		}
	).insert(ignore_permissions=True)
	qi.submit()

	return ss_batch, alu_batch


def _run_work_order_cycle(
	company_name: str,
	abbr: str,
	today: str,
	item_code: str,
	qty: float,
	tgt_wh_name: str,
	ss_batch: str,
	out_batch: str | None = None,
	op_specs: dict | None = None,
	stop_after_op: str | None = None,
	not_started_only: bool = False,
	mfg_meta: dict | None = None,
	day_offset: int = -1,
):
	from erpnext.manufacturing.doctype.work_order.work_order import make_stock_entry

	bom_no = frappe.db.get_value("BOM", {"item": item_code, "company": company_name, "is_default": 1, "docstatus": 1}, "name")
	wo = frappe.get_doc(
		{
			"doctype": "Work Order",
			"production_item": item_code,
			"stock_uom": frappe.db.get_value("Item", item_code, "stock_uom"),
			"bom_no": bom_no,
			"qty": qty,
			"company": company_name,
			"source_warehouse": wh("Raw Materials", abbr),
			"wip_warehouse": wh("Work In Progress (WIP)", abbr),
			"fg_warehouse": wh(tgt_wh_name, abbr),
			"scrap_warehouse": wh("Scrap", abbr),
		}
	)
	wo.set_work_order_operations()
	wo.insert(ignore_permissions=True)
	wo.submit()
	if not_started_only:
		return wo.name

	se_xfer = frappe.get_doc(make_stock_entry(wo.name, "Material Transfer for Manufacture", qty=qty))
	for row in se_xfer.items:
		row.s_warehouse = wh("Packing Materials", abbr) if row.item_code.startswith("PKG-") else wh("Raw Materials", abbr)
		if row.item_code == "RM-SS304-SHEET":
			row.use_serial_batch_fields, row.batch_no = 1, ss_batch
		row.t_warehouse = wh("Work In Progress (WIP)", abbr)
	se_xfer.insert(ignore_permissions=True)
	se_xfer.submit()

	op_specs = op_specs or {}
	cursor = get_datetime(f"{add_days(today, day_offset)} 08:00:00")
	for jc_name in frappe.get_all("Job Card", filters={"work_order": wo.name}, pluck="name", order_by="sequence_id asc"):
		jc = frappe.get_doc("Job Card", jc_name)
		spec = op_specs.get(jc.operation, {})
		completed = spec.get("completed", qty)
		dur_mins = int(spec.get("mins") or max(30, round(flt(jc.time_required) * 0.95)))
		end_dt = cursor + timedelta(minutes=dur_mins)
		jc.append(
			"time_logs",
			{
				"from_time": cursor.strftime("%Y-%m-%d %H:%M:%S"),
				"to_time": end_dt.strftime("%Y-%m-%d %H:%M:%S"),
				"time_in_mins": dur_mins,
				"completed_qty": completed,
			},
		)
		cursor = end_dt + timedelta(minutes=5)
		for field in ("ob_rejected_qty", "ob_rework_qty", "process_loss_qty", "ob_disposition", "ob_rejection_reason"):
			if spec.get(field) is not None:
				setattr(jc, field, spec[field])
		if out_batch:
			jc.ob_batch_no = out_batch
		jc.save(ignore_permissions=True)
		jc.submit()
		if stop_after_op and jc.operation == stop_after_op:
			return wo.name

	mfg_meta = mfg_meta or {}
	actual_fg = flt(mfg_meta.get("fg_qty", qty))
	loss_qty = flt(mfg_meta.get("process_loss_qty", 0))
	se_mfg = frappe.get_doc(make_stock_entry(wo.name, "Manufacture", qty=actual_fg if loss_qty == 0 else qty))
	se_mfg.fg_completed_qty = qty if loss_qty > 0 else actual_fg
	se_mfg.process_loss_qty = loss_qty
	if loss_qty == 0:
		se_mfg.process_loss_percentage = 0
	for field in ("ob_rejected_qty", "ob_rework_qty", "ob_scrap_weight_kg", "ob_disposition", "ob_rejection_reason"):
		if mfg_meta.get(field) is not None:
			setattr(se_mfg, field, mfg_meta[field])
	for row in se_mfg.items:
		if row.s_warehouse and not row.t_warehouse and row.item_code == "RM-SS304-SHEET":
			row.use_serial_batch_fields, row.batch_no = 1, ss_batch
		elif row.is_finished_item:
			row.qty = actual_fg
			row.transfer_qty = actual_fg
			row.t_warehouse = wh(tgt_wh_name, abbr)
			if out_batch:
				row.use_serial_batch_fields, row.batch_no = 1, out_batch
	se_mfg.insert(ignore_permissions=True)
	se_mfg.submit()
	return wo.name


def _subcontracting_and_inventory_movements(company_name: str, abbr: str, today: str, alu_batch: str, plate_batch: str):
	from erpnext.buying.doctype.purchase_order.purchase_order import make_subcontracting_order
	from erpnext.controllers.subcontracting_controller import make_rm_stock_entry
	from erpnext.subcontracting.doctype.subcontracting_order.subcontracting_order import make_subcontracting_receipt

	po_sub = frappe.get_doc(
		{
			"doctype": "Purchase Order",
			"supplier": "Erode Metal Finishers",
			"company": company_name,
			"is_subcontracted": 1,
			"supplier_warehouse": wh("Subcontracting Warehouse", abbr),
			"transaction_date": today,
			"schedule_date": add_days(today, 3),
			"items": [
				{
					"item_code": "SRV-ANODIZING-JOB",
					"qty": 60,
					"rate": 60.0,
					"fg_item": "FG-ALU-TAWA-SUB",
					"fg_item_qty": 60,
					"warehouse": wh("Finished Goods", abbr),
				}
			],
		}
	).insert(ignore_permissions=True)
	po_sub.submit()

	sco = make_subcontracting_order(po_sub.name)
	sco.supplier_warehouse = wh("Subcontracting Warehouse", abbr)
	sco.insert(ignore_permissions=True)
	sco.submit()

	se_sub = frappe.get_doc(make_rm_stock_entry(sco.name))
	for row in se_sub.items:
		row.s_warehouse = wh("Packing Materials", abbr) if row.item_code.startswith("PKG-") else wh("Raw Materials", abbr)
		row.t_warehouse = wh("Subcontracting Warehouse", abbr)
		if row.item_code == "RM-ALU-CIRCLE":
			row.use_serial_batch_fields, row.batch_no = 1, alu_batch
	se_sub.insert(ignore_permissions=True)
	se_sub.submit()

	# Partial receipt (40/60) leaves 20 Pending on Subcontracting Order KPI and Report
	scr = make_subcontracting_receipt(sco.name)
	scr.posting_date = today
	scr.items[0].qty = 40
	scr.items[0].received_qty = 40
	scr.items[0].warehouse = wh("Finished Goods", abbr)
	for s_row in scr.get("supplied_items") or []:
		if s_row.rm_item_code == "RM-ALU-CIRCLE":
			s_row.use_serial_batch_fields, s_row.batch_no = 1, alu_batch
	scr.insert(ignore_permissions=True)
	scr.submit()

	# Trimming scrap recovery (Kg) and Dispatch staging transfer
	frappe.get_doc(
		{
			"doctype": "Stock Entry",
			"stock_entry_type": "Material Receipt",
			"company": company_name,
			"posting_date": today,
			"ob_scrap_weight_kg": 14.5,
			"ob_disposition": "Scrap (Kg)",
			"ob_rejection_reason": "Cutting / Blank Defect",
			"items": [{"item_code": "SCRAP-SS", "qty": 14.5, "t_warehouse": wh("Scrap", abbr), "basic_rate": 45.0}],
		}
	).insert(ignore_permissions=True).submit()

	frappe.get_doc(
		{
			"doctype": "Stock Entry",
			"stock_entry_type": "Material Transfer",
			"company": company_name,
			"posting_date": today,
			"items": [
				{
					"item_code": "FG-SS-PLATE",
					"qty": 10,
					"s_warehouse": wh("Finished Goods", abbr),
					"t_warehouse": wh("Dispatch", abbr),
					"use_serial_batch_fields": 1,
					"batch_no": plate_batch,
				}
			],
		}
	).insert(ignore_permissions=True).submit()


def _sales_and_payment_flow(company_name: str, abbr: str, today: str, batches: dict[str, str]):
	from erpnext.accounts.doctype.payment_entry.payment_entry import get_payment_entry
	from erpnext.selling.doctype.sales_order.sales_order import make_delivery_note, make_sales_invoice

	orders = [
		(
			"Madurai Wholesale Agencies",
			"Wholesale Price List",
			[
				{"item_code": "FG-SS-KADAI-2L", "qty": 30, "warehouse": wh("Finished Goods", abbr)},
				{"item_code": "FG-SS-PLATE", "qty": 40, "warehouse": wh("Finished Goods", abbr)},
				{"item_code": "TRD-VEG-PEELER", "qty": 35, "warehouse": wh("Trading Goods", abbr)},
				{"item_code": "TRD-SPOON-SET", "qty": 25, "warehouse": wh("Trading Goods", abbr)},
			],
			True,
		),
		(
			"Chennai Retail Mart",
			"Retail Price List",
			[
				{"item_code": "COMBO-KITCHEN-STARTER", "qty": 10, "warehouse": wh("Finished Goods", abbr)},
				{"item_code": "FG-SPICE-BOX", "qty": 15, "warehouse": wh("Finished Goods", abbr)},
				{"item_code": "FG-SS-STRAINER", "qty": 20, "warehouse": wh("Finished Goods", abbr)},
				{"item_code": "TRD-LUNCH-BOX", "qty": 15, "warehouse": wh("Trading Goods", abbr)},
				{"item_code": "TRD-NONSTICK-TAWA", "qty": 12, "warehouse": wh("Trading Goods", abbr)},
			],
			False,
		),
		(
			"Trichy Kitchen Dealers",
			"Dealer Price List",
			[
				{"item_code": "FG-ALU-TAWA-SUB", "qty": 12, "warehouse": wh("Finished Goods", abbr)},
				{"item_code": "FG-SS-KADAI-2L", "qty": 10, "warehouse": wh("Finished Goods", abbr)},
				{"item_code": "TRD-VEG-PEELER", "qty": 15, "warehouse": wh("Trading Goods", abbr)},
			],
			False,
		),
	]

	for customer, pl, items, take_partial_payment in orders:
		so = frappe.get_doc(
			{
				"doctype": "Sales Order",
				"customer": customer,
				"company": company_name,
				"transaction_date": today,
				"delivery_date": add_days(today, 2),
				"selling_price_list": pl,
				"items": items,
			}
		).insert(ignore_permissions=True)
		so.submit()

		dn = make_delivery_note(so.name)
		for row in dn.items:
			if row.item_code in batches:
				row.use_serial_batch_fields, row.batch_no = 1, batches[row.item_code]
		for row in dn.get("packed_items") or []:
			row.warehouse = wh("Trading Goods", abbr) if row.item_code.startswith("TRD-") else wh("Finished Goods", abbr)
			if row.item_code in batches:
				row.use_serial_batch_fields, row.batch_no = 1, batches[row.item_code]
		dn.insert(ignore_permissions=True)
		dn.submit()

		si = make_sales_invoice(so.name)
		si.insert(ignore_permissions=True)
		si.submit()

		if take_partial_payment and flt(si.outstanding_amount) > 0:
			pe = get_payment_entry("Sales Invoice", si.name, party_amount=round(flt(si.outstanding_amount) * 0.6, 2))
			pe.reference_no = f"NEFT-{si.name[-4:]}"
			pe.reference_date = today
			pe.insert(ignore_permissions=True)
			pe.submit()


def run_demo_workflow(company_name: str | None = None, abbr: str | None = None):
	"""Run end-to-end multi-category Trading, Subcontracting, Manufacturing, QC, and Sales flows."""
	if not company_name:
		company_name, resolved_abbr = resolve_site_company()
		abbr = abbr or resolved_abbr
	else:
		abbr = abbr or frappe.db.get_value("Company", company_name, "abbr") or "OBK"

	if frappe.db.exists("Sales Invoice", {"company": company_name, "docstatus": 1}):
		return

	today = nowdate()
	_trading_and_quarantine_flow(company_name, abbr, today)
	ss_batch, alu_batch = _raw_material_purchase_and_qc_flow(company_name, abbr, today)

	sf_batch = _ensure_batch("SF-BODY-DEMO-01", "SF-KADAI-BODY-2L", source_batch=ss_batch)
	kadai_batch = _ensure_batch("KADAI2L-DEMO-01", "FG-SS-KADAI-2L", source_batch=ss_batch)
	plate_batch = _ensure_batch("PLATE-DEMO-01", "FG-SS-PLATE", source_batch=ss_batch)
	spice_batch = _ensure_batch("SPICE-DEMO-01", "FG-SPICE-BOX", source_batch=ss_batch)
	strainer_batch = _ensure_batch("STRAIN-DEMO-01", "FG-SS-STRAINER", source_batch=ss_batch)

	_run_work_order_cycle(company_name, abbr, today, "SF-KADAI-BODY-2L", 40, "Semi-Finished Goods", ss_batch, sf_batch, day_offset=-7)
	_run_work_order_cycle(
		company_name, abbr, today, "FG-SS-KADAI-2L", 100, "Finished Goods", ss_batch, kadai_batch,
		op_specs={
			"Polishing": {"completed": 98, "ob_rework_qty": 2, "ob_disposition": "Rework", "ob_rejection_reason": "Surface Scratch / Dent"},
			"Assembly": {"completed": 98},
			"Cleaning": {"completed": 98},
			"Quality Check": {"completed": 95, "ob_rejected_qty": 3, "process_loss_qty": 3, "ob_disposition": "Process Loss", "ob_rejection_reason": "Polishing Defect"},
			"Packing": {"completed": 95},
		},
		mfg_meta={"fg_qty": 95, "process_loss_qty": 3, "ob_rejected_qty": 3, "ob_disposition": "Process Loss", "ob_rejection_reason": "Polishing Defect"},
		day_offset=-6,
	)
	_run_work_order_cycle(
		company_name, abbr, today, "FG-SS-PLATE", 120, "Finished Goods", ss_batch, plate_batch,
		op_specs={
			"Trimming": {"completed": 118, "ob_rejected_qty": 2, "process_loss_qty": 2, "ob_disposition": "Process Loss", "ob_rejection_reason": "Trimming / Edge Defect"},
			"Polishing": {"completed": 118},
			"Cleaning": {"completed": 118},
			"Quality Check": {"completed": 118},
			"Packing": {"completed": 118},
		},
		mfg_meta={"fg_qty": 118, "process_loss_qty": 2, "ob_rejected_qty": 2, "ob_disposition": "Process Loss", "ob_rejection_reason": "Trimming / Edge Defect"},
		day_offset=-5,
	)
	_run_work_order_cycle(
		company_name, abbr, today, "FG-SPICE-BOX", 50, "Finished Goods", ss_batch, spice_batch,
		op_specs={
			"Quality Check": {"completed": 48, "ob_rejected_qty": 2, "process_loss_qty": 2, "ob_disposition": "Process Loss", "ob_rejection_reason": "Leakage / Lid Fit Defect"},
			"Packing": {"completed": 48},
		},
		mfg_meta={"fg_qty": 48, "process_loss_qty": 2, "ob_rejected_qty": 2, "ob_disposition": "Process Loss", "ob_rejection_reason": "Leakage / Lid Fit Defect"},
		day_offset=-4,
	)
	_run_work_order_cycle(
		company_name, abbr, today, "FG-SS-STRAINER", 80, "Finished Goods", ss_batch, strainer_batch,
		op_specs={
			"Polishing": {"completed": 78, "ob_rework_qty": 2, "ob_disposition": "Rework", "ob_rejection_reason": "Polishing Defect"},
			"Assembly": {"completed": 78},
			"Quality Check": {"completed": 78},
			"Packing": {"completed": 78},
		},
		mfg_meta={"fg_qty": 78, "process_loss_qty": 2, "ob_rejected_qty": 2, "ob_disposition": "Process Loss", "ob_rejection_reason": "Polishing Defect"},
		day_offset=-3,
	)
	# Keep 2 active open Work Orders (In Process + Not Started) for KPIs & WIP charts
	_run_work_order_cycle(
		company_name, abbr, today, "FG-SS-KADAI-3L", 60, "Finished Goods", ss_batch,
		op_specs={"Trimming": {"completed": 58, "ob_rejected_qty": 2, "process_loss_qty": 2, "ob_disposition": "Process Loss", "ob_rejection_reason": "Cutting / Blank Defect"}},
		stop_after_op="Trimming",
		day_offset=-2,
	)
	_run_work_order_cycle(company_name, abbr, today, "FG-SPICE-BOX", 30, "Finished Goods", ss_batch, not_started_only=True, day_offset=-1)

	_subcontracting_and_inventory_movements(company_name, abbr, today, alu_batch, plate_batch)
	_sales_and_payment_flow(
		company_name,
		abbr,
		today,
		{
			"FG-SS-KADAI-2L": kadai_batch,
			"FG-SS-PLATE": plate_batch,
			"FG-SPICE-BOX": spice_batch,
			"FG-SS-STRAINER": strainer_batch,
		},
	)
	frappe.db.commit()


def setup_all():
	company_name, abbr = resolve_site_company()
	setup_all_masters(company_name, abbr)
	run_demo_workflow(company_name, abbr)
