# SPDX-License-Identifier: AGPL-3.0-or-later
from __future__ import annotations

from typing import cast

import frappe
from frappe.model.document import Document
from frappe.utils import now_datetime
from rebuilds import jobs, own_stock, stages

TITLE_SEPARATOR = " · "


class RebuildJob(Document):
	# begin: auto-generated types
	# This code is auto-generated. Do not modify anything in this block.

	from typing import TYPE_CHECKING

	if TYPE_CHECKING:
		from frappe.types import DF

		approved_by: DF.Link | None
		border_fees: DF.Currency
		capitalised_cost: DF.Currency
		condition: DF.Literal["", "Preventative", "Failed"]
		core_credit: DF.Currency
		country: DF.Link | None
		crm_lead: DF.Data | None
		currency: DF.Link | None
		customer: DF.Link | None
		customer_name: DF.Data | None
		due_date: DF.Date | None
		email: DF.Data | None
		item_code: DF.Link | None
		notes: DF.SmallText | None
		out_entry: DF.Link | None
		payment_request: DF.Link | None
		phone: DF.Data | None
		purchase_invoice: DF.Link | None
		quality_inspection: DF.Link | None
		quoted_price: DF.Currency
		return_address: DF.SmallText | None
		return_entry: DF.Link | None
		rush: DF.Check
		sales_invoice: DF.Link | None
		serial_no: DF.Link | None
		service: DF.Link
		shipping_instructions: DF.TextEditor | None
		source: DF.Literal["Customer", "Own Stock"]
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
			"Approved",
			"Returned to Stock",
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
		warehouse: DF.Link | None
	# end: auto-generated types

	def validate(self) -> None:
		if self.is_new():
			jobs.prepare_request(self)

	def before_save(self) -> None:
		# After every validate hook, so what another app fills on validate (a decoded VIN's year) is in the
		# subject and the title.
		# Fetched here, not by fetch_from alone: frappe fetches before validate, and validate picks the tier.
		self.tier_item_name = cast(
			"str | None", self.tier_item and frappe.db.get_value("Item", self.tier_item, "item_name")
		)
		service = cast("str | None", frappe.db.get_value("Rebuild Service", self.service, "service_name"))
		# The job number leads: the list hides its clipped ID column, and customers quote the number.
		self.title = TITLE_SEPARATOR.join(
			part for part in (self.name, service, self.customer_name, jobs.subject(self)) if part
		)
		before = self.get_doc_before_save()
		if not before or before.status != self.status:
			self.stage_since = now_datetime()
			# As the session user, before the stage's side effects: approval is the approver role's alone.
			if self.status == stages.APPROVED:
				own_stock.approve(self, jobs.service_of(self))

	def after_insert(self) -> None:
		jobs.request_received(self)

	def on_update(self) -> None:
		before = self.get_doc_before_save()
		if before and before.status != self.status:
			jobs.entered(self, self.status)
