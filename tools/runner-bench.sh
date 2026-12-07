#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# One job on a build runner: a throwaway ERPNext v16 bench at production's versions (MariaDB, Redis, the
# store's prod-parity ERPNext + payments image) with this checkout installed as an app on a fresh site, the
# app's test suite run, everything removed. Follows Zephyrex SOP → Build Runner Budget for rootless Podman on
# the runner CTs: a per-job root and runroot on the local /tmp, --network=host, ports from the granted block.
# Adapted from frappe-partout's tools/runner-bench.sh.
#
#   LANE="12 13" PORT_BASE=<first granted port> tools/runner-bench.sh <result dir>
#
# LANE is the granted lane, or several joined ("12 13"); cores come from /var/cache/runner/bin/lane-cores.
# PORT_BASE is the first granted port: MariaDB on PORT_BASE, Redis on PORT_BASE+1. Images are `podman load`ed
# from the store's prebuilt sets (IMAGE_ARCHIVES), each only once its .DONE marker exists; ERPNEXT_IMAGE names
# the bench image inside them. EXTRA_APPS installs more apps before rebuilds (default: payments, baked into
# the image), each `name=/local/checkout`, `name=git:<url>@<commit>` or `name=baked`. TEST_MODULES lists
# `app:module` pairs ("app:" runs the app's whole suite; default: all of rebuilds). The summary and the full
# log are written to <result dir>. Run it under `setsid -w`.
main() {
	set -uo pipefail
	local root result port_base job podman_root run_root db redis bench site
	# APP_ROOT names the checkout when this script runs from a per-run copy (Runner Lessons: never execute a
	# script on NFS while it may change).
	root="${APP_ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
	result="${1:?usage: PORT_BASE=<first granted port> $0 <result dir>}"
	port_base="${PORT_BASE:?PORT_BASE is the first port of the granted block}"
	job="rebuilds-bench-$$"
	podman_root="/var/tmp/$job/root"
	run_root="/var/tmp/$job/run"
	db="$job-db"
	redis="$job-redis"
	bench="$job-bench"
	site="rebuilds.test"
	local db_port="$port_base" redis_port=$((port_base + 1))
	# ERPNEXT_IMAGE names the bench image inside IMAGE_DIR's archives, for a set built on top of ERPNext
	# (the shared payments image, say).
	local erpnext_image="${ERPNEXT_IMAGE:-localhost/erpnext-prod:v16.50.0-f2871914-pcca07d9}"
	local db_image="docker.io/library/mariadb:11.8"
	local redis_image="docker.io/library/redis:7-alpine"
	local db_root_password="bench-root" admin_password="bench-admin"
	local image_dir="${IMAGE_DIR:-/var/cache/runner/images/erpnext-v16.50.0-frappe-v16.51.1-payments-cca07d9}"
	local lane="${LANE:?LANE is the granted lane number}"
	local db_ready_attempts=120
	local watchdog_seconds="${WATCHDOG_SECONDS:-0}"
	local app_dir="/home/frappe/frappe-bench/apps/rebuilds"
	local extra_apps="${EXTRA_APPS-payments=baked}"
	local test_modules="${TEST_MODULES:-rebuilds:}"
	# Run on the granted lane's cores only; a lane the cpuset no longer has stops the job.
	# LANE may join several lanes ("1 2"); every one must be in the cpuset.
	local cores="" one n
	for n in $lane; do
		one="$(/var/cache/runner/bin/lane-cores "$n")" || { echo "lane $n is not in this runner's cpuset" >&2; return 1; }
		cores="${cores:+$cores,}$one"
	done
	taskset -cp "$cores" $$ >/dev/null || return 1
	mkdir -p "$result" "/var/tmp/$job/tmp"
	# Podman state, images and temp files go on local disk (/var/tmp, zfs on 58137): /tmp there is tmpfs, so
	# anything staged in it counts against the job's memory cap (a 6 GB image set was OOM-killed at 8G),
	# and /var/cache/runner is NFS (Runner Lessons).
	export TMPDIR="/var/tmp/$job/tmp"
	local log="$result/bench.log" summary="$result/summary.txt"
	: >"$log"
	: >"$summary"

	p() { podman --root "$podman_root" --runroot "$run_root" "$@"; }
	in_bench() { p exec -i -w /home/frappe/frappe-bench "$bench" "$@"; }
	step() {
		local name="$1"
		shift
		echo "== $name" >>"$log"
		"$@" >>"$log" 2>&1
		local status=$?
		echo "$name: exit $status" >>"$summary"
		return "$status"
	}
	# The job's names are locals of main, so clean-up runs inside main: at its end, or from the TERM/INT
	# trap while main is still running. An EXIT trap would run after main returned, with them gone.
	local watchdog="" cleaned=0
	cleanup() {
		[ "$cleaned" = 1 ] && return 0
		cleaned=1
		local errors=0
		if [ -n "$watchdog" ]; then
			pkill -P "$watchdog" >/dev/null 2>&1
			kill "$watchdog" >/dev/null 2>&1
		fi
		p rm -af >/dev/null 2>&1 || errors=$((errors + 1))
		podman unshare umount -R "$podman_root" >/dev/null 2>&1 || true
		podman unshare rm -rf "/var/tmp/$job" >/dev/null 2>&1 || rm -rf "/var/tmp/$job" >/dev/null 2>&1 || errors=$((errors + 1))
		[ -d "/var/tmp/$job" ] && errors=$((errors + 1))
		echo "cleanup errors: $errors" >>"$summary"
	}
	trap 'cleanup; exit 143' TERM INT
	# An optional sweep of the job's containers after WATCHDOG_SECONDS, so the clean-up still runs inside it.
	if [ "$watchdog_seconds" -gt 0 ]; then
		(sleep "$watchdog_seconds" && echo "watchdog: limit reached" >>"$summary" && p rm -af >/dev/null 2>&1) &
		watchdog=$!
	fi

	# A checkout's working tree (tracked and untracked files, nothing ignored) as an app in the bench.
	copy_tree() {
		local source="$1" target="$2"
		p exec -u root "$bench" mkdir -p "$target"
		git -C "$source" ls-files -z --cached --others --exclude-standard \
			| tar -C "$source" --null -T - -cf - \
			| p exec -i -u root "$bench" tar -C "$target" -xf -
		# By the frappe user's ids: some images (the prod-parity set) have no `frappe` group.
		p exec -u root "$bench" sh -c 'chown -R "$(id -u frappe):$(id -g frappe)" "$1"' _ "$target"
	}
	copy_app() { copy_tree "$root" "$app_dir"; }
	add_app() {
		local name="$1"
		in_bench ./env/bin/python -m pip install --quiet -e "apps/$name" &&
			in_bench bash -c "grep -qx $name sites/apps.txt || printf '\\n$name\\n' >> sites/apps.txt"
	}
	extras() {
		local entry name source url commit
		for entry in $extra_apps; do
			name="${entry%%=*}"
			source="${entry#*=}"
			if [ "$source" = "baked" ]; then
				# Already in the image's apps/ and env; only sites/ (a volume) lacks it.
				in_bench bash -c "grep -qx $name sites/apps.txt || printf '\\n$name\\n' >> sites/apps.txt" &&
					in_bench bench --site "$site" install-app "$name" || return 1
				continue
			elif [ "${source#git:}" != "$source" ]; then
				url="${source#git:}"
				commit="${url##*@}"
				url="${url%@*}"
				in_bench git clone --quiet "$url" "apps/$name" && in_bench git -C "apps/$name" checkout --quiet "$commit" || return 1
			else
				copy_tree "$source" "/home/frappe/frappe-bench/apps/$name" || return 1
			fi
			add_app "$name" && in_bench bench --site "$site" install-app "$name" || return 1
		done
	}
	wait_db() {
		local attempt
		for attempt in $(seq "$db_ready_attempts"); do
			if p exec "$db" mariadb-admin ping -h 127.0.0.1 -P "$db_port" --protocol=tcp -uroot \
				-p"$db_root_password" --silent >/dev/null 2>&1; then
				return 0
			fi
			sleep 1
		done
		echo "MariaDB never became ready" >&2
		return 1
	}
	# Images come from the runner store's prebuilt archive set, never pulled per job.
	# IMAGE_ARCHIVES, when set, names the archives to load (from any published set); else every *.tar in
	# IMAGE_DIR. Each archive's set must carry its .DONE marker.
	images() {
		local archive loaded=0 archives=()
		if [ -n "${IMAGE_ARCHIVES:-}" ]; then
			read -r -a archives <<<"$IMAGE_ARCHIVES"
		else
			archives=(/var/cache/runner/images/mariadb-11.8-redis-7/*.tar "$image_dir"/*.tar)
		fi
		for archive in "${archives[@]}"; do
			[ -f "$(dirname "$archive")/.DONE" ] || { echo "no .DONE beside $archive" >&2; return 1; }
			[ -f "$archive" ] || { echo "missing archive $archive" >&2; return 1; }
			p load -q -i "$archive" || return 1
			loaded=$((loaded + 1))
		done
		echo "archives loaded: $loaded"
		local image
		for image in "$erpnext_image" "$db_image" "$redis_image"; do
			p image exists "$image" || { echo "missing after load: $image" >&2; return 1; }
		done
	}
	start() {
		p run -d --name "$db" --network=host -e MARIADB_ROOT_PASSWORD="$db_root_password" "$db_image" \
			--port="$db_port" --bind-address=127.0.0.1 --character-set-server=utf8mb4 \
			--collation-server=utf8mb4_unicode_ci --skip-character-set-client-handshake || return 1
		p run -d --name "$redis" --network=host "$redis_image" redis-server --port "$redis_port" --bind 127.0.0.1 --save "" || return 1
		p run -d --name "$bench" --network=host --entrypoint sleep "$erpnext_image" infinity || return 1
		wait_db
	}
	# sites/ is a volume, so the image's built assets (and assets.json, which Frappe reads to inline the
	# email stylesheet) are not under sites/assets until linked. Without the link every frappe.sendmail
	# fails in get_assets_json() (SOP: Frappe App Test Bench Gotchas).
	link_assets() {
		in_bench bash -c 'if [ ! -e sites/assets/assets.json ]; then
			for dir in /home/frappe/frappe-bench/assets /home/frappe/frappe-bench/apps/frappe/frappe/public/dist; do
				[ -e "$dir/assets.json" ] || continue
				if [ -d sites/assets ] && [ ! -L sites/assets ]; then
					ln -sf "$dir"/assets*.json sites/assets/
				else
					ln -sfn "$dir" sites/assets
				fi
				break
			done
		fi
		ls -lL sites/assets/assets.json' || {
			echo "no built assets.json in the image; candidates:" >&2
			in_bench timeout 30 find /home/frappe/frappe-bench -maxdepth 5 -name assets.json -not -path "*/node_modules/*" >&2
			return 1
		}
	}
	install() {
		copy_app || return 1
		link_assets || return 1
		in_bench bench set-config -g db_host 127.0.0.1 &&
			in_bench bench set-config -gp db_port "$db_port" &&
			in_bench bench set-config -g redis_cache "redis://127.0.0.1:$redis_port/0" &&
			in_bench bench set-config -g redis_queue "redis://127.0.0.1:$redis_port/1" &&
			in_bench bench set-config -g redis_socketio "redis://127.0.0.1:$redis_port/2" &&
			add_app rebuilds &&
			in_bench bench new-site "$site" --db-host 127.0.0.1 --db-port "$db_port" \
				--mariadb-root-password "$db_root_password" --admin-password "$admin_password" \
				--mariadb-user-host-login-scope='%' --install-app erpnext &&
			extras &&
			in_bench bench --site "$site" install-app rebuilds &&
			in_bench bench --site "$site" set-config allow_tests true
	}
	modules() {
		local pair status=0
		for pair in $test_modules; do
			echo "-- ${pair#*:}"
			# "app:" (no module) runs the app's whole suite.
			if [ -n "${pair#*:}" ]; then
				in_bench bench --site "$site" run-tests --app "${pair%%:*}" --module "${pair#*:}" || status=1
			else
				in_bench bench --site "$site" run-tests --app "${pair%%:*}" || status=1
			fi
		done
		return "$status"
	}

	local failed=0
	step images images || failed=1
	[ "$failed" = 0 ] && { step start start || failed=1; }
	[ "$failed" = 0 ] && { step install install || failed=1; }
	if [ "$failed" = 0 ]; then
		step modules modules || failed=1
	fi
	cleanup
	echo "result: $([ "$failed" = 0 ] && echo PASS || echo FAIL)" >>"$summary"
	# The suites' own last lines, so the summary survives a long log.
	grep -E "^(Ran |OK|FAILED)" "$log" | tail -6 >>"$summary"
	cat "$summary"
	return "$failed"
}
main "$@"
