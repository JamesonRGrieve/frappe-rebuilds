# SPDX-License-Identifier: AGPL-3.0-or-later
"""Rebuild Alert Address rows on a Rebuild Service: each is one real email address."""

from __future__ import annotations

import frappe

from rebuilds.rebuilds.doctype.rebuild_job.test_rebuild_job import RebuildFixtures


class TestRebuildAlertAddress(RebuildFixtures):
	def test_a_row_needs_an_address(self) -> None:
		with self.assertRaises(frappe.ValidationError):
			self.change_service(alert_emails=[{"email": None}])

	def test_a_row_that_is_not_an_email_is_refused(self) -> None:
		with self.assertRaises(frappe.ValidationError):
			self.change_service(alert_emails=[{"email": "the shop"}])
