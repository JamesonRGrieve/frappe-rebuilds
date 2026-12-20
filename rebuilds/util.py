# SPDX-License-Identifier: AGPL-3.0-or-later
"""Small helpers shared by the job flow and billing."""

from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager
from typing import TYPE_CHECKING, cast

import frappe

if TYPE_CHECKING:
	from rebuilds.rebuilds.doctype.rebuild_service.rebuild_service import RebuildService

SYSTEM_USER = "Administrator"


@contextmanager
def as_administrator() -> Generator[None]:
	"""Write ERPNext documents as the system user.

	A request arrives as Guest and a payment may settle as the gateway's user; ERPNext checks permissions
	inside its own sub-steps against the session user, so the app's own checks come first and the
	writes run as the system user (ERPNext & Public Sites SOP).
	"""
	user = frappe.session.user
	frappe.set_user(SYSTEM_USER)
	try:
		yield
	finally:
		frappe.set_user(user)


def sender_of(service: RebuildService) -> str | None:
	if not service.email_account:
		return None
	return cast("str | None", frappe.db.get_value("Email Account", service.email_account, "email_id"))


def alert(service: RebuildService, subject: str, message: str) -> None:
	"""Tell the service's alert addresses about something that needs a person."""
	recipients = service.alert_addresses()
	if not recipients:
		return
	frappe.sendmail(recipients=recipients, sender=sender_of(service), subject=subject, message=message)
