import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, flt, nowdate

from ob_kitchen.setup_masters import ABBR, COMPANY, setup_all_masters, wh


class TestOBKitchen(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		setup_all_masters()

	def tearDown(self):
		frappe.db.rollback()
		super().tearDown()

	def test_dock_sidebars_workspace_reports_and_custom_fields(self):
		self.assertTrue(frappe.db.exists("DocType", "OB Kitchen Settings"))
		self.assertTrue(frappe.db.exists("Workspace", "OB Kitchen"))
		self.assertTrue(frappe.db.exists("Dock", "ob_kitchen"))
		self.assertTrue(frappe.db.exists("Sidebar", "OB Kitchen"))

		dock_links = [row.link_to for row in frappe.get_doc("Dock", "ob_kitchen").items]
		self.assertEqual(
			dock_links,
			[
				"Kitchen Masters",
				"Kitchen Trading and Buying",
				"Kitchen Manufacturing",
				"Kitchen Quality and Stock",
				"Kitchen Sales and Accounts",
				"Kitchen Reports",
			],
		)

		masters_first = frappe.get_doc("Sidebar", "Kitchen Masters").items[0]
		self.assertEqual((masters_first.label, masters_first.link_type, masters_first.link_to), ("Home", "Workspace", "OB Kitchen"))

		from frappe.boot import get_bootinfo

		bootinfo = get_bootinfo()
		ws_owners = [
			name
			for name, entry in (bootinfo.get("module_sidebars") or {}).items()
			if entry.get("app") == "ob_kitchen" and "OB Kitchen" in (entry.get("workspaces") or [])
		]
		self.assertEqual(ws_owners, ["Kitchen Masters"])

		home_sidebar_items = {
			(row.link_type, row.link_to) for row in frappe.get_doc("Sidebar", "OB Kitchen").items if row.link_to
		}
		workspace = frappe.get_doc("Workspace", "OB Kitchen")
		for sc in workspace.shortcuts:
			self.assertIn(
				(sc.type, sc.link_to),
				home_sidebar_items,
				f"Workspace shortcut {sc.link_to} must be listed in OB Kitchen home sidebar so it never redirects to ERPNext.",
			)

		for cf in (
			"Item-ob_kitchen_category",
			"Item-ob_source_type",
			"Item-ob_material_grade",
			"Warehouse-ob_warehouse_role",
			"Work Order-ob_kitchen_category",
			"Job Card-ob_rejected_qty",
			"Job Card-ob_scrap_weight_kg",
			"Job Card-ob_disposition",
			"Stock Entry-ob_rejection_reason",
			"Batch-ob_source_batch_no",
		):
			self.assertTrue(frappe.db.exists("Custom Field", cf), cf)

		for nc in (
			"Trading Stock Value",
			"Finished Goods Stock Value",
			"Open Kitchen Work Orders",
			"Rejected Goods Qty",
			"Pending Subcontracting Orders",
			"Total Kitchen Sales Revenue",
		):
			self.assertTrue(frappe.db.exists("Number Card", nc), nc)

		for ch in (
			"Kitchen Stock by Warehouse Role Chart",
			"Kitchen Production Progress Chart",
			"Kitchen Rejection Summary Chart",
			"Kitchen Sales and Profit Chart",
		):
			self.assertTrue(frappe.db.exists("Dashboard Chart", ch), ch)

		for rpt in (
			"Kitchen Stock Summary",
			"Kitchen Production and Machine Utilisation",
			"Kitchen Quality Rejection and Subcontracting",
			"Kitchen Sales and Profitability",
		):
			self.assertTrue(frappe.db.exists("Report", rpt), rpt)

	def test_trading_item_blocked_from_bom_and_work_order(self):
		bom = frappe.get_doc(
			{
				"doctype": "BOM",
				"item": "TRD-VEG-PEELER",
				"company": COMPANY,
				"quantity": 1,
				"items": [{"item_code": "RM-SS304-SHEET", "qty": 0.1, "uom": "Kg"}],
			}
		)
		self.assertRaises(frappe.ValidationError, bom.insert, ignore_permissions=True)

		wo = frappe.get_doc(
			{
				"doctype": "Work Order",
				"production_item": "TRD-VEG-PEELER",
				"stock_uom": "Nos",
				"qty": 5,
				"company": COMPANY,
			}
		)
		self.assertRaises(frappe.ValidationError, wo.insert, ignore_permissions=True)

	def test_trading_purchase_split_return_and_landed_cost(self):
		from erpnext.buying.doctype.purchase_order.purchase_order import make_purchase_receipt
		from erpnext.stock.doctype.purchase_receipt.purchase_receipt import make_purchase_return

		today = nowdate()
		po = frappe.get_doc(
			{
				"doctype": "Purchase Order",
				"supplier": "Salem Kitchenware Traders",
				"company": COMPANY,
				"transaction_date": today,
				"schedule_date": add_days(today, 1),
				"items": [{"item_code": "TRD-VEG-PEELER", "qty": 100, "rate": 50.0, "warehouse": wh("Trading Goods")}],
			}
		).insert(ignore_permissions=True)
		po.submit()

		pr = make_purchase_receipt(po.name)
		pr.posting_date = today
		pr.items[0].qty = 98
		pr.items[0].received_qty = 100
		pr.items[0].rejected_qty = 2
		pr.items[0].warehouse = wh("Trading Goods")
		pr.items[0].rejected_warehouse = wh("Rejected Goods")
		pr.insert(ignore_permissions=True)
		pr.submit()

		self.assertEqual(
			flt(frappe.db.get_value("Bin", {"item_code": "TRD-VEG-PEELER", "warehouse": wh("Trading Goods")}, "actual_qty")),
			98.0,
		)
		self.assertEqual(
			flt(frappe.db.get_value("Bin", {"item_code": "TRD-VEG-PEELER", "warehouse": wh("Rejected Goods")}, "actual_qty")),
			2.0,
		)

		pr_ret = make_purchase_return(pr.name)
		pr_ret.items[0].qty = -2
		pr_ret.items[0].received_qty = -2
		pr_ret.items[0].rejected_qty = 0
		pr_ret.items[0].warehouse = wh("Rejected Goods")
		pr_ret.insert(ignore_permissions=True)
		pr_ret.submit()

		self.assertEqual(
			flt(frappe.db.get_value("Bin", {"item_code": "TRD-VEG-PEELER", "warehouse": wh("Rejected Goods")}, "actual_qty")),
			0.0,
		)

		# Landed Cost Voucher: 100 Kg @ 200 + 1500 charges = 215/Kg
		ss_batch = "TEST-SS-LCV-01"
		if not frappe.db.exists("Batch", ss_batch):
			frappe.get_doc({"doctype": "Batch", "batch_id": ss_batch, "item": "RM-SS304-SHEET"}).insert(ignore_permissions=True)
		pr_rm = frappe.get_doc(
			{
				"doctype": "Purchase Receipt",
				"supplier": "Coimbatore Steel & Alloys",
				"company": COMPANY,
				"posting_date": today,
				"items": [
					{
						"item_code": "RM-SS304-SHEET",
						"qty": 100,
						"rate": 200.0,
						"warehouse": wh("Raw Materials"),
						"use_serial_batch_fields": 1,
						"batch_no": ss_batch,
					}
				],
			}
		).insert(ignore_permissions=True)
		pr_rm.submit()

		exp_acc = frappe.db.get_value(
			"Account", {"company": COMPANY, "account_type": "Expenses Included In Valuation", "is_group": 0}, "name"
		) or frappe.db.get_value("Account", {"company": COMPANY, "root_type": "Expense", "is_group": 0}, "name")
		lcv = frappe.get_doc(
			{
				"doctype": "Landed Cost Voucher",
				"company": COMPANY,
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
				"taxes": [{"expense_account": exp_acc, "description": "Transport + Loading", "amount": 1500.0}],
			}
		)
		lcv.get_items_from_purchase_receipts()
		lcv.items[0].applicable_charges = 1500.0
		lcv.insert(ignore_permissions=True)
		lcv.submit()

		val_rate = flt(frappe.db.get_value("Bin", {"item_code": "RM-SS304-SHEET", "warehouse": wh("Raw Materials")}, "valuation_rate"), 2)
		self.assertEqual(val_rate, 215.0)

	def test_rejected_goods_quarantine_and_reinspection_release(self):
		batch_id = "TEST-REJ-KADAI-01"
		if not frappe.db.exists("Batch", batch_id):
			frappe.get_doc({"doctype": "Batch", "batch_id": batch_id, "item": "FG-SS-KADAI-2L"}).insert(ignore_permissions=True)

		se_in = frappe.get_doc(
			{
				"doctype": "Stock Entry",
				"stock_entry_type": "Material Receipt",
				"company": COMPANY,
				"posting_date": nowdate(),
				"items": [
					{
						"item_code": "FG-SS-KADAI-2L",
						"qty": 5,
						"t_warehouse": wh("Rejected Goods"),
						"basic_rate": 290,
						"use_serial_batch_fields": 1,
						"batch_no": batch_id,
					}
				],
			}
		).insert(ignore_permissions=True)
		se_in.submit()

		dn = frappe.get_doc(
			{
				"doctype": "Delivery Note",
				"customer": "Chennai Retail Mart",
				"company": COMPANY,
				"posting_date": nowdate(),
				"items": [
					{
						"item_code": "FG-SS-KADAI-2L",
						"qty": 1,
						"rate": 400,
						"warehouse": wh("Rejected Goods"),
						"use_serial_batch_fields": 1,
						"batch_no": batch_id,
					}
				],
			}
		)
		self.assertRaises(frappe.ValidationError, dn.insert, ignore_permissions=True)

		se_out = frappe.get_doc(
			{
				"doctype": "Stock Entry",
				"stock_entry_type": "Material Transfer",
				"company": COMPANY,
				"posting_date": nowdate(),
				"items": [
					{
						"item_code": "FG-SS-KADAI-2L",
						"qty": 5,
						"s_warehouse": wh("Rejected Goods"),
						"t_warehouse": wh("Finished Goods"),
						"use_serial_batch_fields": 1,
						"batch_no": batch_id,
					}
				],
			}
		)
		self.assertRaises(frappe.ValidationError, se_out.insert, ignore_permissions=True)

		qi = frappe.get_doc(
			{
				"doctype": "Quality Inspection",
				"company": COMPANY,
				"inspection_type": "In Process",
				"reference_type": "Stock Entry",
				"reference_name": se_in.name,
				"item_code": "FG-SS-KADAI-2L",
				"batch_no": batch_id,
				"sample_size": 5,
				"status": "Accepted",
				"inspected_by": "Administrator",
				"manual_inspection": 1,
				"readings": [{"specification": "Handle Strength", "numeric": 0, "reading_value": "Pass", "status": "Accepted"}],
			}
		).insert(ignore_permissions=True)
		qi.submit()

		se_out.insert(ignore_permissions=True)
		se_out.submit()
		self.assertEqual(
			flt(frappe.db.get_value("Bin", {"item_code": "FG-SS-KADAI-2L", "warehouse": wh("Finished Goods")}, "actual_qty")),
			5.0,
		)

	def test_manufacturing_97_of_100_no_double_count_and_combo_sales_and_reports(self):
		from erpnext.manufacturing.doctype.work_order.work_order import make_stock_entry
		from erpnext.selling.doctype.sales_order.sales_order import make_delivery_note, make_sales_invoice

		today = nowdate()
		ss_batch = "TEST-SS-MFG-01"
		if not frappe.db.exists("Batch", ss_batch):
			frappe.get_doc({"doctype": "Batch", "batch_id": ss_batch, "item": "RM-SS304-SHEET"}).insert(ignore_permissions=True)

		# Stock raw & packing & trading items
		se_seed = frappe.get_doc(
			{
				"doctype": "Stock Entry",
				"stock_entry_type": "Material Receipt",
				"company": COMPANY,
				"posting_date": today,
				"items": [
					{"item_code": "RM-SS304-SHEET", "qty": 100, "t_warehouse": wh("Raw Materials"), "basic_rate": 200, "use_serial_batch_fields": 1, "batch_no": ss_batch},
					{"item_code": "CMP-BAKELITE-HANDLE", "qty": 250, "t_warehouse": wh("Raw Materials"), "basic_rate": 20},
					{"item_code": "CMP-RIVETS", "qty": 500, "t_warehouse": wh("Raw Materials"), "basic_rate": 2},
					{"item_code": "RM-POLISH-COMP", "qty": 5, "t_warehouse": wh("Raw Materials"), "basic_rate": 200},
					{"item_code": "PKG-KADAI-BOX", "qty": 120, "t_warehouse": wh("Packing Materials"), "basic_rate": 15},
					{"item_code": "PKG-BRAND-STICKER", "qty": 120, "t_warehouse": wh("Packing Materials"), "basic_rate": 3},
					{"item_code": "TRD-VEG-PEELER", "qty": 20, "t_warehouse": wh("Trading Goods"), "basic_rate": 50},
				],
			}
		).insert(ignore_permissions=True)
		se_seed.submit()

		bom_no = frappe.db.get_value("BOM", {"item": "FG-SS-KADAI-2L", "is_default": 1, "docstatus": 1}, "name")
		wo = frappe.get_doc(
			{
				"doctype": "Work Order",
				"production_item": "FG-SS-KADAI-2L",
				"stock_uom": "Nos",
				"bom_no": bom_no,
				"qty": 100,
				"company": COMPANY,
				"source_warehouse": wh("Raw Materials"),
				"wip_warehouse": wh("Work In Progress (WIP)"),
				"fg_warehouse": wh("Finished Goods"),
				"scrap_warehouse": wh("Scrap"),
			}
		)
		wo.set_work_order_operations()
		wo.insert(ignore_permissions=True)
		wo.submit()

		se_xfer = frappe.get_doc(make_stock_entry(wo.name, "Material Transfer for Manufacture", qty=100))
		for row in se_xfer.items:
			row.s_warehouse = wh("Packing Materials") if row.item_code.startswith("PKG-") else wh("Raw Materials")
			if row.item_code == "RM-SS304-SHEET":
				row.use_serial_batch_fields = 1
				row.batch_no = ss_batch
			row.t_warehouse = wh("Work In Progress (WIP)")
		se_xfer.insert(ignore_permissions=True)
		se_xfer.submit()

		for jc_name in frappe.get_all("Job Card", filters={"work_order": wo.name}, pluck="name", order_by="sequence_id asc"):
			jc = frappe.get_doc("Job Card", jc_name)
			completed = 97 if jc.operation in ("Quality Check", "Packing") else 100
			jc.append("time_logs", {"from_time": f"{today} 08:00:00", "to_time": f"{today} 09:00:00", "time_in_mins": 60, "completed_qty": completed})
			if jc.operation == "Quality Check":
				# Verify double-counting Scrap + Process Loss is blocked
				frappe.db.savepoint("jc_double_count")
				jc.ob_rejected_qty = 3
				jc.ob_disposition = "Scrap (Kg)"
				jc.ob_rejection_reason = "Polishing Defect"
				jc.process_loss_qty = 3
				self.assertRaises(frappe.ValidationError, jc.save, ignore_permissions=True)
				frappe.db.rollback(save_point="jc_double_count")

				jc = frappe.get_doc("Job Card", jc_name)
				jc.append("time_logs", {"from_time": f"{today} 08:00:00", "to_time": f"{today} 09:00:00", "time_in_mins": 60, "completed_qty": completed})
				jc.ob_rejected_qty = 3
				jc.ob_disposition = "Process Loss"
				jc.ob_rejection_reason = "Polishing Defect"
				jc.process_loss_qty = 3
			jc.save(ignore_permissions=True)
			jc.submit()

		fg_batch = "TEST-FG-KADAI-01"
		if not frappe.db.exists("Batch", fg_batch):
			frappe.get_doc({"doctype": "Batch", "batch_id": fg_batch, "item": "FG-SS-KADAI-2L"}).insert(ignore_permissions=True)

		# Verify Manufacture Stock Entry cannot exceed QC approved 97
		se_over = frappe.get_doc(make_stock_entry(wo.name, "Manufacture", qty=100))
		for row in se_over.items:
			if row.s_warehouse and not row.t_warehouse and row.item_code == "RM-SS304-SHEET":
				row.use_serial_batch_fields = 1
				row.batch_no = ss_batch
			elif row.is_finished_item:
				row.use_serial_batch_fields = 1
				row.batch_no = fg_batch
				row.t_warehouse = wh("Finished Goods")
		self.assertRaises(frappe.ValidationError, se_over.insert, ignore_permissions=True)

		# Post 97 accepted + 3 process loss cleanly
		se_mfg = frappe.get_doc(make_stock_entry(wo.name, "Manufacture", qty=100))
		se_mfg.fg_completed_qty = 100
		se_mfg.process_loss_qty = 3
		se_mfg.ob_rejected_qty = 3
		se_mfg.ob_disposition = "Process Loss"
		se_mfg.ob_rejection_reason = "Polishing Defect"
		for row in se_mfg.items:
			if row.s_warehouse and not row.t_warehouse and row.item_code == "RM-SS304-SHEET":
				row.use_serial_batch_fields = 1
				row.batch_no = ss_batch
			elif row.is_finished_item:
				row.qty = 97
				row.transfer_qty = 97
				row.use_serial_batch_fields = 1
				row.batch_no = fg_batch
				row.t_warehouse = wh("Finished Goods")
		se_mfg.insert(ignore_permissions=True)
		se_mfg.submit()

		self.assertEqual(
			flt(frappe.db.get_value("Bin", {"item_code": "FG-SS-KADAI-2L", "warehouse": wh("Finished Goods")}, "actual_qty")),
			97.0,
		)
		self.assertEqual(frappe.db.get_value("Batch", fg_batch, "ob_source_batch_no"), ss_batch)

		# Combo Product Bundle + Trading + Manufacturing Sales with Wholesale pricing
		so = frappe.get_doc(
			{
				"doctype": "Sales Order",
				"customer": "Madurai Wholesale Agencies",
				"company": COMPANY,
				"transaction_date": today,
				"delivery_date": add_days(today, 2),
				"selling_price_list": "Wholesale Price List",
				"items": [
					{"item_code": "COMBO-KITCHEN-STARTER", "qty": 2, "warehouse": wh("Finished Goods")},
					{"item_code": "TRD-VEG-PEELER", "qty": 3, "warehouse": wh("Trading Goods")},
				],
			}
		).insert(ignore_permissions=True)
		self.assertEqual(flt(so.items[0].rate), 410.0)
		self.assertEqual(flt(so.items[1].rate), 65.0)
		so.submit()

		dn = make_delivery_note(so.name)
		for row in dn.packed_items:
			if row.item_code == "FG-SS-KADAI-2L":
				row.warehouse = wh("Finished Goods")
				row.use_serial_batch_fields = 1
				row.batch_no = fg_batch
			elif row.item_code == "TRD-VEG-PEELER":
				row.warehouse = wh("Trading Goods")
		dn.insert(ignore_permissions=True)
		dn.submit()

		# Verify combo deducted 2 Kadai (97 -> 95) and 2 + 3 Peelers (20 -> 15) without double deduction
		self.assertEqual(
			flt(frappe.db.get_value("Bin", {"item_code": "FG-SS-KADAI-2L", "warehouse": wh("Finished Goods")}, "actual_qty")),
			95.0,
		)
		self.assertEqual(
			flt(frappe.db.get_value("Bin", {"item_code": "TRD-VEG-PEELER", "warehouse": wh("Trading Goods")}, "actual_qty")),
			15.0,
		)

		si = make_sales_invoice(so.name)
		si.insert(ignore_permissions=True)
		si.submit()

		# Verify all 4 reports and custom Number Cards execute cleanly
		from ob_kitchen.ob_kitchen.report.kitchen_production_and_machine_utilisation.kitchen_production_and_machine_utilisation import (
			execute as exec_prod,
		)
		from ob_kitchen.ob_kitchen.report.kitchen_quality_rejection_and_subcontracting.kitchen_quality_rejection_and_subcontracting import (
			execute as exec_qc,
		)
		from ob_kitchen.ob_kitchen.report.kitchen_sales_and_profitability.kitchen_sales_and_profitability import (
			execute as exec_sales,
		)
		from ob_kitchen.ob_kitchen.report.kitchen_stock_summary.kitchen_stock_summary import (
			execute as exec_stock,
		)
		from ob_kitchen.overrides.utils import (
			get_finished_stock_value_card,
			get_rejected_stock_qty_card,
			get_trading_stock_value_card,
		)

		for fn in (exec_stock, exec_prod, exec_qc, exec_sales):
			cols, rows, *_ = fn({"company": COMPANY})
			self.assertTrue(len(cols) > 0)
			self.assertTrue(len(rows) > 0)

		self.assertGreater(get_trading_stock_value_card()["value"], 0)
		self.assertGreater(get_finished_stock_value_card()["value"], 0)
		self.assertEqual(get_rejected_stock_qty_card()["value"], 0.0)
