from ob_kitchen.overrides.utils import validate_not_traded_only_item


def validate_bom(doc, method=None):
	"""Block creating a BOM for items marked as Traded only."""
	validate_not_traded_only_item(doc.item, "BOM")
