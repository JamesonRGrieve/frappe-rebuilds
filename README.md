# frappe-rebuilds

Rebuild jobs for Frappe v16 / ERPNext: a customer asks for a unit to be rebuilt, gets an instant reply
with a job number, a price and shipping instructions, and the job moves through its stages to an invoice
with a payment link and a booked payable to whoever does the rebuild. It works for any rebuild service
(ECUs, DCCs, gearboxes, …): everything specific to a business is configuration, not code.

It leans on ERPNext's own wiring wherever it can:

- **Request form:** a native **Web Form** on Rebuild Job, so a site's existing form protection (e.g.
  public_site_router's Turnstile) covers it. Web Forms prefill from the URL (`?unit=DCC`), so each product
  page links to the form with its unit filled in.
- **Stages:** a native **Workflow** on Rebuild Job, created at install from `rebuilds/stages.py`:
  Requested → Received → Pre-tested → Handed Off → Received Back → Post-tested → Paid → Shipped, with
  *No Fix* (from Pre-tested or Received Back, then Shipped) and *Cancelled* (from Requested). Transitions
  belong to the **Rebuilds Manager** role. Once created, the Workflow is the site's to adjust.
- **Customer emails:** native **Email Templates**, one per stage, chosen on the Rebuild Service and sent
  from its Email Account. The template sees the job's fields plus `service_name` and `quoted_price_text`.
- **Prices:** native **Item Prices**. Each unit maps to a tier Item; the selling price list prices it for
  the customer (and the rush Item), the buying price list holds the rebuilder's cut.
- **Billing at Post-tested:** a **Sales Invoice** (tier, rush, border fees; core credit as a discount)
  under the company that bills the service that day (its CRM Business's company with crm_multi_company,
  else the service's company), a **Payment Request** that ERPNext emails with the pay link of the
  company's default **Payment Gateway Account** (or the service's own), and a **Purchase Invoice** to the
  rebuilder. Any payment provider installed as an ERPNext gateway works unchanged.
- **Paid:** submitting the **Payment Entry** that settles the invoice (a gateway's, or one entered by
  hand) moves the job to Paid.
- A unit that can't be fixed is neither invoiced nor paid for.
- Anything unpriced (a tier with no Item Price, a rebuilder cut not on the buying list) is left as a
  draft and the service's alert addresses are emailed; nothing is billed at zero.
- With Frappe CRM installed, each request also makes a **CRM Lead** (source Website, the service's Public
  Site), so the customer's history stays in the CRM.

## Setting up a service

1. Items for each tier, rush and border fees; Item Prices on a selling and a buying price list.
2. The rebuilder as a Supplier.
3. Email Templates for the stages that email the customer (at least Requested, the instant reply).
4. A **Rebuild Service**: company (and CRM Business), Email Account, alert addresses, price lists, the
   units and their tier Items, shipping instructions per country (one row with no country for the rest),
   and the stage emails.
5. A Web Form on Rebuild Job with the request fields (service as a hidden default).

## Testing

`bench --site <site> run-tests --app rebuilds` on a bench running prod's frappe and erpnext commits;
`tools/runner-bench.sh` runs it on a build runner's throwaway podman bench.
The tests subclass `ERPNextTestSuite` and cover a Guest request, the full stage flow through invoice,
payment request, payable and payment, the no-fix path and an unpriced payable.

License: AGPL-3.0-or-later.
