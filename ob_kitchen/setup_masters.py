import frappe
from frappe.utils import flt

COMPANY = "OB Kitchen"
ABBR = "OBK"
CURRENCY = "INR"
COUNTRY = "India"
FISCAL_YEAR = "2026-2027"
FY_START = "2026-04-01"
FY_END = "2027-03-31"


def gstin_with_check_digit(prefix_14: str) -> str:
	chars = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
	total = 0
	for i, ch in enumerate(prefix_14):
		prod = chars.index(ch) * (2 if i % 2 else 1)
		total += (prod // 36) + (prod % 36)
	return prefix_14 + chars[(36 - (total % 36)) % 36]


COMPANY_GSTIN = gstin_with_check_digit("33AABCK5678G1Z")


def wh(name: str, abbr: str = ABBR) -> str:
	return f"{name} - {abbr}"


def resolve_site_company() -> tuple[str, str]:
	"""Return active site default Company and abbr, or fallback to OB Kitchen defaults."""
	company = frappe.defaults.get_global_default("company") or frappe.db.get_value(
		"Company", {}, "name", order_by="creation asc"
	)
	if company:
		abbr = frappe.db.get_value("Company", company, "abbr") or ABBR
		return company, abbr
	return COMPANY, ABBR


def get_or_create(doctype: str, filters: dict, values: dict, submit: bool = False):
	existing = frappe.db.get_value(doctype, filters, "name")
	if existing:
		return frappe.get_doc(doctype, existing)
	doc = frappe.get_doc({"doctype": doctype, **values})
	doc.insert(ignore_permissions=True)
	if submit and doc.docstatus == 0:
		doc.submit()
	return doc


def ensure_address(party_type: str, party_name: str, city: str, pincode: str, gstin: str):
	title = f"{party_name}-Billing"
	if frappe.db.exists("Address", title):
		return title
	vals = {
		"doctype": "Address",
		"address_title": party_name,
		"address_type": "Billing",
		"address_line1": f"Kitchenware Industrial Estate, {city}",
		"city": city,
		"state": "Tamil Nadu",
		"pincode": pincode,
		"country": COUNTRY,
		"is_primary_address": 1,
		"links": [{"link_doctype": party_type, "link_name": party_name}],
	}
	if frappe.db.has_column("Address", "gstin"):
		vals.update(
			{
				"gst_state": "Tamil Nadu",
				"gst_state_number": "33",
				"gstin": gstin,
				"gst_category": "Registered Regular",
			}
		)
	return frappe.get_doc(vals).insert(ignore_permissions=True).name


def setup_company_and_warehouses(company_name: str = COMPANY, abbr: str = ABBR):
	"""Complete initial ERPNext setup if needed and configure Company, UOMs, Warehouses, and Settings."""
	if not frappe.db.get_single_value("System Settings", "setup_complete"):
		from frappe.desk.page.setup_wizard.setup_wizard import setup_complete

		setup_complete(
			{
				"currency": CURRENCY,
				"country": COUNTRY,
				"timezone": "Asia/Kolkata",
				"language": "en",
				"company_name": company_name,
				"company_abbr": abbr,
				"fy_start_date": FY_START,
				"fy_end_date": FY_END,
				"chart_of_accounts": "India - Chart of Accounts",
				"full_name": "vishnu",
				"email": "vishnuelango23@gmail.com",
			}
		)
		frappe.db.commit()

	if not frappe.db.exists("Company", company_name):
		frappe.get_doc(
			{
				"doctype": "Company",
				"company_name": company_name,
				"abbr": abbr,
				"default_currency": CURRENCY,
				"country": COUNTRY,
				"chart_of_accounts": "India - Chart of Accounts",
			}
		).insert(ignore_permissions=True)

	company = frappe.get_doc("Company", company_name)
	if hasattr(company, "gstin") and not company.gstin:
		company.gstin = COMPANY_GSTIN
		company.gst_category = "Registered Regular"
		company.save(ignore_permissions=True)
	ensure_address("Company", company_name, "Coimbatore", "641001", COMPANY_GSTIN)
	frappe.db.set_default("company", company_name)

	if not frappe.db.exists("Fiscal Year", FISCAL_YEAR):
		frappe.get_doc(
			{
				"doctype": "Fiscal Year",
				"year": FISCAL_YEAR,
				"year_start_date": FY_START,
				"year_end_date": FY_END,
				"companies": [{"company": company_name}],
			}
		).insert(ignore_permissions=True)

	for uom_name, whole in (("Kg", 0), ("Nos", 1)):
		if not frappe.db.exists("UOM", uom_name):
			frappe.get_doc({"doctype": "UOM", "uom_name": uom_name, "must_be_whole_number": whole}).insert(
				ignore_permissions=True
			)
		else:
			frappe.db.set_value("UOM", uom_name, "must_be_whole_number", whole)

	parent_wh = wh("All Warehouses", abbr)
	warehouses = [
		("Raw Materials", "Raw Materials & Components", 0),
		("Packing Materials", "Packing Materials", 0),
		("Work In Progress (WIP)", "Work In Progress (WIP)", 0),
		("Semi-Finished Goods", "Semi-Finished Goods", 0),
		("Trading Goods", "Trading Goods", 0),
		("Finished Goods", "Finished Goods", 0),
		("Rejected Goods", "Rejected Goods", 1),
		("Scrap", "Scrap", 0),
		("Dispatch", "Dispatch", 0),
		("Subcontracting Warehouse", "Subcontracting", 0),
	]
	for wh_name, role, is_rejected in warehouses:
		wh_doc = get_or_create(
			"Warehouse",
			{"warehouse_name": wh_name, "company": company_name},
			{
				"warehouse_name": wh_name,
				"company": company_name,
				"parent_warehouse": parent_wh,
				"is_group": 0,
				"ob_warehouse_role": role,
				"is_rejected_warehouse": is_rejected,
			},
		)
		if wh_doc.ob_warehouse_role != role:
			wh_doc.db_set("ob_warehouse_role", role, update_modified=False)
		if int(wh_doc.is_rejected_warehouse or 0) != is_rejected:
			wh_doc.db_set("is_rejected_warehouse", is_rejected, update_modified=False)

	settings = frappe.get_single("OB Kitchen Settings")
	settings.default_company = company_name
	settings.max_rejection_percentage = 3.0
	settings.block_rejected_warehouse_release = 1
	settings.block_bom_for_traded_items = 1
	settings.enforce_qc_before_packing = 1
	settings.prevent_duplicate_scrap_and_loss = 1
	settings.notify_supervisor_on_excess_rejection = 1
	if frappe.db.exists("Role", "Manufacturing Manager"):
		settings.supervisor_role = "Manufacturing Manager"
	settings.supervisor_user = "Administrator"
	settings.save(ignore_permissions=True)

	stock_settings = frappe.get_single("Stock Settings")
	stock_settings.enable_serial_and_batch_no_for_item = 1
	stock_settings.use_serial_batch_fields = 1
	stock_settings.save(ignore_permissions=True)

	if frappe.db.exists("User", "Administrator") and frappe.db.exists("Workspace", "OB Kitchen"):
		frappe.db.set_value("User", "Administrator", "default_workspace", "OB Kitchen")
	frappe.db.commit()


def _ensure_hsn(code: str, description: str):
	if frappe.db.exists("DocType", "GST HSN Code") and not frappe.db.exists("GST HSN Code", code):
		frappe.get_doc({"doctype": "GST HSN Code", "hsn_code": code, "description": description}).insert(
			ignore_permissions=True
		)


def _set_item_price(item_code: str, price_list: str, rate: float):
	if not frappe.db.exists("Price List", price_list):
		return
	existing = frappe.db.get_value("Item Price", {"item_code": item_code, "price_list": price_list}, "name")
	if existing:
		frappe.db.set_value("Item Price", existing, "price_list_rate", rate)
		return
	frappe.get_doc(
		{
			"doctype": "Item Price",
			"item_code": item_code,
			"price_list": price_list,
			"price_list_rate": rate,
			"currency": CURRENCY,
		}
	).insert(ignore_permissions=True)


def setup_items_and_qc(company_name: str = COMPANY, abbr: str = ABBR):
	"""Create Item Groups, Item Attributes, QC Templates, Kitchenware Items, Price Lists, and Bundles."""
	for param in (
		"Material Grade",
		"Sheet Thickness (mm)",
		"Blank / Outer Dimensions (mm)",
		"Surface Damage / Dent",
		"Shape & Edge Trim",
		"Surface Finish",
		"Capacity (Litres)",
		"Handle Strength",
		"Leakage Check",
		"Box Qty & Label Check",
	):
		if not frappe.db.exists("Quality Inspection Parameter", param):
			frappe.get_doc({"doctype": "Quality Inspection Parameter", "parameter": param}).insert(
				ignore_permissions=True
			)

	templates = {
		"Kitchen Incoming Material QC": [
			{"specification": "Material Grade", "numeric": 0, "value": "SS 304"},
			{"specification": "Sheet Thickness (mm)", "numeric": 1, "min_value": 1.0, "max_value": 2.5},
			{"specification": "Surface Damage / Dent", "numeric": 0, "value": "None"},
		],
		"Kitchen In-Process QC": [
			{"specification": "Shape & Edge Trim", "numeric": 0, "value": "Smooth"},
			{"specification": "Surface Finish", "numeric": 0, "value": "Mirror Finish"},
		],
		"Kitchen Finished Goods QC": [
			{"specification": "Capacity (Litres)", "numeric": 1, "min_value": 1.9, "max_value": 2.1},
			{"specification": "Handle Strength", "numeric": 0, "value": "Pass"},
			{"specification": "Leakage Check", "numeric": 0, "value": "Pass"},
		],
		"Kitchen Packing & Dispatch QC": [
			{"specification": "Box Qty & Label Check", "numeric": 0, "value": "Verified"},
		],
	}
	for tpl_name, params in templates.items():
		get_or_create(
			"Quality Inspection Template",
			{"quality_inspection_template_name": tpl_name},
			{"quality_inspection_template_name": tpl_name, "item_quality_inspection_parameter": params},
		)

	for group in (
		"Raw Materials",
		"Components",
		"Packing Materials",
		"Semi-Finished Goods",
		"Finished Goods",
		"Trading Goods",
		"Scrap",
	):
		get_or_create(
			"Item Group",
			{"item_group_name": group},
			{"item_group_name": group, "parent_item_group": "All Item Groups", "is_group": 0},
		)

	attributes = {
		"Capacity": [("1 L", "1L"), ("2 L", "2L"), ("3 L", "3L")],
		"Material Grade": [("SS 304", "SS304"), ("SS 202", "SS202"), ("Aluminium", "ALU")],
		"Finish": [("Mirror", "MIR"), ("Matte", "MAT")],
		"Handle Type": [("Bakelite", "BAK"), ("Stainless Steel", "SS")],
		"Base Type": [("Induction", "IND"), ("Regular", "REG")],
	}
	for attr_name, vals in attributes.items():
		get_or_create(
			"Item Attribute",
			{"attribute_name": attr_name},
			{
				"attribute_name": attr_name,
				"item_attribute_values": [{"attribute_value": v, "abbr": a} for v, a in vals],
			},
		)

	for pl_name in ("Retail Price List", "Wholesale Price List", "Dealer Price List"):
		get_or_create(
			"Price List",
			{"price_list_name": pl_name},
			{"price_list_name": pl_name, "currency": CURRENCY, "selling": 1, "enabled": 1},
		)

	for code, desc in (
		("72193390", "Stainless steel cold-rolled sheets"),
		("76069290", "Aluminium circles and plates"),
		("73239390", "Table, kitchen or other household articles of stainless steel"),
		("82055190", "Household kitchen hand tools and peelers"),
		("39269099", "Bakelite handles and plastic accessories"),
		("73182300", "Stainless steel rivets"),
		("72042190", "Stainless steel scrap"),
		("48191010", "Corrugated packing cartons"),
		("48211090", "Printed brand stickers and labels"),
	):
		_ensure_hsn(code, desc)

	# code, name, group, uom, wh_name, hsn, rate, cat, src, grade, cap, dia, thick, finish, handle, base, stock_item, batched, qi_tpl, subc
	items = [
		("SRV-ANODIZING-JOB", "Hard Anodizing & Buffing Service", "Services", "Nos", "Subcontracting Warehouse", "73239390", 60.0, "Cookware", "Raw & Packing", "Not Applicable", 0, 0, 0, "Not Applicable", "Not Applicable", "Not Applicable", 0, 0, None, 0),
		("RM-SS304-SHEET", "SS 304 Sheet", "Raw Materials", "Kg", "Raw Materials", "72193390", 200.0, "Raw Material & Component", "Raw & Packing", "SS 304", 0, 0, 1.5, "Not Applicable", "Not Applicable", "Not Applicable", 1, 1, "Kitchen Incoming Material QC", 0),
		("RM-ALU-CIRCLE", "Aluminium Circle", "Raw Materials", "Kg", "Raw Materials", "76069290", 240.0, "Raw Material & Component", "Raw & Packing", "Aluminium", 0, 26, 2.5, "Not Applicable", "Not Applicable", "Not Applicable", 1, 1, "Kitchen Incoming Material QC", 0),
		("RM-POLISH-COMP", "Polishing Compound", "Raw Materials", "Kg", "Raw Materials", "72193390", 200.0, "Raw Material & Component", "Raw & Packing", "Not Applicable", 0, 0, 0, "Not Applicable", "Not Applicable", "Not Applicable", 1, 0, None, 0),
		("CMP-BAKELITE-HANDLE", "Bakelite Handle", "Components", "Nos", "Raw Materials", "39269099", 20.0, "Raw Material & Component", "Raw & Packing", "Bakelite", 0, 0, 0, "Not Applicable", "Bakelite", "Not Applicable", 1, 0, None, 0),
		("CMP-RIVETS", "SS Rivets", "Components", "Nos", "Raw Materials", "73182300", 2.0, "Raw Material & Component", "Raw & Packing", "SS 304", 0, 0, 0, "Not Applicable", "Not Applicable", "Not Applicable", 1, 0, None, 0),
		("CMP-GLASS-LID", "Tempered Glass Lid 22cm", "Components", "Nos", "Raw Materials", "73239390", 65.0, "Raw Material & Component", "Raw & Packing", "Tempered Glass", 0, 22, 4.0, "Not Applicable", "Bakelite", "Not Applicable", 1, 0, None, 0),
		("PKG-KADAI-BOX", "Kadai Packing Box", "Packing Materials", "Nos", "Packing Materials", "48191010", 15.0, "Packing Material", "Raw & Packing", "Not Applicable", 0, 0, 0, "Not Applicable", "Not Applicable", "Not Applicable", 1, 0, None, 0),
		("PKG-BRAND-STICKER", "Brand Sticker", "Packing Materials", "Nos", "Packing Materials", "48211090", 3.0, "Packing Material", "Raw & Packing", "Not Applicable", 0, 0, 0, "Not Applicable", "Not Applicable", "Not Applicable", 1, 0, None, 0),
		("SF-KADAI-BODY-2L", "Unpolished Kadai Body 2 L", "Semi-Finished Goods", "Nos", "Semi-Finished Goods", "73239390", 180.0, "Cookware", "Semi-Finished", "SS 304", 2.0, 22, 1.5, "Matte / Satin", "Not Applicable", "Regular Flat", 1, 1, "Kitchen In-Process QC", 0),
		("FG-SS-KADAI-2L", "SS Kadai 2 L", "Finished Goods", "Nos", "Finished Goods", "73239390", 290.0, "Cookware", "Manufactured", "SS 304", 2.0, 22, 1.5, "Mirror Finish", "Bakelite", "Induction Bottom", 1, 1, "Kitchen Finished Goods QC", 0),
		("FG-SS-KADAI-3L", "SS Kadai 3 L", "Finished Goods", "Nos", "Finished Goods", "73239390", 390.0, "Cookware", "Manufactured", "SS 304", 3.0, 26, 1.5, "Mirror Finish", "Bakelite", "Induction Bottom", 1, 1, "Kitchen Finished Goods QC", 0),
		("FG-ALU-TAWA-SUB", "Hard Anodized Tawa 26cm (Subcontracted)", "Finished Goods", "Nos", "Finished Goods", "73239390", 275.0, "Cookware", "Manufactured", "Aluminium", 0, 26, 3.0, "Anodized", "Bakelite", "Induction Bottom", 1, 0, "Kitchen Finished Goods QC", 1),
		("FG-SS-PLATE", "SS Plate", "Finished Goods", "Nos", "Finished Goods", "73239390", 85.0, "Utensils", "Manufactured", "SS 304", 0, 28, 1.0, "Mirror Finish", "Not Applicable", "Regular Flat", 1, 1, "Kitchen Finished Goods QC", 0),
		("FG-SPICE-BOX", "SS Spice Box 7-Cup", "Finished Goods", "Nos", "Finished Goods", "73239390", 260.0, "Storage", "Manufactured", "SS 304", 1.5, 20, 0.8, "Mirror Finish", "Not Applicable", "Regular Flat", 1, 1, "Kitchen Finished Goods QC", 0),
		("FG-SS-STRAINER", "SS Mesh Oil Strainer & Skimmer", "Finished Goods", "Nos", "Finished Goods", "73239390", 95.0, "Accessories", "Manufactured", "SS 304", 0, 14, 1.0, "Mirror Finish", "Bakelite", "Not Applicable", 1, 1, "Kitchen Finished Goods QC", 0),
		("TRD-NONSTICK-TAWA", "Non-Stick Dosa Tawa 28cm", "Trading Goods", "Nos", "Trading Goods", "73239390", 260.0, "Cookware", "Traded", "Non-Stick Coated", 0, 28, 3.0, "Non-Stick", "Bakelite", "Induction Bottom", 1, 0, None, 0),
		("TRD-VEG-PEELER", "Vegetable Peeler", "Trading Goods", "Nos", "Trading Goods", "82055190", 50.0, "Accessories", "Traded", "SS 304", 0, 0, 0, "Not Applicable", "Food-Grade Plastic", "Not Applicable", 1, 0, None, 0),
		("TRD-SPOON-SET", "SS Spoon Set (6 Pcs)", "Trading Goods", "Nos", "Trading Goods", "73239390", 120.0, "Utensils", "Traded", "SS 202", 0, 0, 0, "Mirror Finish", "Stainless Steel", "Not Applicable", 1, 0, None, 0),
		("TRD-LUNCH-BOX", "Insulated Lunch Box 3-Tier", "Trading Goods", "Nos", "Trading Goods", "73239390", 320.0, "Storage", "Traded", "SS 304", 1.2, 14, 0.8, "Matte / Satin", "Silicone Cool-Touch", "Not Applicable", 1, 0, None, 0),
		("SCRAP-SS", "Stainless Steel Scrap", "Scrap", "Kg", "Scrap", "72042190", 45.0, "Scrap", "Scrap", "SS 304", 0, 0, 0, "Not Applicable", "Not Applicable", "Not Applicable", 1, 0, None, 0),
		("COMBO-KITCHEN-STARTER", "Kitchen Starter Combo (Kadai 2L + Peeler)", "Finished Goods", "Nos", "Finished Goods", "73239390", 0.0, "Cookware", "Both", "SS 304", 0, 0, 0, "Not Applicable", "Not Applicable", "Not Applicable", 0, 0, None, 0),
	]
	for (
		code, name, grp, uom, wh_name, hsn, rate, cat, src, grade,
		cap, dia, thick, finish, handle, base, stock_item, batched, qi_tpl, subc,
	) in items:
		vals = {
			"item_code": code,
			"item_name": name,
			"item_group": grp,
			"stock_uom": uom,
			"is_stock_item": stock_item,
			"is_sub_contracted_item": subc,
			"valuation_rate": rate,
			"has_batch_no": batched,
			"create_new_batch": batched,
			"batch_number_series": f"{code[:4].replace('-', '')}-.####" if batched else None,
			"ob_kitchen_category": cat,
			"ob_source_type": src,
			"ob_material_grade": grade,
			"ob_capacity_litres": cap,
			"ob_diameter_cm": dia,
			"ob_thickness_mm": thick,
			"ob_finish": finish,
			"ob_handle_type": handle,
			"ob_base_type": base,
			"quality_inspection_template": qi_tpl,
			"item_defaults": [{"company": company_name, "default_warehouse": wh(wh_name, abbr)}],
		}
		if frappe.db.exists("DocType", "GST HSN Code"):
			vals["gst_hsn_code"] = hsn
		item_doc = get_or_create("Item", {"item_code": code}, vals)
		if subc and not item_doc.is_sub_contracted_item:
			item_doc.db_set("is_sub_contracted_item", 1, update_modified=False)
		if not any(d.company == company_name for d in item_doc.item_defaults):
			item_doc.append("item_defaults", {"company": company_name, "default_warehouse": wh(wh_name, abbr)})
			item_doc.save(ignore_permissions=True)
		if grp in ("Raw Materials", "Components", "Packing Materials", "Trading Goods", "Services"):
			_set_item_price(code, "Standard Buying", rate)

	price_rows = {
		"FG-SS-KADAI-2L": (400.0, 360.0, 340.0),
		"FG-SS-KADAI-3L": (550.0, 500.0, 470.0),
		"FG-ALU-TAWA-SUB": (490.0, 440.0, 410.0),
		"FG-SS-PLATE": (150.0, 120.0, 110.0),
		"FG-SPICE-BOX": (420.0, 375.0, 350.0),
		"FG-SS-STRAINER": (180.0, 155.0, 145.0),
		"TRD-NONSTICK-TAWA": (450.0, 395.0, 370.0),
		"TRD-VEG-PEELER": (80.0, 65.0, 60.0),
		"TRD-SPOON-SET": (200.0, 170.0, 155.0),
		"TRD-LUNCH-BOX": (520.0, 460.0, 430.0),
		"COMBO-KITCHEN-STARTER": (460.0, 410.0, 385.0),
	}
	for code, (retail, wholesale, dealer) in price_rows.items():
		_set_item_price(code, "Retail Price List", retail)
		_set_item_price(code, "Wholesale Price List", wholesale)
		_set_item_price(code, "Dealer Price List", dealer)
		_set_item_price(code, "Standard Selling", retail)

	get_or_create(
		"Product Bundle",
		{"new_item_code": "COMBO-KITCHEN-STARTER"},
		{
			"new_item_code": "COMBO-KITCHEN-STARTER",
			"items": [
				{"item_code": "FG-SS-KADAI-2L", "qty": 1, "uom": "Nos"},
				{"item_code": "TRD-VEG-PEELER", "qty": 1, "uom": "Nos"},
			],
		},
	)
	frappe.db.commit()


def setup_workstations_and_boms(company_name: str = COMPANY, abbr: str = ABBR):
	"""Create Kitchen Workstations, Operations, Routings, and Section 5 BOMs."""
	workstations = [
		("Cutting Machine", 1, 120.0),
		("Hydraulic Press", 1, 180.0),
		("Trimming Machine", 1, 110.0),
		("Polishing Machine", 2, 130.0),
		("Assembly Station", 2, 90.0),
		("Cleaning Station", 2, 70.0),
		("QC Station", 2, 80.0),
		("Packing Station", 2, 75.0),
	]
	for ws_name, cap, rate in workstations:
		get_or_create(
			"Workstation",
			{"workstation_name": ws_name},
			{
				"workstation_name": ws_name,
				"production_capacity": cap,
				"hour_rate_electricity": rate * 0.25,
				"hour_rate_consumable": rate * 0.10,
				"hour_rate_rent": rate * 0.15,
				"hour_rate_labour": rate * 0.50,
				"hour_rate": rate,
			},
		)

	operations = [
		("Cutting", "Cutting Machine", None),
		("Forming", "Hydraulic Press", None),
		("Trimming", "Trimming Machine", None),
		("Polishing", "Polishing Machine", "Kitchen In-Process QC"),
		("Assembly", "Assembly Station", None),
		("Cleaning", "Cleaning Station", None),
		("Quality Check", "QC Station", "Kitchen Finished Goods QC"),
		("Packing", "Packing Station", "Kitchen Packing & Dispatch QC"),
	]
	for op_name, ws_name, qi_tpl in operations:
		get_or_create(
			"Operation",
			{"name": op_name},
			{"name": op_name, "workstation": ws_name, "quality_inspection_template": qi_tpl},
		)

	kadai_route = [
		("Cutting", "Cutting Machine", 3),
		("Forming", "Hydraulic Press", 4),
		("Trimming", "Trimming Machine", 2),
		("Polishing", "Polishing Machine", 5),
		("Assembly", "Assembly Station", 4),
		("Cleaning", "Cleaning Station", 2),
		("Quality Check", "QC Station", 2),
		("Packing", "Packing Station", 2),
	]
	plate_route = [
		("Cutting", "Cutting Machine", 2),
		("Forming", "Hydraulic Press", 3),
		("Trimming", "Trimming Machine", 2),
		("Polishing", "Polishing Machine", 3),
		("Cleaning", "Cleaning Station", 1),
		("Quality Check", "QC Station", 1),
		("Packing", "Packing Station", 1),
	]
	semi_route = [
		("Cutting", "Cutting Machine", 3),
		("Forming", "Hydraulic Press", 4),
		("Trimming", "Trimming Machine", 2),
	]
	storage_route = [
		("Cutting", "Cutting Machine", 3),
		("Forming", "Hydraulic Press", 4),
		("Polishing", "Polishing Machine", 4),
		("Quality Check", "QC Station", 2),
		("Packing", "Packing Station", 2),
	]
	accessories_route = [
		("Cutting", "Cutting Machine", 2),
		("Forming", "Hydraulic Press", 2),
		("Polishing", "Polishing Machine", 2),
		("Assembly", "Assembly Station", 2),
		("Quality Check", "QC Station", 1),
		("Packing", "Packing Station", 1),
	]
	for r_name, steps in (
		("Kitchen Kadai Route", kadai_route),
		("Kitchen Utensil Plate Route", plate_route),
		("Kitchen Semi-Finished Route", semi_route),
		("Kitchen Storage Route", storage_route),
		("Kitchen Accessories Route", accessories_route),
	):
		if not frappe.db.exists("Routing", r_name):
			frappe.get_doc(
				{
					"doctype": "Routing",
					"routing_name": r_name,
					"operations": [
						{"operation": op, "workstation": ws, "sequence_id": i, "time_in_mins": mins, "batch_size": 1}
						for i, (op, ws, mins) in enumerate(steps, start=1)
					],
				}
			).insert(ignore_permissions=True)

	boms = [
		{
			"item": "SF-KADAI-BODY-2L",
			"quantity": 1.0,
			"routing": "Kitchen Semi-Finished Route",
			"steps": semi_route,
			"items": [
				{"item_code": "RM-SS304-SHEET", "qty": 0.80, "uom": "Kg", "source_warehouse": wh("Raw Materials", abbr)},
			],
		},
		{
			"item": "FG-SS-KADAI-2L",
			"quantity": 1.0,
			"routing": "Kitchen Kadai Route",
			"steps": kadai_route,
			"items": [
				{"item_code": "RM-SS304-SHEET", "qty": 0.80, "uom": "Kg", "source_warehouse": wh("Raw Materials", abbr)},
				{"item_code": "CMP-BAKELITE-HANDLE", "qty": 2, "uom": "Nos", "source_warehouse": wh("Raw Materials", abbr)},
				{"item_code": "CMP-RIVETS", "qty": 4, "uom": "Nos", "source_warehouse": wh("Raw Materials", abbr)},
				{"item_code": "RM-POLISH-COMP", "qty": 0.02, "uom": "Kg", "source_warehouse": wh("Raw Materials", abbr)},
				{"item_code": "PKG-KADAI-BOX", "qty": 1, "uom": "Nos", "source_warehouse": wh("Packing Materials", abbr)},
				{"item_code": "PKG-BRAND-STICKER", "qty": 1, "uom": "Nos", "source_warehouse": wh("Packing Materials", abbr)},
			],
		},
		{
			"item": "FG-SS-KADAI-3L",
			"quantity": 1.0,
			"routing": "Kitchen Kadai Route",
			"steps": kadai_route,
			"items": [
				{"item_code": "RM-SS304-SHEET", "qty": 1.15, "uom": "Kg", "source_warehouse": wh("Raw Materials", abbr)},
				{"item_code": "CMP-BAKELITE-HANDLE", "qty": 2, "uom": "Nos", "source_warehouse": wh("Raw Materials", abbr)},
				{"item_code": "CMP-RIVETS", "qty": 4, "uom": "Nos", "source_warehouse": wh("Raw Materials", abbr)},
				{"item_code": "RM-POLISH-COMP", "qty": 0.03, "uom": "Kg", "source_warehouse": wh("Raw Materials", abbr)},
				{"item_code": "PKG-KADAI-BOX", "qty": 1, "uom": "Nos", "source_warehouse": wh("Packing Materials", abbr)},
				{"item_code": "PKG-BRAND-STICKER", "qty": 1, "uom": "Nos", "source_warehouse": wh("Packing Materials", abbr)},
			],
		},
		{
			"item": "FG-ALU-TAWA-SUB",
			"quantity": 1.0,
			"routing": None,
			"steps": [],
			"items": [
				{"item_code": "RM-ALU-CIRCLE", "qty": 0.65, "uom": "Kg", "source_warehouse": wh("Subcontracting Warehouse", abbr)},
				{"item_code": "CMP-BAKELITE-HANDLE", "qty": 1, "uom": "Nos", "source_warehouse": wh("Subcontracting Warehouse", abbr)},
				{"item_code": "CMP-RIVETS", "qty": 2, "uom": "Nos", "source_warehouse": wh("Subcontracting Warehouse", abbr)},
				{"item_code": "PKG-BRAND-STICKER", "qty": 1, "uom": "Nos", "source_warehouse": wh("Subcontracting Warehouse", abbr)},
			],
		},
		{
			"item": "FG-SS-PLATE",
			"quantity": 1.0,
			"routing": "Kitchen Utensil Plate Route",
			"steps": plate_route,
			"items": [
				{"item_code": "RM-SS304-SHEET", "qty": 0.30, "uom": "Kg", "source_warehouse": wh("Raw Materials", abbr)},
				{"item_code": "RM-POLISH-COMP", "qty": 0.01, "uom": "Kg", "source_warehouse": wh("Raw Materials", abbr)},
				{"item_code": "PKG-BRAND-STICKER", "qty": 1, "uom": "Nos", "source_warehouse": wh("Packing Materials", abbr)},
			],
		},
		{
			"item": "FG-SPICE-BOX",
			"quantity": 1.0,
			"routing": "Kitchen Storage Route",
			"steps": storage_route,
			"items": [
				{"item_code": "RM-SS304-SHEET", "qty": 0.55, "uom": "Kg", "source_warehouse": wh("Raw Materials", abbr)},
				{"item_code": "RM-POLISH-COMP", "qty": 0.02, "uom": "Kg", "source_warehouse": wh("Raw Materials", abbr)},
				{"item_code": "PKG-KADAI-BOX", "qty": 1, "uom": "Nos", "source_warehouse": wh("Packing Materials", abbr)},
				{"item_code": "PKG-BRAND-STICKER", "qty": 1, "uom": "Nos", "source_warehouse": wh("Packing Materials", abbr)},
			],
		},
		{
			"item": "FG-SS-STRAINER",
			"quantity": 1.0,
			"routing": "Kitchen Accessories Route",
			"steps": accessories_route,
			"items": [
				{"item_code": "RM-SS304-SHEET", "qty": 0.22, "uom": "Kg", "source_warehouse": wh("Raw Materials", abbr)},
				{"item_code": "CMP-BAKELITE-HANDLE", "qty": 1, "uom": "Nos", "source_warehouse": wh("Raw Materials", abbr)},
				{"item_code": "CMP-RIVETS", "qty": 2, "uom": "Nos", "source_warehouse": wh("Raw Materials", abbr)},
				{"item_code": "RM-POLISH-COMP", "qty": 0.01, "uom": "Kg", "source_warehouse": wh("Raw Materials", abbr)},
				{"item_code": "PKG-BRAND-STICKER", "qty": 1, "uom": "Nos", "source_warehouse": wh("Packing Materials", abbr)},
			],
		},
	]
	for spec in boms:
		if frappe.db.exists("BOM", {"item": spec["item"], "company": company_name, "is_default": 1, "docstatus": 1}):
			continue
		bom_data = {
			"doctype": "BOM",
			"item": spec["item"],
			"company": company_name,
			"quantity": spec["quantity"],
			"is_active": 1,
			"is_default": 1,
			"with_operations": 1 if spec["steps"] else 0,
			"transfer_material_against": "Work Order",
			"items": spec["items"],
		}
		if spec["steps"]:
			bom_data["routing"] = spec["routing"]
			bom_data["operations"] = [
				{"operation": op, "workstation": ws, "sequence_id": i, "time_in_mins": mins, "batch_size": 1}
				for i, (op, ws, mins) in enumerate(spec["steps"], start=1)
			]
		bom = frappe.get_doc(bom_data)
		bom.insert(ignore_permissions=True)
		bom.submit()

	frappe.db.commit()


def setup_parties():
	"""Create demo Suppliers and Customers for Trading, Subcontracting, Manufacturing, and Sales."""
	for supplier, prefix, city, pin in (
		("Coimbatore Steel & Alloys", "33AABCS4412M1Z", "Coimbatore", "641001"),
		("Salem Kitchenware Traders", "33AABCT8821N1Z", "Salem", "636001"),
		("Erode Metal Finishers", "33AABCE5519K1Z", "Erode", "638001"),
	):
		s_gstin = gstin_with_check_digit(prefix)
		vals = {
			"supplier_name": supplier,
			"supplier_group": "Raw Material" if frappe.db.exists("Supplier Group", "Raw Material") else "All Supplier Groups",
			"supplier_type": "Company",
			"country": COUNTRY,
			"default_currency": CURRENCY,
		}
		if frappe.db.has_column("Supplier", "gstin"):
			vals["gstin"] = s_gstin
			vals["gst_category"] = "Registered Regular"
		get_or_create("Supplier", {"supplier_name": supplier}, vals)
		ensure_address("Supplier", supplier, city, pin, s_gstin)

	for cust, city, pin, prefix, pl in (
		("Chennai Retail Mart", "Chennai", "600001", "33AABCC7721N1Z", "Retail Price List"),
		("Madurai Wholesale Agencies", "Madurai", "625001", "33AABCM9910P1Z", "Wholesale Price List"),
		("Trichy Kitchen Dealers", "Tiruchirappalli", "620001", "33AABCT1120Q1Z", "Dealer Price List"),
	):
		c_gstin = gstin_with_check_digit(prefix)
		vals = {
			"customer_name": cust,
			"customer_type": "Company",
			"customer_group": "Commercial" if frappe.db.exists("Customer Group", "Commercial") else "All Customer Groups",
			"territory": "India" if frappe.db.exists("Territory", "India") else "All Territories",
			"default_currency": CURRENCY,
			"default_price_list": pl,
		}
		if frappe.db.has_column("Customer", "gstin"):
			vals["gstin"] = c_gstin
			vals["gst_category"] = "Registered Regular"
		get_or_create("Customer", {"customer_name": cust}, vals)
		ensure_address("Customer", cust, city, pin, c_gstin)
	frappe.db.commit()


def setup_all_masters(company_name: str = COMPANY, abbr: str = ABBR):
	setup_company_and_warehouses(company_name, abbr)
	setup_items_and_qc(company_name, abbr)
	setup_workstations_and_boms(company_name, abbr)
	setup_parties()
