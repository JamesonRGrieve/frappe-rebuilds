# SPDX-License-Identifier: AGPL-3.0-or-later
"""A Rebuild Job's flow: the request (quote, shipping instructions, instant reply, CRM lead, alert) and
what each stage does when a job enters it."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, cast

import frappe
from frappe import _
from frappe.utils import flt, fmt_money, get_url_to_form
from rebuilds import billing, own_stock, stages
from rebuilds.util import alert, as_administrator, sender_of

if TYPE_CHECKING:
	from rebuilds.rebuilds.doctype.rebuild_job.rebuild_job import RebuildJob
	from rebuilds.rebuilds.doctype.rebuild_service.rebuild_service import RebuildService

CRM_LEAD = "CRM Lead"
CRM_LEAD_SOURCE = "Website"
# Apps that know what a job is for (rebuilds_vehicles: the customer's vehicle) name it for the job's title: each
# hook path is called with the job after every validate and returns a short label, or None.
SUBJECT_HOOK = "rebuild_job_subject"
# Apps that react to a job's stages (Reconditioning: the unit's status) are called with (job, stage) after
# rebuilds' own side effects, as the session user.
STAGE_HOOK = "rebuild_stage_entered"
# The own-stock records the app fills itself; a new job's values for them are never taken.
OWN_STOCK_RECORDS = ("out_entry", "return_entry", "quality_inspection", "approved_by", "capitalised_cost")


def subject(job: RebuildJob) -> str:
	"""What the job is for, as the installed apps' `rebuild_job_subject` hooks name it; empty with none."""
	labels = (
		cast("Callable[[RebuildJob], str | None]", frappe.get_attr(path))(job)
		for path in frappe.get_hooks(SUBJECT_HOOK)
	)
	return " ".join(label.strip() for label in labels if label and label.strip())


def service_of(job: RebuildJob) -> RebuildService:
	return cast("RebuildService", frappe.get_cached_doc("Rebuild Service", job.service))


def item_price(item: str, price_list: str) -> float | None:
	"""The item's open-ended price on the list: no customer, supplier, batch or end date, latest first.

	ERPNext sets ``valid_from`` on every Item Price, so a lookup that asks for it unset finds nothing.
	"""
	rows = cast(
		"list[dict[str, object]]",
		frappe.get_all(
			"Item Price",
			filters={
				"item_code": item,
				"price_list": price_list,
				"customer": ["is", "not set"],
				"supplier": ["is", "not set"],
				"batch_no": ["is", "not set"],
				"valid_upto": ["is", "not set"],
			},
			fields=["price_list_rate"],
			order_by="valid_from desc",
			limit=1,
		),
	)
	return flt(rows[0].get("price_list_rate")) if rows else None


def quote(service: RebuildService, item: str, rush: bool) -> float | None:
	"""The price a new request is quoted: the unit's tier plus rush. None when the tier has no price."""
	price = item_price(item, service.selling_price_list)
	if price is None:
		return None
	if rush and service.rush_item:
		price += item_price(service.rush_item, service.selling_price_list) or 0
	return price


def prepare_request(job: RebuildJob) -> None:
	"""Fill a new request's server-side fields. Runs on insert, including a Guest's Web Form submission."""
	service = service_of(job)
	if not service.enabled:
		frappe.throw(_("{0} isn't taking requests right now.").format(service.service_name))
	row = service.unit_row(job.unit)
	if not row:
		frappe.throw(_("{0} doesn't rebuild a {1}.").format(service.service_name, job.unit))
	job.unit = row.unit
	job.tier_item = row.item
	job.status = stages.REQUESTED
	job.currency = service.price_list_currency()
	cleared = ["crm_lead", "sales_invoice", "payment_request", "purchase_invoice", *OWN_STOCK_RECORDS]
	# A visitor's form never picks a Customer or asks for an own-stock job; staff entering a job at the desk pick
	# the existing Customer, which intake then keeps instead of making a duplicate ("Avery Lindqvist - 1").
	if frappe.session.user == "Guest":
		cleared.append("customer")
		job.source = stages.CUSTOMER
	for field in cleared:
		job.set(field, None)
	if own_stock.is_own_stock(job):
		own_stock.prepare(job, service)
	else:
		job.set("quoted_price", quote(service, row.item, bool(job.rush)))
		job.shipping_instructions = service.instructions_for(job.country)


def request_received(job: RebuildJob) -> None:
	"""The job's Customer, the instant reply, the CRM lead and the alert for a new request.

	The Customer is found (through a Contact with the request's email) or made here, at intake, so the job
	links to the customer's record from the start; what the visitor typed stays on the job as they typed it.
	"""
	service = service_of(job)
	if own_stock.is_own_stock(job):
		alert(
			service,
			_("New own-stock rebuild {0}: {1}").format(job.name, job.unit),
			_("{0} {1} from {2}. {3}").format(
				job.item_code, job.serial_no or "", job.warehouse, get_url_to_form(job.doctype, job.name)
			),
		)
		return
	with as_administrator():
		billing.ensure_customer(job)
		make_crm_lead(job, service)
		send_stage_email(job, service, stages.REQUESTED)
		priced = (
			_("quoted {0}").format(price_text(job)) if job.quoted_price else _("NOT PRICED: no Item Price")
		)
		alert(
			service,
			_("New rebuild request {0}: {1} for {2}").format(job.name, job.unit, job.customer_name),
			_("{0} asked for a {1} rebuild ({2}{3}). {4}").format(
				job.customer_name,
				job.unit,
				priced,
				_(", rush") if job.rush else "",
				get_url_to_form(job.doctype, job.name),
			),
		)


def entered(job: RebuildJob, stage: str) -> None:
	"""Run what a stage does when a job enters it, then the installed apps' `rebuild_stage_entered` hooks."""
	service = service_of(job)
	with as_administrator():
		if own_stock.is_own_stock(job):
			own_stock.entered(job, service, stage)
		else:
			send_stage_email(job, service, stage)
			if stage == stages.BILLING_STATE:
				billing.bill(job, service)
	for path in frappe.get_hooks(STAGE_HOOK):
		cast("Callable[[RebuildJob, str], None]", frappe.get_attr(path))(job, stage)


def price_text(job: RebuildJob) -> str:
	return fmt_money(job.quoted_price, currency=job.currency) if job.quoted_price else ""


def send_stage_email(job: RebuildJob, service: RebuildService, stage: str) -> None:
	template_name = service.template_for(stage)
	if not template_name:
		return
	template = frappe.get_doc("Email Template", template_name)
	sender = sender_of(service)
	as_dict = cast("Callable[[], dict[str, object]]", job.as_dict)
	context = {**as_dict(), "service_name": service.service_name, "quoted_price_text": price_text(job)}
	format_email = cast("Callable[..., dict[str, str]]", template.get_formatted_email)
	email = format_email(context, sender=sender)
	frappe.sendmail(
		recipients=[str(job.email)],
		sender=sender,
		subject=email["subject"],
		message=email["message"],
		reference_doctype=job.doctype,
		reference_name=job.name,
	)


def make_crm_lead(job: RebuildJob, service: RebuildService) -> None:
	"""Record the request as a Frappe CRM lead, when the CRM is installed, so the customer's history is whole.

	A lead that fails to save must not lose the customer's request, so the failure is logged for a person and
	the request goes on.
	"""
	if not frappe.db.exists("DocType", CRM_LEAD):
		return
	lead = frappe.new_doc(CRM_LEAD)
	lead.set("first_name", job.customer_name)
	lead.set("email", job.email)
	lead.set("mobile_no", job.phone)
	if frappe.db.exists("CRM Lead Source", CRM_LEAD_SOURCE):
		lead.set("source", CRM_LEAD_SOURCE)
	if service.public_site and lead.meta.has_field("public_site"):
		lead.set("public_site", service.public_site)
	try:
		lead.insert(ignore_permissions=True)
	except Exception:
		frappe.log_error(title=f"Rebuild {job.name}: CRM lead not created")
		return
	job.db_set("crm_lead", lead.name)
