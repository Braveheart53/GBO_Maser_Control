---
title: Exactly what changed in ab_power_meter_monitor.py (GitHub 1.7.0 -> local 1.8.0)
date: 2026-12-04
compared: GitHub GBO_Maser_Control@09b6c3c AB_Power_Meter_Monitor_1.7.0/ab_power_meter_monitor.py (268,593 B) vs local 1.8.0
diffs: patch/0008-AB-monitor-1.7.1-five-site-meters.diff, patch/0009-AB-monitor-1.8.0-read-only-CSP-data-source.diff
---

# ab_power_meter_monitor.py: every change from 1.7.0 to 1.8.0

**Size of the change: 167 lines added, 6 lines removed, 10 hunks. Nothing in the existing logic was rewritten.**

The 6 removed lines are:

* the version line and the "Modified" date line;
* `__version__`;
* the IP-list header line and one IP line, both replaced by the 5-meter list;
* one `global` line, which was extended.

The web-page path (`fetch_table_html`, `parse_html_table`, retries, unreachable skip, identity check), the table dicts, outputs, RAM flush, GUI, exporter interface and `TABLE_NAMES` are untouched.

| # | Where (1.8.0 line numbers, approx.) | Change | Why |
|---|---|---|---|
| 1 | Header (lines 10-22) | Version 1.7.0 -> 1.8.0, Modified 2026-12-04 | semantic versioning |
| 2 | Revision history (≈ 353-376) | New entries for 1.7.1 and 1.8.0 | documentation |
| 3 | Optional imports (≈ 410-425) | `try: import ab_meter_reader as _abr; from ab_meter_reader.compare import compare_rows` with an `except ImportError` fallback that sets both to `None` | Without the package the monitor runs exactly as 1.7 (web). |
| 4 | `__version__` (≈ 448) | `"1.8.0"` | |
| 5 | `IP_LIST` (≈ 577-590) | **`10.16.130.50, .51, .52, .53, .54`**. GitHub had `.51, .54`, your 2026-12-03 edit. | five site meters; dead meters are skipped quickly (1.6.3 rule) |
| 6 | New settings block "Data source (1.8.0)" before "Polling / timing" | `DATA_SOURCE = os.environ.get("AB_DATA_SOURCE", "csp")`, `CSP_PORT = 2222`, `CSP_TIMEOUT_SEC = 5.0`, `CSP_INTERVAL_SEC = 0.1`, `CSP_FALLBACK_TO_WEB = 1`, `CSP_MAP_PATH = ""` | choose the source; the environment variable reaches the exporter without changing it |
| 7 | New section "CSP SOURCE" before `poll_all_devices` (≈ 1125-1210) | New functions: `data_source()`, `_csp_reader(ip)` (one reader per meter), `close_csp_readers()` (registered with `atexit`), `rows_to_table(rows, table_name, ip, page)`, `_web_row_texts(html)` and `_shadow_log(...)` | `rows_to_table` builds **the same dict as `parse_html_table`**: `_meta` with the same 5 keys, plus `#N`, `#N_value` and `#N_unit`, with the unit from the monitor's own `infer_unit()` |
| 8 | `poll_all_devices` -> `_poll_ip` (≈ 1273-1320) | Before the page loop, in csp/shadow mode: get the meter's reader, close its socket and start a fresh poll. Inside the loop, in csp mode: `parsed = rows_to_table(reader.page_rows(page), ...)`, store it, count it as OK, `continue`. On any CSP error: log a warning, set `reader = None` for the rest of this poll and **fall through to the unchanged web code** (or file the page as failed if `CSP_FALLBACK_TO_WEB = 0`). | read-only data-table reads, with a per-page web fallback |
| 9 | After the web page is parsed (≈ 1343) | In shadow mode only: compare the page's raw web texts with the CSP rows and append the verdicts to `logs/shadow_<date>.csv` | verification before switching |
| 10 | Command line (≈ 5440-5470) | New option `--data-source {csp,web,shadow}`; `DATA_SOURCE` added to the `global` line and set from the option | |

**Behaviour that did NOT change:**

* page order and the one-meter-one-thread rule;
* the retries, timeouts and unreachable skip of the web path;
* the 1.6.5 reported-IP identity check, which now runs on the CSP N12 rows too;
* `__poll_meta__`;
* every writer (CSV, MD, vszh5, FITS, XLSX);
* the RAM flush;
* the GUI;
* `ab_prometheus_exporter.py`, the Grafana JSON and `prometheus.yml`.

**Default behaviour change:** with `ab_meter_reader/` next to the script, the default source is `csp`. Following the 2026-12-04 decision (shadow first), start the production host with `AB_DATA_SOURCE=shadow` or `--data-source shadow`. `AB_DATA_SOURCE=web` restores exactly the 1.7 behaviour.

**New files next to the script** (not part of the script itself):

* `ab_meter_reader/` (read-only package);
* `tests/test_reader_readonly.py`, `tests/test_csp_source.py`;
* `README.md` / `README.pdf` with a "What changed in 1.8.0" section;
* the two patch files.

**Tests on Python 3.7.12:** every existing monitor test passes unchanged, together with the new ones.
