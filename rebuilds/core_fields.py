# SPDX-License-Identifier: AGPL-3.0-or-later
"""Rebuilds' custom fields on core doctypes, as types: one TYPE_CHECKING subclass per doctype, declaring the
fields of `fixtures/custom_field.json`. Nothing here exists at run time; a document is cast to its class
(`cast("RebuildsTimesheetDetail", row)`). tests/test_core_fields.py keeps the classes and the fixtures in step."""

from typing import TYPE_CHECKING

if TYPE_CHECKING:
	from erpnext.projects.doctype.timesheet_detail.timesheet_detail import TimesheetDetail
	from erpnext.support.doctype.warranty_claim.warranty_claim import WarrantyClaim
	from frappe.types import DF

	class RebuildsWarrantyClaim(WarrantyClaim):
		rebuild_job: DF.Link | None

	class RebuildsTimesheetDetail(TimesheetDetail):
		rebuild_job: DF.Link | None
