# SPDX-License-Identifier: AGPL-3.0-or-later
"""Rebuild Stage Email rows: the Email Template a job's customer is sent on entering a stage."""

from __future__ import annotations

import frappe

from rebuilds import stages
from rebuilds.rebuilds.doctype.rebuild_job.test_rebuild_job import RebuildFixtures


class TestRebuildStageEmail(RebuildFixtures):
	def test_a_stage_answers_with_its_template(self) -> None:
		template = self.service.stage_emails[0].email_template
		self.assertEqual(self.service.template_for(stages.REQUESTED), template)
		self.assertIsNone(self.service.template_for(stages.SHIPPED))

	def test_a_stage_that_is_not_in_the_table_is_refused(self) -> None:
		template = self.service.stage_emails[0].email_template
		with self.assertRaises(frappe.ValidationError):
			self.change_service(stage_emails=[{"stage": "Polished", "email_template": template}])
