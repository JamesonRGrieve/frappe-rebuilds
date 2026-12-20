# SPDX-License-Identifier: AGPL-3.0-or-later
"""Rebuild Job tests on the real test DB (ERPNext fixtures): a Guest request (quote, shipping instructions,
instant reply, CRM lead, alert), the stage Workflow through billing (invoice, payment request, rebuilder
payable), payment moving the job to Paid, a no-fix unit billing nothing, and an unpriced payable left as a draft.

``RebuildFixtures`` builds the service, items, prices and helpers every rebuilds test uses, and has no tests of
its own, so another app's tests (or this app's other modules) can build on it without re-running these."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast
from unittest.mock import patch

import frappe
from erpnext.accounts.doctype.payment_entry.payment_entry import get_payment_entry
from erpnext.tests.utils import ERPNextTestSuite
from frappe.model.workflow import apply_workflow
from frappe.utils import flt
from rebuilds import billing, install, jobs, stages

if TYPE_CHECKING:
	from collections.abc import Callable

	from frappe.core.doctype.docfield.docfield import DocField
	from frappe.model.document import Document
	from rebuilds.rebuilds.doctype.rebuild_job.rebuild_job import RebuildJob
	from rebuilds.rebuilds.doctype.rebuild_service.rebuild_service import RebuildService

TIER_PRICE = 250.0
RUSH_PRICE = 75.0
REBUILDER_CUT = 90.0
BORDER_FEES = 37.5
CORE_CREDIT = 50.0
CUSTOMER_EMAIL = "rebuild-customer@example.com"
ALERT_EMAIL = "rebuild-alerts@example.com"
SENDER_EMAIL = "rebuild-desk@example.com"
CANADA = "Canada"
OTHER_COUNTRY = "United States"
CANADA_TEXT = "Ship by Canada Post to the shop."
ELSEWHERE_TEXT = "Ship by courier and mark it as a repair return."


def unique(prefix: str) -> str:
	return f"{prefix} {frappe.generate_hash(length=6)}"


def name_of(doc: Document) -> str:
	"""A saved document's name, which the stubs type as optional."""
	return cast("str", doc.name)


def subject_1970(job: RebuildJob) -> str:
	"""A `rebuild_job_subject` hook, as rebuilds_vehicles' names the customer's vehicle."""
	return " 1970 Challenger "


def no_subject(job: RebuildJob) -> None:
	"""A `rebuild_job_subject` hook with nothing to say about this job."""
	return None


class RebuildFixtures(ERPNextTestSuite):
	def setUp(self) -> None:
		self.company: str = cast("str", frappe.db.get_value("Company", {}, "name", order_by="creation asc"))
		self.currency: str = cast("str", frappe.db.get_value("Company", self.company, "default_currency"))
		self.selling: str = self.price_list("Selling", selling=1)
		self.buying: str = self.price_list("Buying", buying=1)
		self.tier: str = self.item("Tier 2")
		self.tier_three: str = self.item("Tier 3")
		self.rush: str = self.item("Rush")
		self.border: str = self.item("Border Fees")
		self.price(self.tier, self.selling, TIER_PRICE)
		self.price(self.tier_three, self.selling, TIER_PRICE)
		self.price(self.rush, self.selling, RUSH_PRICE)
		self.price(self.tier, self.buying, REBUILDER_CUT)
		self.sender: str = self.email_account()
		self.rebuilder: str = name_of(
			frappe.get_doc({"doctype": "Supplier", "supplier_name": unique("Rebuilder")}).insert(
				ignore_permissions=True
			)
		)
		reply = frappe.get_doc(
			{
				"doctype": "Email Template",
				"name": unique("Rebuild reply"),
				"subject": "Your rebuild {{ name }}",
				"response": "Price {{ quoted_price_text }}. {{ shipping_instructions }}",
			}
		).insert(ignore_permissions=True)
		service = frappe.get_doc(
			{
				"doctype": "Rebuild Service",
				"service_name": unique("Rebuilds"),
				"company": self.company,
				"email_account": self.sender,
				"alert_emails": [{"email": ALERT_EMAIL}],
				"selling_price_list": self.selling,
				"buying_price_list": self.buying,
				"rush_item": self.rush,
				"border_fee_item": self.border,
				"rebuilder": self.rebuilder,
				"units": [
					{"unit": "DCC", "item": self.tier},
					{"unit": "ECS", "item": self.tier_three},
				],
				"shipping": [
					{"country": CANADA, "instructions": CANADA_TEXT},
					{"instructions": ELSEWHERE_TEXT},
				],
				"stage_emails": [{"stage": stages.REQUESTED, "email_template": reply.name}],
			}
		).insert(ignore_permissions=True)
		self.service: RebuildService = cast("RebuildService", service)

	def email_account(self) -> str:
		"""The outgoing account the service sends from; Frappe refuses to queue mail without one."""
		return name_of(
			frappe.get_doc(
				{
					"doctype": "Email Account",
					"email_account_name": unique("Rebuild desk"),
					"email_id": SENDER_EMAIL,
					"enable_outgoing": 1,
					"default_outgoing": 1,
					"smtp_server": "localhost",
					"no_smtp_authentication": 1,
				}
			).insert(ignore_permissions=True)
		)

	def price_list(self, kind: str, **flags: int) -> str:
		return name_of(
			frappe.get_doc(
				{"doctype": "Price List", "price_list_name": unique(kind), "currency": self.currency, **flags}
			).insert(ignore_permissions=True)
		)

	def item(self, label: str) -> str:
		return name_of(
			frappe.get_doc(
				{
					"doctype": "Item",
					"item_code": unique(label),
					"item_group": "All Item Groups",
					"stock_uom": "Nos",
					"is_stock_item": 0,
					"is_sales_item": 1,
					"is_purchase_item": 1,
				}
			).insert(ignore_permissions=True)
		)

	def price(self, item: str, price_list: str, rate: float) -> None:
		frappe.get_doc(
			{"doctype": "Item Price", "item_code": item, "price_list": price_list, "price_list_rate": rate}
		).insert(ignore_permissions=True)

	def request(
		self,
		unit: str = "dcc",
		rush: int = 1,
		country: str = OTHER_COUNTRY,
		email: str = CUSTOMER_EMAIL,
		phone: str | None = None,
		customer: str | None = None,
	) -> RebuildJob:
		"""Submit a request the way a Web Form does for a visitor: as Guest, with permissions ignored."""
		frappe.set_user("Guest")
		try:
			job = frappe.get_doc(
				{
					"doctype": "Rebuild Job",
					"service": self.service.name,
					"unit": unit,
					"rush": rush,
					"customer_name": "Test Customer",
					"email": email,
					"phone": phone,
					"country": country,
					"status": stages.PAID,
					"crm_lead": "forged",
					"customer": customer,
				}
			).insert(ignore_permissions=True)
			return cast("RebuildJob", job)
		finally:
			frappe.set_user("Administrator")

	def move(self, job: str, *actions: str) -> RebuildJob:
		# ERPNext's Payment Request attaches the invoice PDF, rendered by headless Chromium, which can't start
		# in the rootless test container. The PDF is ERPNext's, not this app's, so its render is stubbed here.
		with patch("frappe.attach_print", return_value={"fname": "invoice.pdf", "fcontent": b"%PDF-1.4"}):
			for action in actions:
				apply_workflow(frappe.get_doc("Rebuild Job", job), action)
		return cast("RebuildJob", frappe.get_doc("Rebuild Job", job))

	def to_post_tested(self, job: str) -> RebuildJob:
		"""Move a requested job through every stage up to Post-tested, which bills it."""
		return self.move(
			job,
			stages.ACTION_RECEIVE,
			stages.ACTION_PRE_TEST,
			stages.ACTION_HAND_OFF,
			stages.ACTION_RECEIVE_BACK,
			stages.ACTION_PASS,
		)

	def change_service(self, **values: object) -> None:
		"""Save the test service with the given values, as an operator would in the desk."""
		self.service.update(values)
		self.service.save(ignore_permissions=True)

	def queued_to(self, recipient: str, reference: str | None = None) -> list[str]:
		filters = {"recipient": recipient}
		parents = cast("list[str]", frappe.get_all("Email Queue Recipient", filters=filters, pluck="parent"))
		if reference:
			parents = frappe.get_all(
				"Email Queue", filters={"name": ["in", parents], "reference_name": reference}, pluck="name"
			)
		return parents


class TestRebuildJob(RebuildFixtures):
	def test_stage_options_match_the_stage_table(self) -> None:
		for doctype, field in (("Rebuild Job", "status"), ("Rebuild Stage Email", "stage")):
			meta_field: DocField = cast("DocField", frappe.get_meta(doctype).get_field(field))
			options = cast("str", meta_field.options).split("\n")
			self.assertEqual(tuple(options), stages.STATES, doctype)

	def test_workflow_is_installed_from_the_stage_table(self) -> None:
		workflow = frappe.get_doc("Workflow", cast("str", install.WORKFLOW))
		self.assertEqual(workflow.workflow_state_field, install.STATE_FIELD)
		self.assertEqual(
			{(t.state, t.action, t.next_state, t.condition or None) for t in workflow.transitions},
			{(t.state, t.action, t.next_state, t.condition) for t in stages.TRANSITIONS},
		)

	def test_next_state_follows_the_table(self) -> None:
		self.assertEqual(stages.next_state(stages.RECEIVED_BACK, stages.ACTION_NO_FIX), stages.NO_FIX)
		self.assertIsNone(stages.next_state(stages.NO_FIX, stages.ACTION_MARK_PAID))
		self.assertEqual(
			stages.actions_from(stages.POST_TESTED), [stages.ACTION_MARK_PAID, stages.ACTION_APPROVE]
		)

	def test_guest_request_is_quoted_and_answered(self) -> None:
		job = self.request()
		self.assertEqual(job.status, stages.REQUESTED)
		self.assertEqual(job.unit, "DCC")
		self.assertEqual(job.tier_item, self.tier)
		self.assertNotEqual(job.crm_lead, "forged")
		self.assertEqual(frappe.db.get_value("CRM Lead", job.crm_lead, "email"), CUSTOMER_EMAIL)
		self.assertEqual(flt(job.quoted_price), TIER_PRICE + RUSH_PRICE)
		self.assertEqual(job.currency, self.currency)
		self.assertEqual(job.shipping_instructions, ELSEWHERE_TEXT)
		self.assertTrue(self.queued_to(CUSTOMER_EMAIL, job.name))
		self.assertTrue(self.queued_to(ALERT_EMAIL))
		self.assertEqual(frappe.db.get_value("Customer", job.customer, "customer_name"), "Test Customer")

	def test_the_job_reads_as_service_customer_and_subject(self) -> None:
		job = self.request()
		self.assertEqual(job.title, f"{job.name} · {self.service.service_name} · Test Customer")
		self.assertEqual(job.tier_item_name, frappe.db.get_value("Item", job.tier_item, "item_name"))
		real_get_hooks: Callable[..., object] = cast("Callable[..., object]", frappe.get_hooks)

		def get_hooks(hook: str | None = None, *args: object, **kwargs: object) -> object:
			if hook == jobs.SUBJECT_HOOK:
				return [f"{__name__}.{subject_1970.__name__}", f"{__name__}.{no_subject.__name__}"]
			return real_get_hooks(hook, *args, **kwargs)

		with patch.object(frappe, "get_hooks", get_hooks):
			job.save(ignore_permissions=True)
		self.assertEqual(
			job.title, f"{job.name} · {self.service.service_name} · Test Customer · 1970 Challenger"
		)

	def test_staff_keep_the_customer_they_pick_and_visitors_cannot_pick_one(self) -> None:
		picked = billing.new_customer(self.request(email=f"{frappe.generate_hash(length=8)}@example.com"))
		customers = frappe.db.count("Customer")
		job = cast(
			"RebuildJob",
			frappe.get_doc(
				{
					"doctype": "Rebuild Job",
					"service": self.service.name,
					"unit": "dcc",
					"customer": picked,
					"customer_name": "Test Customer",
					"email": f"{frappe.generate_hash(length=8)}@example.com",
					"country": OTHER_COUNTRY,
				}
			).insert(),
		)
		self.assertEqual(job.customer, picked)
		self.assertEqual(frappe.db.count("Customer"), customers)
		visitor = self.request(email=f"{frappe.generate_hash(length=8)}@example.com", customer=picked)
		self.assertNotEqual(visitor.customer, picked)

	def test_the_stage_clock_restarts_only_on_a_new_stage(self) -> None:
		job = self.request()
		self.assertTrue(job.stage_since)
		frappe.db.set_value("Rebuild Job", job.name, "stage_since", "2020-01-01 00:00:00")
		job = cast("RebuildJob", frappe.get_doc("Rebuild Job", name_of(job)))
		job.notes = "Called the customer."
		job.save(ignore_permissions=True)
		self.assertEqual(str(job.stage_since), "2020-01-01 00:00:00")
		moved = self.move(name_of(job), stages.ACTION_RECEIVE)
		self.assertNotEqual(str(moved.stage_since)[:4], "2020")

	def test_shipping_instructions_follow_the_country(self) -> None:
		self.assertEqual(self.request(country=CANADA).shipping_instructions, CANADA_TEXT)

	def test_unknown_unit_is_refused(self) -> None:
		with self.assertRaises(frappe.ValidationError):
			self.request(unit="Turbo")

	def test_passed_unit_is_billed_paid_and_shipped(self) -> None:
		job = name_of(self.request())
		self.move(job, stages.ACTION_RECEIVE, stages.ACTION_PRE_TEST, stages.ACTION_HAND_OFF)
		doc = self.move(job, stages.ACTION_RECEIVE_BACK)
		doc.border_fees = BORDER_FEES
		doc.core_credit = CORE_CREDIT
		doc.save()
		doc = self.move(job, stages.ACTION_PASS)

		invoice = frappe.get_doc("Sales Invoice", cast("str", doc.sales_invoice))
		self.assertEqual(invoice.docstatus, 1)
		self.assertEqual(invoice.customer, doc.customer)
		self.assertEqual(flt(invoice.grand_total), TIER_PRICE + RUSH_PRICE + BORDER_FEES - CORE_CREDIT)
		request = frappe.get_doc("Payment Request", cast("str", doc.payment_request))
		self.assertEqual(request.docstatus, 1)
		self.assertEqual(request.reference_name, invoice.name)
		self.assertEqual(request.email_to, CUSTOMER_EMAIL)
		payable = frappe.get_doc("Purchase Invoice", cast("str", doc.purchase_invoice))
		self.assertEqual(payable.docstatus, 1)
		self.assertEqual(payable.supplier, self.rebuilder)
		self.assertEqual(flt(payable.grand_total), REBUILDER_CUT)

		payment = get_payment_entry("Sales Invoice", name_of(invoice))
		payment.reference_no = job
		payment.reference_date = invoice.posting_date
		payment.insert()
		payment.submit()
		self.assertEqual(frappe.db.get_value("Rebuild Job", job, "status"), stages.PAID)

		self.assertEqual(self.move(job, stages.ACTION_SHIP).status, stages.SHIPPED)

	def test_no_fix_unit_bills_nothing(self) -> None:
		job = name_of(self.request())
		self.move(job, stages.ACTION_RECEIVE, stages.ACTION_PRE_TEST, stages.ACTION_HAND_OFF)
		doc = self.move(job, stages.ACTION_RECEIVE_BACK, stages.ACTION_NO_FIX, stages.ACTION_SHIP)
		self.assertEqual(doc.status, stages.SHIPPED)
		self.assertIsNone(doc.sales_invoice)
		self.assertIsNone(doc.purchase_invoice)
		self.assertFalse(frappe.db.exists("Purchase Invoice", {"bill_no": job}))

	def test_unpriced_payable_is_left_as_a_draft(self) -> None:
		job = name_of(self.request(unit="ECS", rush=0))
		self.move(job, stages.ACTION_RECEIVE, stages.ACTION_PRE_TEST, stages.ACTION_HAND_OFF)
		doc = self.move(job, stages.ACTION_RECEIVE_BACK, stages.ACTION_PASS)
		self.assertEqual(frappe.db.get_value("Sales Invoice", doc.sales_invoice, "docstatus"), 1)
		self.assertEqual(frappe.db.get_value("Purchase Invoice", doc.purchase_invoice, "docstatus"), 0)
