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
- `jobs.py`: request preparation (unit → tier Item, quote, shipping instructions, forged fields cleared),
  the instant reply, CRM lead and alert, and what entering a stage does.
- `billing.py`: Customer/Contact, Sales Invoice, Payment Request, Purchase Invoice, and the Payment Entry
  hook that moves a job to Paid.
- `util.py`: `as_administrator()` (requests arrive as Guest), sender and alert helpers.

## Rules

- Every ERPNext document is written inside `as_administrator()`, after the app's own checks.
- Nothing is billed at zero: an unpriced line leaves the document a draft and alerts a person.
- A no-fix unit never reaches the billing stage.
- Builds, lint and tests run on a runner lane granted by Chief of Staff, never on the desktop.

## Testing

`tools/runner-bench.sh` is one job on a granted runner lane (rootless Podman, the store's prod-parity ERPNext v16.50.0 + frappe v16.51.1 + payments image): it installs this checkout on a fresh site and runs `bench run-tests --app rebuilds`. Lint: `uvx ruff format --check . && uvx ruff check .`
