# SPDX-License-Identifier: AGPL-3.0-or-later
"""Own-stock refurbishment on the real test DB: a stock unit goes to the refurbishment warehouse, is inspected
and approved by the approver role alone, and comes back to stock valued up by the rebuilder's payable and any
hooked costs; a no-fix unit comes back at its old value; the other apps' hooks are called."""

from __future__ import annotations

from collections.abc import Callable, Generator
from contextlib import contextmanager
from typing import TYPE_CHECKING, cast
from unittest.mock import patch

import frappe
from frappe.model.workflow import WorkflowTransitionError, apply_workflow
from frappe.utils import flt
from rebuilds import jobs, own_stock, stages
from rebuilds.rebuilds.doctype.rebuild_job.test_rebuild_job import (
	ALERT_EMAIL,
	REBUILDER_CUT,
	RebuildFixtures,
	name_of,
	unique,
)

if TYPE_CHECKING:
	from rebuilds.rebuilds.doctype.rebuild_job.rebuild_job import RebuildJob

UNIT_VALUE = 1000.0
PARTS_COST = 40.0
TARGETS: dict[str, str] = {}
STAGES_SEEN: list[str] = []


def no_target(job: RebuildJob) -> None:
	return None


def unit_target(job: RebuildJob) -> dict[str, str]:
	"""As Reconditioning names a job's unit: an Item and (ignored here, as the job has one) a warehouse."""
	return {"item_code": TARGETS["item_code"], "warehouse": TARGETS["warehouse"]}


def parts_cost(job: RebuildJob) -> list[own_stock.Cost]:
	return [own_stock.Cost(description="Parts", amount=PARTS_COST, account=TARGETS["account"])]


def stage_seen(job: RebuildJob, stage: str) -> None:
	STAGES_SEEN.append(stage)


class TestRebuildOwnStock(RebuildFixtures):
	def setUp(self) -> None:
		super().setUp()
		self.stock: str = self.warehouse("Stock")
		self.refurb: str = self.warehouse("Refurbishment")
		self.change_service(refurb_warehouse=self.refurb)
		self.unit: str = self.stock_item("Unit", has_serial_no=0)
		self.receive(self.unit)

	def warehouse(self, label: str) -> str:
		return name_of(
			frappe.get_doc(
				{"doctype": "Warehouse", "warehouse_name": unique(label), "company": self.company}
			).insert(ignore_permissions=True)
		)

	def stock_item(self, label: str, has_serial_no: int) -> str:
		return name_of(
			frappe.get_doc(
				{
					"doctype": "Item",
					"item_code": unique(label),
					"item_group": "All Item Groups",
					"stock_uom": "Nos",
					"is_stock_item": 1,
					"has_serial_no": has_serial_no,
					"valuation_rate": UNIT_VALUE,
				}
			).insert(ignore_permissions=True)
		)

	def receive(self, item: str, serial_no: str | None = None) -> None:
		"""Put one unit of ``item`` into stock at UNIT_VALUE."""
		row = {"item_code": item, "qty": 1, "t_warehouse": self.stock, "basic_rate": UNIT_VALUE}
		if serial_no:
			frappe.get_doc(
				{"doctype": "Serial No", "serial_no": serial_no, "item_code": item, "company": self.company}
			).insert(ignore_permissions=True)
			row.update({"use_serial_batch_fields": 1, "serial_no": serial_no})
		entry = frappe.get_doc(
			{
				"doctype": "Stock Entry",
				"stock_entry_type": "Material Receipt",
				"purpose": "Material Receipt",
				"company": self.company,
				"items": [row],
			}
		)
		entry.insert(ignore_permissions=True)
		entry.submit()

	def own_job(self, unit: str = "dcc", **values: object) -> RebuildJob:
		"""An own-stock job as staff enter it at the desk."""
		job = frappe.get_doc(
			{
				"doctype": "Rebuild Job",
				"service": self.service.name,
				"source": stages.OWN_STOCK,
				"unit": unit,
				"item_code": self.unit,
				"warehouse": self.stock,
				# Filled only by the app; a value sent with a new job is dropped.
				"capitalised_cost": 999,
				**values,
			}
		).insert(ignore_permissions=True)
		return cast("RebuildJob", job)

	def accept_inspection(self, job: RebuildJob) -> None:
		inspection = frappe.get_doc("Quality Inspection", cast("str", job.quality_inspection))
		inspection.status = "Accepted"
		inspection.submit()

	def returned_value(self, job: RebuildJob) -> float:
		"""What the return to stock added to the unit's warehouse."""
		return flt(
			frappe.db.get_value(
				"Stock Ledger Entry",
				{"voucher_no": job.return_entry, "warehouse": self.stock, "is_cancelled": 0},
				"stock_value_difference",
			)
		)

	@contextmanager
	def hooks(self, **declared: list[str]) -> Generator[None]:
		"""Declare app hooks for the block, as another installed app's hooks.py would."""
		real: Callable[..., object] = cast("Callable[..., object]", frappe.get_hooks)

		def get_hooks(hook: str | None = None, *args: object, **kwargs: object) -> object:
			if hook in declared:
				return declared[hook]
			return real(hook, *args, **kwargs)

		with patch.object(frappe, "get_hooks", get_hooks):
			yield

	def test_a_refurbished_unit_returns_to_stock_valued_up_by_the_payable(self) -> None:
		serial_item = self.stock_item("Serial unit", has_serial_no=1)
		serial_no = unique("SN").replace(" ", "-")
		self.receive(serial_item, serial_no)
		job = self.own_job(item_code=serial_item, serial_no=serial_no)
		self.assertEqual((job.customer, job.crm_lead, flt(job.quoted_price)), (None, None, 0))
		self.assertEqual(flt(job.capitalised_cost), 0)
		self.assertTrue(self.queued_to(ALERT_EMAIL))

		job = self.to_post_tested(name_of(job))
		self.assertEqual(frappe.db.get_value("Stock Entry", job.out_entry, "docstatus"), 1)
		self.assertEqual(frappe.db.get_value("Serial No", serial_no, "warehouse"), self.refurb)
		self.assertIsNone(job.sales_invoice)
		self.assertEqual(frappe.db.get_value("Purchase Invoice", job.purchase_invoice, "docstatus"), 1)
		inspection = frappe.get_doc("Quality Inspection", cast("str", job.quality_inspection))
		self.assertEqual((inspection.reference_name, inspection.docstatus), (job.out_entry, 0))
		with self.assertRaises(WorkflowTransitionError):
			self.move(name_of(job), stages.ACTION_MARK_PAID)
		with self.assertRaisesRegex(frappe.ValidationError, "Accepted"):
			self.move(name_of(job), stages.ACTION_APPROVE)

		self.accept_inspection(job)
		job = self.move(name_of(job), stages.ACTION_APPROVE, stages.ACTION_RETURN_TO_STOCK)
		self.assertEqual((job.status, job.approved_by), (stages.RETURNED_TO_STOCK, "Administrator"))
		self.assertEqual(flt(job.capitalised_cost), REBUILDER_CUT)
		self.assertEqual(self.returned_value(job), UNIT_VALUE + REBUILDER_CUT)
		self.assertEqual(frappe.db.get_value("Serial No", serial_no, "warehouse"), self.stock)

	def test_only_the_approver_role_approves(self) -> None:
		job = self.to_post_tested(name_of(self.own_job()))
		self.accept_inspection(job)
		user = frappe.get_doc(
			{
				"doctype": "User",
				"email": f"{frappe.generate_hash(length=8)}@example.com",
				"first_name": "Bench",
				"send_welcome_email": 0,
				"roles": [{"role": "Rebuilds Manager"}],
			}
		).insert(ignore_permissions=True)
		frappe.set_user(name_of(user))
		try:
			with self.assertRaisesRegex(frappe.ValidationError, own_stock.DEFAULT_APPROVER_ROLE):
				apply_workflow(frappe.get_doc("Rebuild Job", name_of(job)), stages.ACTION_APPROVE)
		finally:
			frappe.set_user("Administrator")
		self.assertEqual(self.move(name_of(job), stages.ACTION_APPROVE).status, stages.APPROVED)

	def test_an_unsubmitted_payable_blocks_approval(self) -> None:
		# Tier 3 has no buying price, so the rebuilder's payable is left a draft for a person to price.
		job = self.to_post_tested(name_of(self.own_job(unit="ecs")))
		self.assertEqual(frappe.db.get_value("Purchase Invoice", job.purchase_invoice, "docstatus"), 0)
		self.accept_inspection(job)
		with self.assertRaisesRegex(frappe.ValidationError, "Purchase Invoice"):
			self.move(name_of(job), stages.ACTION_APPROVE)

	def test_a_no_fix_unit_returns_at_its_old_value(self) -> None:
		job = self.move(
			name_of(self.own_job()), stages.ACTION_RECEIVE, stages.ACTION_PRE_TEST, stages.ACTION_NO_FIX
		)
		with self.assertRaises(WorkflowTransitionError):
			self.move(name_of(job), stages.ACTION_SHIP)
		job = self.move(name_of(job), stages.ACTION_RETURN_TO_STOCK)
		self.assertEqual((job.status, flt(job.capitalised_cost)), (stages.RETURNED_TO_STOCK, 0))
		self.assertEqual(self.returned_value(job), UNIT_VALUE)

	def test_other_apps_name_the_unit_add_costs_and_see_each_stage(self) -> None:
		self.change_service(rebuilder=None)
		TARGETS.update(
			item_code=self.unit,
			warehouse=self.refurb,
			account=cast("str", frappe.get_cached_value("Company", self.company, "default_expense_account")),
		)
		STAGES_SEEN.clear()
		module = __name__
		with self.hooks(
			**{
				own_stock.TARGET_HOOK: [f"{module}.no_target", f"{module}.unit_target"],
				own_stock.COSTS_HOOK: [f"{module}.parts_cost"],
				jobs.STAGE_HOOK: [f"{module}.stage_seen"],
			}
		):
			job = self.own_job(item_code=None)
			self.assertEqual((job.item_code, job.warehouse), (self.unit, self.stock))
			job = self.to_post_tested(name_of(job))
			self.assertIsNone(job.purchase_invoice)
			self.accept_inspection(job)
			job = self.move(name_of(job), stages.ACTION_APPROVE, stages.ACTION_RETURN_TO_STOCK)
		self.assertEqual(flt(job.capitalised_cost), PARTS_COST)
		self.assertEqual(self.returned_value(job), UNIT_VALUE + PARTS_COST)
		self.assertEqual(STAGES_SEEN[0], stages.RECEIVED)
		self.assertEqual(STAGES_SEEN[-1], stages.RETURNED_TO_STOCK)

	def test_an_own_stock_job_needs_a_refurbishment_warehouse_and_a_serial_unit_its_serial(self) -> None:
		serial_item = self.stock_item("Serial unit", has_serial_no=1)
		with self.assertRaisesRegex(frappe.ValidationError, "Serial No"):
			self.own_job(item_code=serial_item)
		self.change_service(refurb_warehouse=None)
		with self.assertRaisesRegex(frappe.ValidationError, "refurbishment warehouse"):
			self.own_job()

	def test_a_visitor_cannot_ask_for_own_stock(self) -> None:
		frappe.set_user("Guest")
		try:
			job = cast(
				"RebuildJob",
				frappe.get_doc(
					{
						"doctype": "Rebuild Job",
						"service": self.service.name,
						"source": stages.OWN_STOCK,
						"unit": "dcc",
						"customer_name": "Test Customer",
						"email": "own-stock-visitor@example.com",
						"country": "Canada",
						"item_code": self.unit,
						"warehouse": self.stock,
					}
				).insert(ignore_permissions=True),
			)
		finally:
			frappe.set_user("Administrator")
		self.assertEqual(job.source, stages.CUSTOMER)
		self.assertIsNone(job.out_entry)
		self.assertGreater(flt(job.quoted_price), 0)
