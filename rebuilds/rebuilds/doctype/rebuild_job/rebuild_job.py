# SPDX-License-Identifier: AGPL-3.0-or-later
from __future__ import annotations

import frappe
from frappe.model.document import Document
from frappe.utils import now_datetime

from rebuilds import jobs

TITLE_SEPARATOR = " · "


class RebuildJob(Document):
	def validate(self) -> None:
		if self.is_new():
			jobs.prepare_request(self)

	def before_save(self) -> None:
		# After every validate hook, so a field another app fills on validate (a decoded VIN's year and model)
		# is in the vehicle and the title.
		# Fetched here, not by fetch_from alone: frappe fetches before validate, and validate picks the tier.
		self.tier_item_name = self.tier_item and frappe.db.get_value("Item", self.tier_item, "item_name")
		parts = (self.year, self.model, self.engine)
		self.vehicle = " ".join(part.strip() for part in parts if part and part.strip())
		service = frappe.db.get_value("Rebuild Service", self.service, "service_name")
		# The job number leads: the list hides its clipped ID column, and customers quote the number.
		self.title = TITLE_SEPARATOR.join(
			part for part in (self.name, service, self.customer_name, self.vehicle) if part
		)
		before = self.get_doc_before_save()
		if not before or before.status != self.status:
			self.stage_since = now_datetime()

	def after_insert(self) -> None:
		jobs.request_received(self)

	def on_update(self) -> None:
		before = self.get_doc_before_save()
		if before and before.status != self.status:
			jobs.entered(self, self.status)
