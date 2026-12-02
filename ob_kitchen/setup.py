import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

MODULE = "Ob Kitchen"

CATEGORY_OPTIONS = (
	"\nCookware\nUtensils\nStorage\nAccessories"
	"\nRaw Material & Component\nPacking Material\nScrap"
)

SOURCE_TYPE_OPTIONS = "\nManufactured\nTraded\nBoth\nRaw & Packing\nSemi-Finished\nScrap"

WAREHOUSE_ROLE_OPTIONS = (
	"\nRaw Materials & Components\nPacking Materials\nWork In Progress (WIP)"
	"\nSemi-Finished Goods\nTrading Goods\nFinished Goods"
	"\nRejected Goods\nScrap\nDispatch\nSubcontracting"
)

REJECTION_REASON_OPTIONS = (
	"\nSurface Scratch / Dent\nDimension / Shape Defect\nCutting / Blank Defect"
	"\nTrimming / Edge Defect\nPolishing Defect\nHandle / Rivet Assembly Defect"
	"\nLeakage / Lid Fit Defect\nMaterial / Sheet Defect\nPacking / Label Damage\nOther"
)

DISPOSITION_OPTIONS = "\nRework\nRejected Stock\nScrap (Kg)\nProcess Loss"

LOSS_DEPENDS_ON = (
	"eval:(flt(doc.ob_rejected_qty) > 0 || flt(doc.ob_rework_qty) > 0 "
	"|| flt(doc.process_loss_qty) > 0 || flt(doc.ob_scrap_weight_kg) > 0)"
)

CUSTOM_FIELDS = {
	"Item": [
		{
			"fieldname": "ob_kitchen_section",
			"fieldtype": "Section Break",
			"label": "Kitchenware Specifications",
			"insert_after": "description",
			"collapsible": 1,
			"module": MODULE,
		},
		{
			"fieldname": "ob_kitchen_category",
			"fieldtype": "Select",
			"label": "Product Category",
			"options": CATEGORY_OPTIONS,
			"in_standard_filter": 1,
			"insert_after": "ob_kitchen_section",
			"module": MODULE,
		},
		{
			"fieldname": "ob_source_type",
			"fieldtype": "Select",
			"label": "Business Source",
			"options": SOURCE_TYPE_OPTIONS,
			"in_standard_filter": 1,
			"insert_after": "ob_kitchen_category",
			"module": MODULE,
		},
		{
			"fieldname": "ob_material_grade",
			"fieldtype": "Select",
			"label": "Material Grade",
			"options": (
				"\nSS 304\nSS 202\nSS 430\nAluminium\nNon-Stick Coated"
				"\nBakelite\nTempered Glass\nFood-Grade Plastic\nSilicone / Wood\nNot Applicable"
			),
			"insert_after": "ob_source_type",
			"module": MODULE,
		},
		{
			"fieldname": "ob_finish",
			"fieldtype": "Select",
			"label": "Surface Finish",
			"options": "\nMirror Finish\nMatte / Satin\nHammered\nAnodized\nNon-Stick\nNot Applicable",
			"insert_after": "ob_material_grade",
			"module": MODULE,
		},
		{
			"fieldname": "ob_col_break_kitchen_item",
			"fieldtype": "Column Break",
			"insert_after": "ob_finish",
			"module": MODULE,
		},
		{
			"fieldname": "ob_capacity_litres",
			"fieldtype": "Float",
			"label": "Capacity (Litres)",
			"precision": "2",
			"non_negative": 1,
			"insert_after": "ob_col_break_kitchen_item",
			"module": MODULE,
		},
		{
			"fieldname": "ob_diameter_cm",
			"fieldtype": "Float",
			"label": "Diameter / Size (cm)",
			"precision": "2",
			"non_negative": 1,
			"insert_after": "ob_capacity_litres",
			"module": MODULE,
		},
		{
			"fieldname": "ob_thickness_mm",
			"fieldtype": "Float",
			"label": "Gauge / Thickness (mm)",
			"precision": "2",
			"non_negative": 1,
			"insert_after": "ob_diameter_cm",
			"module": MODULE,
		},
		{
			"fieldname": "ob_handle_type",
			"fieldtype": "Select",
			"label": "Handle Type",
			"options": "\nBakelite\nStainless Steel\nSilicone Cool-Touch\nFood-Grade Plastic\nRiveted Side Loop\nNot Applicable",
			"insert_after": "ob_thickness_mm",
			"module": MODULE,
		},
		{
			"fieldname": "ob_base_type",
			"fieldtype": "Select",
			"label": "Base Type",
			"options": "\nInduction Bottom\nRegular Flat\nHeavy Tri-Ply\nNot Applicable",
			"insert_after": "ob_handle_type",
			"module": MODULE,
		},
	],
	"Warehouse": [
		{
			"fieldname": "ob_kitchen_wh_section",
			"fieldtype": "Section Break",
			"label": "Kitchenware Warehouse Classification",
			"insert_after": "is_rejected_warehouse",
			"collapsible": 1,
			"module": MODULE,
		},
		{
			"fieldname": "ob_warehouse_role",
			"fieldtype": "Select",
			"label": "Kitchenware Warehouse Role",
			"options": WAREHOUSE_ROLE_OPTIONS,
			"in_standard_filter": 1,
			"insert_after": "ob_kitchen_wh_section",
			"module": MODULE,
		},
	],
	"Work Order": [
		{
			"fieldname": "ob_kitchen_category",
			"fieldtype": "Select",
			"label": "Product Category",
			"options": CATEGORY_OPTIONS,
			"fetch_from": "production_item.ob_kitchen_category",
			"read_only": 1,
			"insert_after": "production_item",
			"module": MODULE,
		},
	],
	"Batch": [
		{
			"fieldname": "ob_source_batch_no",
			"fieldtype": "Link",
			"label": "Source Material Batch",
			"options": "Batch",
			"insert_after": "parent_batch",
			"module": MODULE,
		},
		{
			"fieldname": "ob_supplier_batch_no",
			"fieldtype": "Data",
			"label": "Supplier Batch Reference",
			"insert_after": "supplier",
			"module": MODULE,
		},
	],
	"Job Card": [
		{
			"fieldname": "ob_batch_no",
			"fieldtype": "Link",
			"label": "Output / Material Batch",
			"options": "Batch",
			"insert_after": "quality_inspection",
			"module": MODULE,
		},
		{
			"fieldname": "ob_kitchen_qc_section",
			"fieldtype": "Section Break",
			"label": "Kitchenware Rejection, Rework & Scrap",
			"insert_after": "process_loss_qty",
			"module": MODULE,
		},
		{
			"fieldname": "ob_rejected_qty",
			"fieldtype": "Float",
			"label": "Rejected Qty",
			"default": "0",
			"non_negative": 1,
			"insert_after": "ob_kitchen_qc_section",
			"module": MODULE,
		},
		{
			"fieldname": "ob_rework_qty",
			"fieldtype": "Float",
			"label": "Rework Qty",
			"default": "0",
			"non_negative": 1,
			"insert_after": "ob_rejected_qty",
			"module": MODULE,
		},
		{
			"fieldname": "ob_scrap_weight_kg",
			"fieldtype": "Float",
			"label": "Scrap Weight (Kg)",
			"default": "0",
			"precision": "3",
			"non_negative": 1,
			"insert_after": "ob_rework_qty",
			"module": MODULE,
		},
		{
			"fieldname": "ob_col_break_jc_kitchen",
			"fieldtype": "Column Break",
			"insert_after": "ob_scrap_weight_kg",
			"module": MODULE,
		},
		{
			"fieldname": "ob_disposition",
			"fieldtype": "Select",
			"label": "Disposition",
			"options": DISPOSITION_OPTIONS,
			"mandatory_depends_on": LOSS_DEPENDS_ON,
			"insert_after": "ob_col_break_jc_kitchen",
			"module": MODULE,
		},
		{
			"fieldname": "ob_rejection_reason",
			"fieldtype": "Select",
			"label": "Rejection / Loss Reason",
			"options": REJECTION_REASON_OPTIONS,
			"mandatory_depends_on": LOSS_DEPENDS_ON,
			"insert_after": "ob_disposition",
			"module": MODULE,
		},
		{
			"fieldname": "ob_rejection_rate_pct",
			"fieldtype": "Percent",
			"label": "Rejection Rate %",
			"default": "0",
			"read_only": 1,
			"insert_after": "ob_rejection_reason",
			"module": MODULE,
		},
	],
	"Stock Entry": [
		{
			"fieldname": "ob_rejected_qty",
			"fieldtype": "Float",
			"label": "Rejected Qty",
			"default": "0",
			"non_negative": 1,
			"insert_after": "process_loss_qty",
			"module": MODULE,
		},
		{
			"fieldname": "ob_rework_qty",
			"fieldtype": "Float",
			"label": "Rework Qty",
			"default": "0",
			"non_negative": 1,
			"insert_after": "ob_rejected_qty",
			"module": MODULE,
		},
		{
			"fieldname": "ob_scrap_weight_kg",
			"fieldtype": "Float",
			"label": "Scrap Weight (Kg)",
			"default": "0",
			"precision": "3",
			"non_negative": 1,
			"insert_after": "ob_rework_qty",
			"module": MODULE,
		},
		{
			"fieldname": "ob_disposition",
			"fieldtype": "Select",
			"label": "Rejection / Scrap Disposition",
			"options": DISPOSITION_OPTIONS,
			"mandatory_depends_on": LOSS_DEPENDS_ON,
			"insert_after": "ob_scrap_weight_kg",
			"module": MODULE,
		},
		{
			"fieldname": "ob_rejection_reason",
			"fieldtype": "Select",
			"label": "Rejection / Loss Reason",
			"options": REJECTION_REASON_OPTIONS,
			"mandatory_depends_on": LOSS_DEPENDS_ON,
			"insert_after": "ob_disposition",
			"module": MODULE,
		},
		{
			"fieldname": "ob_rejection_rate_pct",
			"fieldtype": "Percent",
			"label": "Rejection Rate %",
			"default": "0",
			"read_only": 1,
			"insert_after": "ob_rejection_reason",
			"module": MODULE,
		},
	],
}


def ensure_custom_fields():
	"""Create or update OB Kitchen custom fields and initialize settings defaults."""
	create_custom_fields(CUSTOM_FIELDS, update=True)
	ensure_default_settings()


def ensure_default_settings():
	"""Initialize OB Kitchen Settings defaults once."""
	if not frappe.db.exists("DocType", "OB Kitchen Settings"):
		return
	settings = frappe.get_single("OB Kitchen Settings")
	defaults = {
		"max_rejection_percentage": 3.0,
		"block_rejected_warehouse_release": 1,
		"block_bom_for_traded_items": 1,
		"enforce_qc_before_packing": 1,
		"prevent_duplicate_scrap_and_loss": 1,
		"notify_supervisor_on_excess_rejection": 1,
	}
	changed = False
	for field, val in defaults.items():
		if settings.get(field) is None:
			settings.set(field, val)
			changed = True
	if not settings.supervisor_role and frappe.db.exists("Role", "Manufacturing Manager"):
		settings.supervisor_role = "Manufacturing Manager"
		changed = True
	if changed:
		settings.save(ignore_permissions=True)


def boot_session(bootinfo):
	"""Keep OB Kitchen Workspace owned by Kitchen Masters so opening Home stays in Kitchen Masters."""
	sidebars = getattr(bootinfo, "module_sidebars", None) or {}
	for name, entry in sidebars.items():
		if entry.get("app") == "ob_kitchen" and name != "Kitchen Masters":
			entry["workspaces"] = [ws for ws in (entry.get("workspaces") or []) if ws != "OB Kitchen"]
