# SPDX-License-Identifier: AGPL-3.0-or-later
"""The job flow's other paths on the real test DB: a closed service, an unpriced unit, a service with no sender,
alert addresses, rush or border-fee items, and the Frappe CRM lead (made, sourced, tied to the service's public
site, skipped where the CRM is absent, and a failure that never loses the request)."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast
from unittest.mock import patch

import frappe
from crm.fcrm.doctype.crm_lead.crm_lead import CRMLead
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
from frappe.utils import flt
from rebuilds import jobs, util
from rebuilds.rebuilds.doctype.rebuild_job.test_rebuild_job import (
	ALERT_EMAIL,
	TIER_PRICE,
	RebuildFixtures,
	name_of,
	unique,
)

if TYPE_CHECKING:
	from frappe.database.database import Row

PUBLIC_SITE = "rebuilds.example.com"


def email_count() -> int:
	return frappe.db.count("Email Queue")


class TestRebuildFlow(RebuildFixtures):
	@classmethod
	def setUpClass(_cls) -> None:
		super().setUpClass()
		# The site's own field that names the public site a lead came from (prod has it on CRM Lead). Adding a
		# column is DDL, which commits, so it is made once here before any test writes.
		create_custom_fields(
			{"CRM Lead": [{"fieldname": "public_site", "fieldtype": "Data", "label": "Public Site"}]},
			update=True,
		)
		frappe.db.commit()

	def test_a_closed_service_refuses_requests(self) -> None:
		self.change_service(enabled=0)
		with self.assertRaisesRegex(frappe.ValidationError, "isn't taking requests"):
			self.request()

	def test_an_unpriced_unit_is_asked_about_and_never_billed(self) -> None:
		unpriced = self.item("Tier 4")
		self.service.append("units", {"unit": "PCM", "item": unpriced})
		self.change_service()
		alerts = len(self.queued_to(ALERT_EMAIL))
		job = self.request(unit="pcm", rush=0)
		self.assertFalse(job.quoted_price)
		self.assertEqual(jobs.price_text(job), "")
		self.assertEqual(len(self.queued_to(ALERT_EMAIL)), alerts + 1)

		doc = self.to_post_tested(name_of(job))
		self.assertEqual(frappe.db.get_value("Sales Invoice", doc.sales_invoice, "docstatus"), 0)
		self.assertIsNone(doc.payment_request)
		self.assertEqual(frappe.db.get_value("Purchase Invoice", doc.purchase_invoice, "docstatus"), 0)

	def test_rush_and_border_fees_need_their_items(self) -> None:
		self.change_service(rush_item=None, border_fee_item=None, rebuilder=None)
		job = self.request(rush=1)
		self.assertEqual(flt(job.quoted_price), TIER_PRICE)
		frappe.db.set_value("Rebuild Job", job.name, "border_fees", 40)
		doc = self.to_post_tested(name_of(job))
		invoice = frappe.get_doc("Sales Invoice", cast("str", doc.sales_invoice))
		self.assertEqual([row.item_code for row in invoice.items], [self.tier])
		self.assertEqual(flt(invoice.grand_total), TIER_PRICE)
		self.assertIsNone(doc.purchase_invoice)

	def test_a_service_with_no_sender_or_alerts_still_takes_requests(self) -> None:
		self.change_service(email_account=None, alert_emails=[])
		self.assertIsNone(util.sender_of(self.service))
		before = email_count()
		util.alert(self.service, "subject", "message")
		self.assertEqual(email_count(), before)
		self.assertEqual(self.request().status, "Requested")

	def test_the_lead_names_its_source_and_public_site(self) -> None:
		# Frappe CRM ships the Website lead source.
		self.assertTrue(frappe.db.exists("CRM Lead Source", jobs.CRM_LEAD_SOURCE))
		self.change_service(public_site=PUBLIC_SITE)
		lead: Row = cast(
			"Row",
			frappe.db.get_value("CRM Lead", self.request().crm_lead, ["source", "public_site"], as_dict=True),
		)
		self.assertEqual((lead.source, lead.public_site), (jobs.CRM_LEAD_SOURCE, PUBLIC_SITE))

	def test_the_lead_has_no_source_where_the_site_has_none(self) -> None:
		frappe.delete_doc("CRM Lead Source", jobs.CRM_LEAD_SOURCE, force=True, ignore_permissions=True)
		lead = self.request().crm_lead
		self.assertFalse(frappe.db.get_value("CRM Lead", lead, "source"))

	def test_no_lead_without_the_crm(self) -> None:
		with patch.object(jobs, "CRM_LEAD", unique("No Such DocType")):
			self.assertIsNone(self.request().crm_lead)

	def test_a_lead_that_fails_is_logged_and_the_request_kept(self) -> None:
		with patch.object(CRMLead, "insert", side_effect=frappe.ValidationError("refused")):
			job = self.request()
		self.assertTrue(frappe.db.exists("Rebuild Job", job.name))
		self.assertIsNone(job.crm_lead)
		self.assertTrue(
			frappe.db.exists("Error Log", {"method": f"Rebuild {job.name}: CRM lead not created"})
		)
