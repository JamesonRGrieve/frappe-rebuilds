# SPDX-License-Identifier: AGPL-3.0-or-later
"""Rebuild Service Unit rows: the unit a customer names and the tier Item it is billed as."""

from __future__ import annotations

import frappe

from rebuilds.rebuilds.doctype.rebuild_job.test_rebuild_job import RebuildFixtures


class TestRebuildServiceUnit(RebuildFixtures):
	def test_a_unit_is_found_whatever_its_case_and_spacing(self) -> None:
		row = self.service.unit_row("  dcc ")
		self.assertIsNotNone(row)
		self.assertEqual((row.unit, row.item), ("DCC", self.tier))

	def test_a_unit_needs_its_tier_item(self) -> None:
		with self.assertRaises(frappe.ValidationError):
			self.change_service(units=[{"unit": "DCC", "item": None}])
