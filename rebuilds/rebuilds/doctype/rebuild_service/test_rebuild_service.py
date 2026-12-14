# SPDX-License-Identifier: AGPL-3.0-or-later
"""Rebuild Service tests on the real test DB: the refusals on save and the lookups the job flow reads from it."""

from __future__ import annotations

import frappe

from rebuilds.rebuilds.doctype.rebuild_job.test_rebuild_job import ALERT_EMAIL, RebuildFixtures


class TestRebuildService(RebuildFixtures):
	def test_a_unit_listed_twice_is_refused(self) -> None:
		self.service.append("units", {"unit": " dcc ", "item": self.tier_three})
		with self.assertRaisesRegex(frappe.ValidationError, "listed twice"):
			self.service.save(ignore_permissions=True)

	def test_two_catch_all_shipping_instructions_are_refused(self) -> None:
		self.service.append("shipping", {"instructions": "Another fallback."})
		with self.assertRaisesRegex(frappe.ValidationError, "every other country"):
			self.service.save(ignore_permissions=True)

	def test_lookups_answer_none_when_nothing_matches(self) -> None:
		self.change_service(shipping=[], stage_emails=[])
		self.assertIsNone(self.service.unit_row("Turbo"))
		self.assertIsNone(self.service.unit_row(None))
		self.assertIsNone(self.service.instructions_for("Canada"))
		self.assertIsNone(self.service.template_for("Requested"))

	def test_alert_addresses_are_one_per_row(self) -> None:
		self.change_service(alert_emails=[{"email": ALERT_EMAIL}, {"email": "second@example.com"}])
		self.assertEqual(self.service.alert_addresses(), [ALERT_EMAIL, "second@example.com"])
		self.change_service(alert_emails=[])
		self.assertEqual(self.service.alert_addresses(), [])
