# SPDX-License-Identifier: AGPL-3.0-or-later
from __future__ import annotations

from frappe.model.document import Document

from rebuilds import jobs


class RebuildJob(Document):
	def validate(self) -> None:
		if self.is_new():
			jobs.prepare_request(self)

	def after_insert(self) -> None:
		jobs.request_received(self)

	def on_update(self) -> None:
		before = self.get_doc_before_save()
		if before and before.status != self.status:
			jobs.entered(self, self.status)
