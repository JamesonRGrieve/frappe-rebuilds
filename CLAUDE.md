# frappe-rebuilds — Agent Operating Guide

AGPL-3.0-or-later Frappe v16 app (package `rebuilds`): rebuild requests → Rebuild Job through a native
Workflow → Sales Invoice + Payment Request + rebuilder Purchase Invoice. Generic for any rebuild service;
built first for 3S Hub's ECU/DCC rebuilds (Deck board 4, card 313). The SOPs (Zephyrex SOP → ERPNext &
Public Sites) are the standard; this file adds repo specifics only.

## Layout

- `stages.py` (pure): stage names, transitions, the billing stage. The Workflow, the Select options on
  Rebuild Job `status` and Rebuild Stage Email `stage`, and the side effects all follow it; a test fails
  if the Select options drift from it.
- `install.py`: role, Workflow States, Workflow Action Masters and the Workflow, created if missing on
  install and migrate (never overwritten).
- `jobs.py`: the job's subject (what it is for) from other apps' `rebuild_job_subject` hooks, request preparation (unit → tier Item, quote, shipping instructions, forged fields cleared),
  the instant reply, CRM lead and alert, and what entering a stage does.
- `billing.py`: Customer/Contact, Sales Invoice, Payment Request, Purchase Invoice, and the Payment Entry
  hook that moves a job to Paid.
- `own_stock.py`: own-stock refurbishment (`source` Own Stock): transfers to and from the service's
  refurbishment warehouse, the In Process Quality Inspection, approval by the service's approver role, and the
  return's additional costs (the rebuilder payable plus `rebuild_own_stock_costs` hooks) that raise the unit's
  valuation. ERPNext allows a Landed Cost Voucher only on Manufacture/Repack Stock Entries, so none is used.
- `util.py`: `as_administrator()` (requests arrive as Guest), sender and alert helpers.

## Rules

- Every ERPNext document is written inside `as_administrator()`, after the app's own checks.
- Nothing is billed at zero: an unpriced line leaves the document a draft and alerts a person.
- A no-fix unit never reaches the billing stage.
- No vehicle fields here (audit rule 5): the vehicle is rebuilds_vehicles' rbv_ fields, and it names the job's
  subject through `rebuild_job_subject = ["<dotted path>"]`, a function of the job returning a label or None.
- Builds, lint and tests run on a runner lane granted by Chief of Staff, never on the desktop.

## Testing

The gate is `tools/ci.sh` (copied from frappe-new-home-warranty's reference; only its knob block is ours),
held to the Frappe App Testing Standard: lint, install at prod's pins with crm, public_site_router and
crm_multi_company as DEPS, migrate twice, every test with 100% line and branch coverage, clean uninstall.
Forgejo runs it on every push (`.forgejo/workflows/ci.yml`); on a build runner it runs in place under a
Chief of Staff GO with `tools/runner-ci.sh <sha> <result dir>` from this main checkout. `RebuildFixtures`
in `test_rebuild_job.py` holds the shared fixtures for every test module (and for apps that build on this one).
