# SPDX-License-Identifier: AGPL-3.0-or-later
"""Install-time setup: the role and the native Workflow that carries a Rebuild Job through its stages.

The Workflow is created once from ``stages`` and then belongs to the site: an operator may add
conditions or tasks to it in the desk, and a migrate never overwrites it.

Warranty and labour use native DocTypes (Frappe Development Manager, 2026-12-09): a warranty on a rebuilt
unit is a Warranty Claim, and labour is a Timesheet (Activity Type = the operation, the Employee, hours and
the billing rate), which bills into the Sales Invoice natively. Each carries a ``rebuild_job`` link, shipped
as a fixture (``fixtures/custom_field.json``, Frappe App Testing Standard rule 6) tagged with the app's module,
so every migrate converges it and the uninstall removes it with the app.
"""

from __future__ import annotations

import frappe

from rebuilds import stages

ROLE = "Rebuilds Manager"
JOB_DOCTYPE = "Rebuild Job"
WORKFLOW = "Rebuild Job"
STATE_FIELD = "status"
MODULE = "Rebuilds"


def after_install() -> None:
	ensure()


def after_migrate() -> None:
	ensure()


def ensure() -> None:
	ensure_role()
	for state in stages.STATES:
		ensure_state(state)
	for action in stages.ACTIONS:
		ensure_action(action)
	ensure_workflow()


def ensure_role() -> None:
	if not frappe.db.exists("Role", ROLE):
		frappe.get_doc({"doctype": "Role", "role_name": ROLE, "desk_access": 1}).insert(
			ignore_permissions=True
		)


def ensure_state(state: str) -> None:
	if not frappe.db.exists("Workflow State", state):
		frappe.get_doc(
			{"doctype": "Workflow State", "workflow_state_name": state, "style": stages.STYLES[state]}
		).insert(ignore_permissions=True)


def ensure_action(action: str) -> None:
	if not frappe.db.exists("Workflow Action Master", action):
		frappe.get_doc({"doctype": "Workflow Action Master", "workflow_action_name": action}).insert(
			ignore_permissions=True
		)


def ensure_workflow() -> None:
	if frappe.db.exists("Workflow", WORKFLOW):
		return
	frappe.get_doc(
		{
			"doctype": "Workflow",
			"workflow_name": WORKFLOW,
			"document_type": JOB_DOCTYPE,
			"workflow_state_field": STATE_FIELD,
			"is_active": 1,
			"send_email_alert": 0,
			"states": [{"state": state, "doc_status": "0", "allow_edit": ROLE} for state in stages.STATES],
			"transitions": [
				{
					"state": t.state,
					"action": t.action,
					"next_state": t.next_state,
					"condition": t.condition,
					"allowed": ROLE,
					"allow_self_approval": 1,
				}
				for t in stages.TRANSITIONS
			],
		}
	).insert(ignore_permissions=True)
