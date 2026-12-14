# SPDX-License-Identifier: AGPL-3.0-or-later
from frappe.model.document import Document


class RebuildStageEmail(Document):
	# begin: auto-generated types
	# This code is auto-generated. Do not modify anything in this block.

	from typing import TYPE_CHECKING

	if TYPE_CHECKING:
		from frappe.types import DF

		email_template: DF.Link
		parent: DF.Data
		parentfield: DF.Data
		parenttype: DF.Data
		stage: DF.Literal[
			"Requested",
			"Received",
			"Pre-tested",
			"Handed Off",
			"Received Back",
			"Post-tested",
			"Paid",
			"Shipped",
			"Approved",
			"Returned to Stock",
			"No Fix",
			"Cancelled",
		]
	# end: auto-generated types
