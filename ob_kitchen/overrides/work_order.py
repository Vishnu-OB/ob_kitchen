from ob_kitchen.overrides.utils import validate_not_traded_only_item


def validate_work_order(doc, method=None):
	"""Block creating a Work Order for items marked as Traded only."""
	validate_not_traded_only_item(doc.production_item, "Work Order")
