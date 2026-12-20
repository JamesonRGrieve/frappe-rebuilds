# SPDX-License-Identifier: AGPL-3.0-or-later
from . import __version__ as _version

app_name = "rebuilds"
app_title = "Rebuilds"
app_publisher = "Zephyrex Technologies Limited"
app_description = "Rebuild jobs for Frappe/ERPNext: request form, instant reply, stage workflow, rebuilder payable, invoice and payment link"
app_email = "info@zephyrex.ca"
app_license = "AGPL-3.0-or-later"
app_version: str = _version

# bench reads the assignment as text and needs `required_apps = [`, so the type is declared on its own line.
required_apps: list[str]
required_apps = ["frappe", "erpnext"]

# Developer-mode saves of a DocType write its fields into the controller's TYPE_CHECKING block.
export_python_type_annotations = True

# The links from Warranty Claim and Timesheet Detail back to the job ship as fixtures, so every migrate converges
# them; they carry the app's module, which is what uninstall removes them by.
fixtures: list[dict[str, object]] = [{"dt": "Custom Field", "filters": [["module", "=", "Rebuilds"]]}]

after_install = "rebuilds.install.after_install"
after_migrate = "rebuilds.install.after_migrate"

doc_events: dict[str, dict[str, str]] = {
	"Payment Entry": {
		"on_submit": "rebuilds.billing.payment_entry_submitted",
	},
}

# work_evidence (job photos and videos) captures against a Rebuild Job when it is installed; inert otherwise.
we_capture_targets: list[dict[str, str]] = [
	{
		"doctype": "Rebuild Job",
		"customer_field": "customer",
		"email_field": "email",
		"title_field": "customer_name",
	}
]
