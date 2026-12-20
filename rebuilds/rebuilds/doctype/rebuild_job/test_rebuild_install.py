# SPDX-License-Identifier: AGPL-3.0-or-later
"""Install and migrate on the real test DB: everything the app sets up comes back if it is missing, is left alone
if it is there, and the links from Warranty Claim and Timesheet Detail carry the app's module."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

import frappe
from erpnext.tests.utils import ERPNextTestSuite
from rebuilds import install, stages

if TYPE_CHECKING:
	from frappe.core.doctype.docfield.docfield import DocField

# The DocTypes the app's fixtures link back to the job (fixtures/custom_field.json).
LINKED = ("Warranty Claim", "Timesheet Detail")


class TestRebuildInstall(ERPNextTestSuite):
	def test_install_restores_what_is_missing(self) -> None:
		frappe.delete_doc("Workflow", install.WORKFLOW, force=True, ignore_permissions=True)
		frappe.delete_doc(
			"Workflow Action Master", stages.ACTION_RECEIVE, force=True, ignore_permissions=True
		)
		frappe.delete_doc("Workflow State", stages.REQUESTED, force=True, ignore_permissions=True)
		frappe.delete_doc("Role", install.ROLE, force=True, ignore_permissions=True)
		install.after_install()
		self.assertTrue(frappe.db.exists("Role", install.ROLE))
		self.assertTrue(frappe.db.exists("Workflow State", stages.REQUESTED))
		self.assertTrue(frappe.db.exists("Workflow Action Master", stages.ACTION_RECEIVE))
		workflow = frappe.get_doc("Workflow", install.WORKFLOW)
		self.assertEqual(len(workflow.transitions), len(stages.TRANSITIONS))

	def test_migrate_leaves_the_sites_workflow_alone(self) -> None:
		frappe.db.set_value("Workflow", install.WORKFLOW, "send_email_alert", 1)
		install.after_migrate()
		self.assertEqual(frappe.db.get_value("Workflow", install.WORKFLOW, "send_email_alert"), 1)

	def test_warranty_and_labour_link_back_to_the_job(self) -> None:
		for doctype in LINKED:
			field: DocField = cast("DocField", frappe.get_meta(doctype).get_field("rebuild_job"))
			self.assertEqual((field.fieldtype, field.options), ("Link", install.JOB_DOCTYPE), doctype)
			self.assertEqual(
				frappe.db.get_value("Custom Field", f"{doctype}-rebuild_job", "module"),
				install.MODULE,
				doctype,
			)
