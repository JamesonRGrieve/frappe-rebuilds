# SPDX-License-Identifier: AGPL-3.0-or-later
"""Billing a rebuild through ERPNext's own documents.

When a unit passes post-test:

- the customer gets a Sales Invoice, priced from the service's selling price list (tier, rush, border fees,
  core credit as a discount), under the company that bills the service that day;
- a Payment Request against it, which ERPNext emails with the pay link of the company's default Payment
  Gateway Account (or the service's own), so any installed payment provider works unchanged;
- the rebuilder gets a Purchase Invoice priced from the buying price list (their cut per tier).

A document with any unpriced line is left as a draft and the service's alert addresses are told, so a
person enters the price; nothing is ever billed at zero. Settling the invoice moves the job to Paid.
"""

from __future__ import annotations

from collections.abc import Callable
from importlib import import_module
from typing import TYPE_CHECKING, cast

import frappe
from frappe import _
from frappe.utils import flt, get_url_to_form, getdate, nowdate
from rebuilds import stages
from rebuilds.util import alert, as_administrator

if TYPE_CHECKING:
	from typing import Protocol

	from erpnext.accounts.doctype.purchase_invoice.purchase_invoice import PurchaseInvoice
	from erpnext.accounts.doctype.purchase_invoice_item.purchase_invoice_item import PurchaseInvoiceItem
	from erpnext.accounts.doctype.sales_invoice.sales_invoice import SalesInvoice
	from erpnext.accounts.doctype.sales_invoice_item.sales_invoice_item import SalesInvoiceItem
	from frappe.contacts.doctype.contact.contact import Contact
	from frappe.model.document import Document
	from rebuilds.rebuilds.doctype.rebuild_job.rebuild_job import RebuildJob
	from rebuilds.rebuilds.doctype.rebuild_service.rebuild_service import RebuildService

	class PaymentReference(Protocol):
		"""The Payment Entry Reference columns ``payment_entry_submitted`` reads."""

		reference_doctype: str | None
		reference_name: str | None


CRM_MULTI_COMPANY = "crm_multi_company"
DEFAULT_CUSTOMER_GROUP = "All Customer Groups"
DEFAULT_TERRITORY = "All Territories"


def company_for(service: RebuildService, on: str) -> str:
	"""The company that bills the service on a date: its CRM Business's company that day, else its own."""
	if service.crm_business and CRM_MULTI_COMPANY in frappe.get_installed_apps():
		business_company = cast(
			"Callable[[str, object], str | None]",
			import_module("crm_multi_company.business").company_for,
		)
		company = business_company(service.crm_business, getdate(on))
		if company:
			return company
	return service.company


def bill(job: RebuildJob, service: RebuildService) -> None:
	"""Invoice the customer (with a payment request) and book the rebuilder's payable, once each."""
	on = nowdate()
	company = company_for(service, on)
	if not job.sales_invoice:
		# Intake links the Customer; a job made before that (or whose link was cleared) gets one now.
		customer = ensure_customer(job)
		invoice = make_sales_invoice(job, service, company, customer, on)
		job.db_set("sales_invoice", invoice.name)
		if invoice.docstatus == 1:
			job.db_set("payment_request", request_payment(job, service, invoice).name)
	if service.rebuilder and not job.purchase_invoice:
		job.db_set("purchase_invoice", make_payable(job, service, company, on).name)


def ensure_customer(job: RebuildJob) -> str:
	"""The job's Customer: the one already linked to a Contact with the job's email, else a new one."""
	if job.customer:
		return job.customer
	contact = cast("str | None", frappe.db.get_value("Contact Email", {"email_id": job.email}, "parent"))
	customer: str | None = None
	if contact:
		customer = cast(
			"str | None",
			frappe.db.get_value(
				"Dynamic Link",
				{"parenttype": "Contact", "parent": contact, "link_doctype": "Customer"},
				"link_name",
			),
		)
	if not customer:
		customer = new_customer(job)
		link_contact(job, contact, customer)
	job.db_set("customer", customer)
	return customer


def new_customer(job: RebuildJob) -> str:
	settings = frappe.get_cached_doc("Selling Settings")
	doc = frappe.get_doc(
		{
			"doctype": "Customer",
			"customer_name": job.customer_name,
			"customer_type": "Individual",
			"customer_group": settings.get("customer_group")
			or leaf("Customer Group", DEFAULT_CUSTOMER_GROUP),
			"territory": settings.get("territory") or leaf("Territory", DEFAULT_TERRITORY),
		}
	).insert(ignore_permissions=True)
	return str(doc.name)


def leaf(doctype: str, root: str) -> str:
	"""For a site with no Selling Settings default: the tree's first non-group entry (ERPNext refuses a group
	on a Customer), else its root."""
	return str(frappe.db.get_value(doctype, {"is_group": 0}, "name", order_by="lft asc") or root)


def link_contact(job: RebuildJob, contact: str | None, customer: str) -> None:
	if contact:
		doc = frappe.get_doc("Contact", contact)
	else:
		new_contact: Contact = cast(
			"Contact", frappe.get_doc({"doctype": "Contact", "first_name": job.customer_name})
		)
		new_contact.add_email(job.email, is_primary=True)
		if job.phone:
			new_contact.add_phone(job.phone, is_primary_phone=True)
		doc = new_contact
	doc.append("links", {"link_doctype": "Customer", "link_name": customer})
	doc.save(ignore_permissions=True)


def make_sales_invoice(
	job: RebuildJob, service: RebuildService, company: str, customer: str, on: str
) -> Document:
	invoice = frappe.new_doc("Sales Invoice")
	invoice.update(
		{
			"company": company,
			"customer": customer,
			"posting_date": on,
			"set_posting_time": 1,
			"due_date": on,
			"selling_price_list": service.selling_price_list,
			"currency": service.price_list_currency(),
			"contact_email": job.email,
			"remarks": _("Rebuild {0}: {1}").format(job.name, job.unit),
		}
	)
	invoice.append("items", {"item_code": job.tier_item, "qty": 1})
	if job.rush and service.rush_item:
		invoice.append("items", {"item_code": service.rush_item, "qty": 1})
	if flt(job.border_fees) and service.border_fee_item:
		invoice.append(
			"items", {"item_code": service.border_fee_item, "qty": 1, "rate": flt(job.border_fees)}
		)
	if flt(job.core_credit):
		invoice.set("apply_discount_on", "Grand Total")
		invoice.set("discount_amount", flt(job.core_credit))
	return finish(invoice, job, service, _("invoice"))


def make_payable(job: RebuildJob, service: RebuildService, company: str, on: str) -> Document:
	payable = frappe.new_doc("Purchase Invoice")
	payable.update(
		{
			"company": company,
			"supplier": service.rebuilder,
			"posting_date": on,
			"set_posting_time": 1,
			"bill_no": job.name,
			"bill_date": on,
			"buying_price_list": service.buying_price_list,
			"currency": frappe.db.get_value("Price List", service.buying_price_list, "currency")
			if service.buying_price_list
			else None,
			# An own-stock job has no customer; its remark names the unit's Item instead.
			"remarks": _("Rebuild {0}: {1} for {2}").format(
				job.name, job.unit, job.customer_name or job.item_code
			),
		}
	)
	payable.append("items", {"item_code": job.tier_item, "qty": 1})
	return finish(payable, job, service, _("rebuilder payable"))


def finish(doc: Document, job: RebuildJob, service: RebuildService, what: str) -> Document:
	"""Save the document with ERPNext filling it in, then submit it, or leave it a draft if anything is unpriced."""
	bill: SalesInvoice | PurchaseInvoice = cast("SalesInvoice | PurchaseInvoice", doc)
	bill.set_missing_values()
	doc.insert(ignore_permissions=True)
	items: list[SalesInvoiceItem | PurchaseInvoiceItem] = cast(
		"list[SalesInvoiceItem | PurchaseInvoiceItem]", doc.get("items") or []
	)
	unpriced = [str(row.item_code) for row in items if not flt(row.rate)]
	if unpriced:
		alert(
			service,
			_("Rebuild {0}: {1} left as a draft").format(job.name, what),
			_("{0} {1} has no price for {2}. Enter it and submit: {3}").format(
				doc.doctype, doc.name, ", ".join(unpriced), get_url_to_form(doc.doctype, str(doc.name))
			),
		)
		return doc
	doc.submit()
	return doc


def request_payment(job: RebuildJob, service: RebuildService, invoice: Document) -> Document:
	make_payment_request = cast(
		"Callable[..., Document]",
		import_module("erpnext.accounts.doctype.payment_request.payment_request").make_payment_request,
	)
	args: dict[str, object] = {
		"dt": invoice.doctype,
		"dn": invoice.name,
		"recipient_id": job.email,
		"submit_doc": 1,
		"return_doc": 1,
	}
	if service.payment_gateway_account:
		args["payment_gateway_account"] = service.payment_gateway_account
	return make_payment_request(**args)


def payment_entry_submitted(doc: Document, method: str | None = None) -> None:
	"""Move a job to Paid once a payment settles its invoice, however it was paid."""
	del method
	refs = cast("list[PaymentReference]", doc.get("references") or [])
	invoices = {str(row.reference_name) for row in refs if row.reference_doctype == "Sales Invoice"}
	apply_workflow = cast(
		"Callable[[Document, str], object]",
		import_module("frappe.model.workflow").apply_workflow,
	)
	for invoice in invoices:
		job = cast(
			"str | None",
			frappe.db.get_value(
				"Rebuild Job", {"sales_invoice": invoice, "status": stages.BILLING_STATE}, "name"
			),
		)
		if not job or flt(frappe.db.get_value("Sales Invoice", invoice, "outstanding_amount")) > 0:
			continue
		with as_administrator():
			apply_workflow(frappe.get_doc("Rebuild Job", job), stages.ACTION_MARK_PAID)
