# SPDX-License-Identifier: AGPL-3.0-or-later
from . import __version__ as _version

app_name = "rebuilds"
app_title = "Rebuilds"
app_publisher = "Zephyrex Technologies Limited"
app_description = "Rebuild jobs for Frappe/ERPNext: request form, instant reply, stage workflow, rebuilder payable, invoice and payment link"
app_email = "jameson@zephyrex.ca"
app_license = "AGPL-3.0-or-later"
app_version = _version

required_apps = ["frappe", "erpnext"]

after_install = "rebuilds.install.after_install"
after_migrate = "rebuilds.install.after_migrate"

doc_events = {
	"Payment Entry": {
		"on_submit": "rebuilds.billing.payment_entry_submitted",
	},
}

# work_evidence (job photos and videos) captures against a Rebuild Job when it is installed; inert otherwise.
we_capture_targets = [
	{
		"doctype": "Rebuild Job",
		"customer_field": "customer",
		"email_field": "email",
		"title_field": "customer_name",
	}
]
