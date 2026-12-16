// SPDX-License-Identifier: AGPL-3.0-or-later
// Rebuild Job form: an own-stock job's Serial No picker offers only serials of the job's Item, and of its Warehouse
// once one is set, so the unit picked is one the job can actually take out of stock.

/**
 * The Rebuild Job fields the picker reads.
 * @typedef {FrappeDoc & {
 *   readonly item_code?: string | null,
 *   readonly warehouse?: string | null,
 * }} RebuildJob
 */

/**
 * Filters for the Serial No picker: the job's Item and Warehouse, each only once it is set.
 * @param {RebuildJob} job
 * @returns {Record<string, FrappeFilterValue>}
 */
function serial_filters(job) {
	/** @type {Record<string, FrappeFilterValue>} */
	const filters = {};
	if (job.item_code) {
		filters.item_code = job.item_code;
	}
	if (job.warehouse) {
		filters.warehouse = job.warehouse;
	}
	return filters;
}

frappe.ui.form.on("Rebuild Job", {
	/** @param {FrappeForm<RebuildJob>} frm */
	setup(frm) {
		frm.set_query("serial_no", () => ({ filters: serial_filters(frm.doc) }));
	},
});
