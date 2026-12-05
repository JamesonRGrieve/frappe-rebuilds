# SPDX-License-Identifier: AGPL-3.0-or-later
from __future__ import annotations

import frappe
from frappe import _
from frappe.model.document import Document


class RebuildService(Document):
	def validate(self) -> None:
		seen: set[str] = set()
		for row in self.units:
			key = row.unit.strip().casefold()
			if key in seen:
				frappe.throw(_("Unit {0} is listed twice.").format(row.unit))
			seen.add(key)
		if sum(1 for row in self.shipping if not row.country) > 1:
			frappe.throw(_("Only one shipping instruction can be for every other country."))

	def unit_row(self, unit: str) -> Document | None:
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
		return [line.strip() for line in (self.notify_email or "").splitlines() if line.strip()]

	def price_list_currency(self) -> str:
		return frappe.db.get_value("Price List", self.selling_price_list, "currency")
