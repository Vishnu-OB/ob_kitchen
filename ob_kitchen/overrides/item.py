import frappe
from frappe import _, bold
from frappe.utils import flt


def validate_item(doc, method=None):
	"""Validate kitchenware dimensions and source/item-group consistency."""
	for field, label in (
		("ob_capacity_litres", _("Capacity (Litres)")),
		("ob_diameter_cm", _("Diameter / Size (cm)")),
		("ob_thickness_mm", _("Gauge / Thickness (mm)")),
	):
		if flt(doc.get(field)) < 0:
			frappe.throw(_("{0} cannot be negative.").format(label))

	if doc.item_group == "Trading Goods" and doc.get("ob_source_type") == "Manufactured":
		frappe.throw(
			_(
				"Item {0} belongs to Item Group {1} and cannot have Business Source set to Manufactured. "
				"Use Traded or Both."
			).format(bold(doc.item_code or doc.item_name), bold("Trading Goods"))
		)
