// SPDX-License-Identifier: AGPL-3.0-or-later
// The jobs list shows how long each job has sat in its stage, counted from "In Stage Since".
frappe.listview_settings["Rebuild Job"] = {
	formatters: {
		stage_since(value) {
			if (!value) {
				return "";
			}
			const days = frappe.datetime.get_day_diff(frappe.datetime.now_date(), value.slice(0, 10));
			return __("{0} d in stage", [days]);
		},
	},
};
