# SPDX-License-Identifier: AGPL-3.0-or-later
"""Own-stock refurbishment: a Rebuild Job on a unit of the company's own stock (Rebuild Job `source` Own Stock).

There is no customer, quote, invoice or customer email. Instead:

- Received: a Material Transfer moves the unit from its warehouse to the service's refurbishment warehouse.
- Post-tested: the rebuilder's Purchase Invoice is booked as for any job, and an In Process Quality Inspection
  on the transfer is drafted for the tester to complete and submit.
- Approved: only the service's approver role may approve, and only once that inspection is submitted and
  Accepted and the rebuilder's payable is submitted.
- Returned to Stock: a Material Transfer back to the unit's warehouse, whose additional costs (each rebuilder
  payable row from the account it was booked to, and any `rebuild_own_stock_costs` hook rows) raise the unit's
  valuation. ERPNext refuses a Landed Cost Voucher on a Material Transfer, so the transfer carries the costs.
  A no-fix unit goes back with no costs: the rebuilder's work, if any, stays an expense.

Hooks other apps may declare (each a list of dotted paths, called with the job):

- `rebuild_own_stock_target(job)` returns ``{"item_code", "serial_no", "warehouse"}`` or None: fills a new
  own-stock job's blank unit fields, so an app can start a job from its own record (a vehicle unit).
- `rebuild_own_stock_costs(job)` returns a list of ``{"description", "amount", "account"}``: more costs to
  capitalise on the return, each credited to the caller's own account (in-house parts and labour).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, TypedDict, cast

import frappe
from frappe import _
from frappe.utils import flt, nowdate
from rebuilds import billing, stages

if TYPE_CHECKING:
	from frappe.model.document import Document
	from rebuilds.rebuilds.doctype.rebuild_job.rebuild_job import RebuildJob
	from rebuilds.rebuilds.doctype.rebuild_service.rebuild_service import RebuildService

TARGET_HOOK = "rebuild_own_stock_target"
COSTS_HOOK = "rebuild_own_stock_costs"
DEFAULT_APPROVER_ROLE = "Stock Manager"
TARGET_FIELDS = ("item_code", "serial_no", "warehouse")


class Cost(TypedDict):
	description: str
	amount: float
	account: str


def is_own_stock(job: RebuildJob) -> bool:
	return job.source == stages.OWN_STOCK


def prepare(job: RebuildJob, service: RebuildService) -> None:
	"""A new own-stock job: its unit from the target hooks where blank, checked, and no customer-side fields."""
	if not service.refurb_warehouse:
		frappe.throw(_("{0} has no refurbishment warehouse for own-stock jobs.").format(service.service_name))
	for path in frappe.get_hooks(TARGET_HOOK):
		target = frappe.get_attr(path)(job)
		if target:
			for field in TARGET_FIELDS:
				if not job.get(field):
					job.set(field, target.get(field))
			break
	if frappe.db.get_value("Item", job.item_code, "has_serial_no") and not job.serial_no:
		frappe.throw(_("{0} is tracked by serial number; pick the unit's Serial No.").format(job.item_code))
	job.set("quoted_price", None)
	job.shipping_instructions = None
	job.customer = None


def entered(job: RebuildJob, service: RebuildService, stage: str) -> None:
	"""What a stage does for an own-stock job (run as the system user)."""
	if stage == stages.RECEIVED:
		job.db_set(
			"out_entry",
			transfer(job, cast("str", job.warehouse), cast("str", service.refurb_warehouse), []).name,
		)
	elif stage == stages.BILLING_STATE:
		# A job enters each stage once (the Workflow has no way back), so neither exists yet.
		if service.rebuilder:
			company = billing.company_for(service, nowdate())
			job.db_set("purchase_invoice", billing.make_payable(job, service, company, nowdate()).name)
		job.db_set("quality_inspection", inspection(job).name)
	elif stage == stages.RETURNED_TO_STOCK:
		costs = capitalised_costs(job) if job.approved_by else []
		entry = transfer(job, cast("str", service.refurb_warehouse), cast("str", job.warehouse), costs)
		job.db_set({"return_entry": entry.name, "capitalised_cost": sum(flt(c["amount"]) for c in costs)})


def approve(job: RebuildJob, service: RebuildService) -> None:
	"""Refuse an approval the session user may not give, or one the inspection or payable doesn't support."""
	role = service.approver_role or DEFAULT_APPROVER_ROLE
	if role not in frappe.get_roles():
		frappe.throw(_("Only a {0} approves a refurbished unit back into stock.").format(role))
	inspected = frappe.db.get_value(
		"Quality Inspection", job.quality_inspection, ["docstatus", "status"], as_dict=True
	)
	if not inspected or inspected.docstatus != 1 or inspected.status != "Accepted":
		frappe.throw(
			_("Quality Inspection {0} must be submitted as Accepted first.").format(job.quality_inspection)
		)
	if (
		job.purchase_invoice
		and frappe.db.get_value("Purchase Invoice", job.purchase_invoice, "docstatus") != 1
	):
		frappe.throw(_("Submit the rebuilder's Purchase Invoice {0} first.").format(job.purchase_invoice))
	job.approved_by = frappe.session.user


def transfer(job: RebuildJob, source: str, target: str, costs: list[Cost]) -> Document:
	"""Move the job's unit between warehouses, adding ``costs`` to its value on arrival."""
	row = {"item_code": job.item_code, "qty": 1, "s_warehouse": source, "t_warehouse": target}
	if job.serial_no:
		row.update({"use_serial_batch_fields": 1, "serial_no": job.serial_no})
	entry = frappe.get_doc(
		{
			"doctype": "Stock Entry",
			"stock_entry_type": "Material Transfer",
			"purpose": "Material Transfer",
			"company": frappe.db.get_value("Warehouse", target, "company"),
			"remarks": _("Rebuild {0}: {1}").format(job.name, job.unit),
			"items": [row],
			"additional_costs": [
				{"expense_account": c["account"], "description": c["description"], "amount": c["amount"]}
				for c in costs
			],
		}
	)
	entry.insert(ignore_permissions=True)
	entry.submit()
	return entry


def inspection(job: RebuildJob) -> Document:
	"""A draft In Process inspection of the unit on its transfer, for the tester to complete and submit.

	Quality Inspection's inspected_by defaults to the literal "user" (the desk form swaps in the session
	user), so a server insert names the user it runs as; the tester puts their name on it on completion."""
	return frappe.get_doc(
		{
			"doctype": "Quality Inspection",
			"inspection_type": "In Process",
			"inspected_by": frappe.session.user,
			"reference_type": "Stock Entry",
			"reference_name": job.out_entry,
			"item_code": job.item_code,
			"sample_size": 1,
			"manual_inspection": 1,
			"remarks": _("Rebuild {0}: post-test of {1}").format(job.name, job.unit),
		}
	).insert(ignore_permissions=True)


def capitalised_costs(job: RebuildJob) -> list[Cost]:
	"""The rebuilder's payable, row by row from the account it was booked to, then the hooks' costs."""
	costs: list[Cost] = []
	if job.purchase_invoice:
		payable = frappe.get_doc("Purchase Invoice", job.purchase_invoice)
		costs += [
			Cost(
				description=_("Rebuild {0}: {1}").format(job.name, row.item_name),
				amount=flt(row.base_net_amount),
				account=cast("str", row.expense_account),
			)
			for row in payable.items
		]
	for path in frappe.get_hooks(COSTS_HOOK):
		costs += frappe.get_attr(path)(job) or []
	return costs
