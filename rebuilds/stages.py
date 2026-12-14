# SPDX-License-Identifier: AGPL-3.0-or-later
"""The rebuild job's stages and the moves between them (pure; no Frappe).

The same table drives the native Workflow that ``install.ensure`` writes and the side effects a job runs
when it enters a stage, so the two can't drift apart.
"""

from __future__ import annotations

from dataclasses import dataclass

REQUESTED = "Requested"
RECEIVED = "Received"
PRE_TESTED = "Pre-tested"
HANDED_OFF = "Handed Off"
RECEIVED_BACK = "Received Back"
POST_TESTED = "Post-tested"
PAID = "Paid"
SHIPPED = "Shipped"
# Own stock only: the refurbished unit is approved, then goes back into stock at its new value.
APPROVED = "Approved"
RETURNED_TO_STOCK = "Returned to Stock"
NO_FIX = "No Fix"
CANCELLED = "Cancelled"

STATES: tuple[str, ...] = (
	REQUESTED,
	RECEIVED,
	PRE_TESTED,
	HANDED_OFF,
	RECEIVED_BACK,
	POST_TESTED,
	PAID,
	SHIPPED,
	APPROVED,
	RETURNED_TO_STOCK,
	NO_FIX,
	CANCELLED,
)

# Where a job's unit comes from (Rebuild Job `source`): a customer's, or the company's own stock.
CUSTOMER = "Customer"
OWN_STOCK = "Own Stock"

# Workflow State indicator styles (Frappe's Workflow State "style" options).
STYLES: dict[str, str] = {
	REQUESTED: "Info",
	RECEIVED: "Primary",
	PRE_TESTED: "Primary",
	HANDED_OFF: "Warning",
	RECEIVED_BACK: "Primary",
	POST_TESTED: "Warning",
	PAID: "Success",
	SHIPPED: "Success",
	APPROVED: "Primary",
	RETURNED_TO_STOCK: "Success",
	NO_FIX: "Danger",
	CANCELLED: "Inverse",
}

ACTION_RECEIVE = "Receive"
ACTION_PRE_TEST = "Pre-test"
ACTION_HAND_OFF = "Hand Off"
ACTION_RECEIVE_BACK = "Receive Back"
ACTION_PASS = "Pass Post-test"
ACTION_NO_FIX = "No Fix"
ACTION_MARK_PAID = "Mark Paid"
ACTION_SHIP = "Ship"
ACTION_CANCEL = "Cancel Request"
ACTION_APPROVE = "Approve"
ACTION_RETURN_TO_STOCK = "Return to Stock"

# Workflow transition conditions (Frappe evaluates them against the job as `doc`).
IF_CUSTOMER = f'doc.source != "{OWN_STOCK}"'
IF_OWN_STOCK = f'doc.source == "{OWN_STOCK}"'


@dataclass(frozen=True)
class Transition:
	state: str
	action: str
	next_state: str
	condition: str | None = None


TRANSITIONS: tuple[Transition, ...] = (
	Transition(REQUESTED, ACTION_RECEIVE, RECEIVED),
	Transition(REQUESTED, ACTION_CANCEL, CANCELLED),
	Transition(RECEIVED, ACTION_PRE_TEST, PRE_TESTED),
	Transition(PRE_TESTED, ACTION_HAND_OFF, HANDED_OFF),
	Transition(PRE_TESTED, ACTION_NO_FIX, NO_FIX),
	Transition(HANDED_OFF, ACTION_RECEIVE_BACK, RECEIVED_BACK),
	Transition(RECEIVED_BACK, ACTION_PASS, POST_TESTED),
	Transition(RECEIVED_BACK, ACTION_NO_FIX, NO_FIX),
	Transition(POST_TESTED, ACTION_MARK_PAID, PAID, IF_CUSTOMER),
	Transition(PAID, ACTION_SHIP, SHIPPED, IF_CUSTOMER),
	Transition(NO_FIX, ACTION_SHIP, SHIPPED, IF_CUSTOMER),
	Transition(POST_TESTED, ACTION_APPROVE, APPROVED, IF_OWN_STOCK),
	Transition(APPROVED, ACTION_RETURN_TO_STOCK, RETURNED_TO_STOCK, IF_OWN_STOCK),
	Transition(NO_FIX, ACTION_RETURN_TO_STOCK, RETURNED_TO_STOCK, IF_OWN_STOCK),
)

ACTIONS: tuple[str, ...] = tuple(dict.fromkeys(t.action for t in TRANSITIONS))

# Entering this stage bills the job: the customer's invoice with its payment link, and the rebuilder's
# payable. A unit that can't be fixed never reaches it, so it is neither invoiced nor paid for. An own-stock job
# gets only the payable here, and a Quality Inspection that must be accepted before the unit is approved.
BILLING_STATE = POST_TESTED


def next_state(state: str, action: str) -> str | None:
	"""The stage ``action`` moves a job in ``state`` to, or None if the move doesn't exist."""
	for transition in TRANSITIONS:
		if transition.state == state and transition.action == action:
			return transition.next_state
	return None


def actions_from(state: str) -> list[str]:
	return [t.action for t in TRANSITIONS if t.state == state]
