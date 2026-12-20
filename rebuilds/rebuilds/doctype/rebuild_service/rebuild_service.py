# SPDX-License-Identifier: AGPL-3.0-or-later
from __future__ import annotations

from typing import TYPE_CHECKING, cast

import frappe
from frappe import _
from frappe.model.document import Document

if TYPE_CHECKING:
	from rebuilds.rebuilds.doctype.rebuild_service_unit.rebuild_service_unit import RebuildServiceUnit


class RebuildService(Document):
	# begin: auto-generated types
	# This code is auto-generated. Do not modify anything in this block.

	from typing import TYPE_CHECKING

	if TYPE_CHECKING:
		from frappe.types import DF
		from rebuilds.rebuilds.doctype.rebuild_alert_address.rebuild_alert_address import RebuildAlertAddress
		from rebuilds.rebuilds.doctype.rebuild_service_unit.rebuild_service_unit import RebuildServiceUnit
		from rebuilds.rebuilds.doctype.rebuild_shipping_instruction.rebuild_shipping_instruction import (
			RebuildShippingInstruction,
		)
		from rebuilds.rebuilds.doctype.rebuild_stage_email.rebuild_stage_email import RebuildStageEmail

		alert_emails: DF.Table[RebuildAlertAddress]
		approver_role: DF.Link | None
		border_fee_item: DF.Link | None
		buying_price_list: DF.Link | None
		company: DF.Link
		crm_business: DF.Data | None
		email_account: DF.Link | None
		enabled: DF.Check
		payment_gateway_account: DF.Link | None
		public_site: DF.Data | None
		rebuilder: DF.Link | None
		refurb_warehouse: DF.Link | None
		rush_item: DF.Link | None
		selling_price_list: DF.Link
		service_name: DF.Data
		shipping: DF.Table[RebuildShippingInstruction]
		stage_emails: DF.Table[RebuildStageEmail]
		units: DF.Table[RebuildServiceUnit]
	# end: auto-generated types

	def validate(self) -> None:
		seen: set[str] = set()
		for row in self.units:
			key = row.unit.strip().casefold()
			if key in seen:
				frappe.throw(_("Unit {0} is listed twice.").format(row.unit))
			seen.add(key)
		if sum(1 for row in self.shipping if not row.country) > 1:
			frappe.throw(_("Only one shipping instruction can be for every other country."))

	def unit_row(self, unit: str | None) -> RebuildServiceUnit | None:
		key = (unit or "").strip().casefold()
		return next((row for row in self.units if row.unit.strip().casefold() == key), None)

	def instructions_for(self, country: str | None) -> str | None:
		exact = next((row for row in self.shipping if country and row.country == country), None)
		fallback = next((row for row in self.shipping if not row.country), None)
		chosen = exact or fallback
		return chosen.instructions if chosen else None

	def template_for(self, stage: str) -> str | None:
		row = next((row for row in self.stage_emails if row.stage == stage), None)
		return row.email_template if row else None

	def alert_addresses(self) -> list[str]:
		return [row.email.strip() for row in self.alert_emails]

	def price_list_currency(self) -> str:
		return cast("str", frappe.db.get_value("Price List", self.selling_price_list, "currency"))
