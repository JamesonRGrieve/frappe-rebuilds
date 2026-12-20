# SPDX-License-Identifier: AGPL-3.0-or-later
"""Billing's other paths on the real test DB: the billing company from a CRM Business, billing once only, the
job's Customer found or made (contacts with and without one, a site with no Selling Settings defaults), the
service's own Payment Gateway Account, and payments that must not move a job to Paid."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast
from unittest.mock import patch

import frappe
from frappe.utils import nowdate
from rebuilds import billing, stages
from rebuilds.rebuilds.doctype.rebuild_job.test_rebuild_job import RebuildFixtures, name_of, unique

if TYPE_CHECKING:
	from frappe.contacts.doctype.contact.contact import Contact
	from frappe.model.document import Document

PAST = "2020-01-01"


class TestRebuildBilling(RebuildFixtures):
	def business(self, company: str, valid_to: str | None = None) -> str:
		return name_of(
			frappe.get_doc(
				{
					"doctype": "CRM Business",
					"business_name": unique("Business"),
					"companies": [{"company": company, "valid_to": valid_to}],
				}
			).insert(ignore_permissions=True)
		)

	def test_the_crm_business_names_the_billing_company(self) -> None:
		other = cast("str", frappe.db.get_value("Company", {"name": ["!=", self.company]}, "name"))
		self.assertTrue(other)
		self.change_service(crm_business=self.business(other))
		self.assertEqual(billing.company_for(self.service, nowdate()), other)
		self.change_service(crm_business=self.business(other, valid_to=PAST))
		self.assertEqual(billing.company_for(self.service, nowdate()), self.company)

	def test_a_job_is_billed_once(self) -> None:
		doc = self.to_post_tested(name_of(self.request()))
		billed = (doc.customer, doc.sales_invoice, doc.payment_request, doc.purchase_invoice)
		billing.bill(doc, self.service)
		doc.reload()
		self.assertEqual((doc.customer, doc.sales_invoice, doc.payment_request, doc.purchase_invoice), billed)
		self.assertEqual(frappe.db.count("Purchase Invoice", {"bill_no": doc.name}), 1)

	def test_a_job_that_names_its_customer_keeps_it(self) -> None:
		job = self.request()
		customer = billing.new_customer(job)
		job.customer = customer
		self.assertEqual(billing.ensure_customer(job), customer)

	def test_a_returning_customer_is_linked_at_intake(self) -> None:
		email = f"{frappe.generate_hash(length=8)}@example.com"
		first = self.request(email=email)
		self.assertTrue(first.customer)
		self.assertEqual(self.request(email=email).customer, first.customer)
		self.assertEqual(billing.ensure_customer(first), first.customer)

	def test_a_contact_without_a_customer_gets_one(self) -> None:
		email = f"{frappe.generate_hash(length=8)}@example.com"
		contact: Contact = cast("Contact", frappe.get_doc({"doctype": "Contact", "first_name": "Walk-in"}))
		contact.add_email(email, is_primary=True)
		contact.insert(ignore_permissions=True)
		customer = billing.ensure_customer(self.request(email=email))
		links = frappe.get_doc("Contact", name_of(contact)).links
		self.assertEqual([(row.link_doctype, row.link_name) for row in links], [("Customer", customer)])

	def test_a_new_customer_on_a_site_with_no_selling_defaults(self) -> None:
		frappe.db.set_single_value("Selling Settings", {"customer_group": None, "territory": None})
		frappe.clear_document_cache("Selling Settings", "Selling Settings")
		email = f"{frappe.generate_hash(length=8)}@example.com"
		customer = billing.ensure_customer(self.request(email=email, phone="+1 403 555 0100"))
		group, territory = cast(
			"tuple[str, str]", frappe.db.get_value("Customer", customer, ["customer_group", "territory"])
		)
		self.assertEqual(frappe.db.get_value("Customer Group", group, "is_group"), 0)
		self.assertTrue(territory)
		contact_name = cast("str", frappe.db.get_value("Contact Email", {"email_id": email}, "parent"))
		self.assertEqual(frappe.db.get_value("Contact", contact_name, "phone"), "+1 403 555 0100")

	def test_the_services_gateway_account_takes_the_payment(self) -> None:
		self.service.payment_gateway_account = "Rebuilds Gateway"
		invoice: Document = cast("Document", frappe._dict(doctype="Sales Invoice", name="ACC-SINV-REBUILDS"))
		target = "erpnext.accounts.doctype.payment_request.payment_request.make_payment_request"
		with patch(target, return_value="request") as make:
			self.assertEqual(billing.request_payment(self.request(), self.service, invoice), "request")
		self.assertEqual(make.call_args.kwargs["payment_gateway_account"], "Rebuilds Gateway")

	def test_payments_that_dont_settle_a_billed_job_leave_it(self) -> None:
		doc = self.to_post_tested(name_of(self.request()))
		payment: Document = cast(
			"Document",
			frappe._dict(
				references=[
					frappe._dict(reference_doctype="Purchase Invoice", reference_name=doc.purchase_invoice),
					frappe._dict(reference_doctype="Sales Invoice", reference_name="ACC-SINV-NO-JOB"),
					frappe._dict(reference_doctype="Sales Invoice", reference_name=doc.sales_invoice),
				]
			),
		)
		billing.payment_entry_submitted(payment)
		self.assertEqual(frappe.db.get_value("Rebuild Job", doc.name, "status"), stages.POST_TESTED)
