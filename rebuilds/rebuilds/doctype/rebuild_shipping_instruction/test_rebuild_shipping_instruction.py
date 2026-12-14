# SPDX-License-Identifier: AGPL-3.0-or-later
"""Rebuild Shipping Instruction rows: a country's own row, else the one row for every other country."""

from __future__ import annotations

from rebuilds.rebuilds.doctype.rebuild_job.test_rebuild_job import (
	CANADA,
	CANADA_TEXT,
	ELSEWHERE_TEXT,
	RebuildFixtures,
)


class TestRebuildShippingInstruction(RebuildFixtures):
	def test_a_countrys_own_row_wins(self) -> None:
		self.assertEqual(self.service.instructions_for(CANADA), CANADA_TEXT)

	def test_every_other_country_and_no_country_get_the_catch_all(self) -> None:
		self.assertEqual(self.service.instructions_for("Mexico"), ELSEWHERE_TEXT)
		self.assertEqual(self.service.instructions_for(None), ELSEWHERE_TEXT)
