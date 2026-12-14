// SPDX-License-Identifier: AGPL-3.0-or-later
// The jobs list shows how long each job has sat in its stage, counted from "In Stage Since".
// The title ("<job number> · <service> · <customer> · <subject>", the subject from rebuild_job_subject hooks) leads each row; frappe's extra ID column beside it
// was too narrow for the job number and clipped it to "RB-0000", so it is hidden.
frappe.listview_settings["Rebuild Job"] = {
	hide_name_column: true,
	formatters: {
		/**
		 * Days the job has sat in its stage, from its "In Stage Since" datetime.
		 * @param {string | null | undefined} value the job's stage_since, "YYYY-MM-DD HH:MM:SS"
		 * @returns {string}
		 */
		stage_since(value) {
			if (!value) {
				return "";
			}
			const days = frappe.datetime.get_day_diff(frappe.datetime.now_date(), value.slice(0, 10));
			return __("{0} d in stage", [days]);
		},
	},
};
