# SPDX-License-Identifier: AGPL-3.0-or-later
from __future__ import annotations

import frappe
from frappe.model.document import Document
from frappe.utils import now_datetime

from rebuilds import jobs

TITLE_SEPARATOR = " · "


class RebuildJob(Document):
	# begin: auto-generated types
	# This code is auto-generated. Do not modify anything in this block.

	from typing import TYPE_CHECKING

	if TYPE_CHECKING:
		from frappe.types import DF

		border_fees: DF.Currency
		condition: DF.Literal["", "Preventative", "Failed"]
		core_credit: DF.Currency
		country: DF.Link
		crm_lead: DF.Data | None
		currency: DF.Link | None
		customer: DF.Link | None
		customer_name: DF.Data
		due_date: DF.Date | None
		email: DF.Data
		emissions: DF.Data | None
		engine: DF.Data | None
		key_light_colour: DF.Data | None
		model: DF.Data | None
		notes: DF.SmallText | None
		payment_request: DF.Link | None
		phone: DF.Data | None
		purchase_invoice: DF.Link | None
		quoted_price: DF.Currency
		return_address: DF.SmallText | None
		rush: DF.Check
		sales_invoice: DF.Link | None
		service: DF.Link
		shipping_instructions: DF.TextEditor | None
		stage_since: DF.Datetime | None
		status: DF.Literal[
			"Requested",
			"Received",
			"Pre-tested",
			"Handed Off",
			"Received Back",
			"Post-tested",
			"Paid",
			"Shipped",
			"No Fix",
			"Cancelled",
		]
		symptoms: DF.SmallText | None
		tier_item: DF.Link | None
		tier_item_name: DF.Data | None
		title: DF.Data | None
		tracking_in: DF.Data | None
		tracking_out: DF.Data | None
		unit: DF.Data
		vehicle: DF.Data | None
		year: DF.Data | None
	# end: auto-generated types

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
