app_name = "ob_kitchen"
app_title = "OB Kitchen"
app_publisher = "vishnu"
app_description = "Kitchenware Trading & Manufacturing"
app_email = "vishnuelango23@gmail.com"
app_license = "mit"

required_apps = ["frappe", "erpnext"]

add_to_apps_screen = [
	{
		"name": "ob_kitchen",
		"logo": "/assets/ob_kitchen/images/logo.svg",
		"title": "OB Kitchen",
		"route": "/desk/ob-kitchen",
	}
]

after_install = "ob_kitchen.setup.ensure_custom_fields"
after_migrate = "ob_kitchen.setup.ensure_custom_fields"
boot_session = "ob_kitchen.setup.boot_session"

doc_events = {
	"Item": {
		"validate": "ob_kitchen.overrides.item.validate_item",
	},
	"BOM": {
		"validate": "ob_kitchen.overrides.bom.validate_bom",
	},
	"Work Order": {
		"validate": "ob_kitchen.overrides.work_order.validate_work_order",
	},
	"Job Card": {
		"validate": "ob_kitchen.overrides.job_card.validate_job_card",
		"on_submit": "ob_kitchen.overrides.job_card.on_submit_job_card",
	},
	"Stock Entry": {
		"validate": "ob_kitchen.overrides.stock_entry.validate_stock_entry",
		"on_submit": "ob_kitchen.overrides.stock_entry.on_submit_stock_entry",
	},
	"Purchase Receipt": {
		"validate": "ob_kitchen.overrides.purchase_receipt.validate_purchase_receipt",
	},
	"Delivery Note": {
		"validate": "ob_kitchen.overrides.delivery_note.validate_delivery_note",
	},
	"Sales Invoice": {
		"validate": "ob_kitchen.overrides.delivery_note.validate_sales_invoice",
	},
}
