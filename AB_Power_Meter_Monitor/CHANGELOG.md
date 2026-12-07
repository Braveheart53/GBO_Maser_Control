---
doc_title: AB Power Meter Monitor - change history
version: 1.9.2
date: 2026-12-07
---

# AB Power Meter Monitor - change history

Newest first. These sections were moved out of `README.md` on 2026-12-07 so that the README stays a quick start and reference; the text is unchanged. The release bundles and their contents are listed in `BUNDLE_MANIFEST.txt`.


## Exporter 0.3.0 / Grafana builder 0.1.0 (2026-12-07, monitor unchanged at 1.9.2)

* `ab_prometheus_exporter.py` 0.3.0 exports `ab_meter_info{ip, name}` (constant 1) with the monitor's `METER_NAMES`, the same names as the admin tool and the monitor tabs. Existing series and labels are unchanged.
* `ab_grafana_dashboard.py` 0.1.0 titles each meter row "Meter 10.16.130.51  GBT" by default, the same as the admin tool's meter list; `--names` still overrides single meters.
* Both use the monitor's `IP_LIST` (.50 to .54), the same five meters as the admin tool's `SITE_METERS`.
* Templates: `ab-exporter.service` 1.3.0, `abmeter.service` 1.3.0, `ab-exporter-once.service` 0.0.3 and both Windows exporter `.bat` files 0.0.2 set `AB_DATA_SOURCE=web`. Since 1.8.0 the monitor defaults to CSP, which an upgraded exporter would otherwise have used before the shadow review (CSP also needs TCP 2222).
* `monitoring/README_monitoring.md` 0.1.0 adds a hand-off checklist for the Prometheus/Grafana administrators, one name table, the data-source and port requirements, and new checks.

## Monitor 1.9.2

* `vszh5_writer.py` is now the **master writer 0.0.33**: master 0.0.32 from the
  RFI Evaluator plus `VeuszAppender.rename()`. It replaces the monitor's own
  0.0.19 copy.
* The "0.0.20" that shipped with 1.9.1 reused a version number already taken
  by master 0.0.20, so it is withdrawn.
* The monitor's behaviour and outputs are unchanged.

## Monitor 1.9.1

* **Every trace in the Veusz `.vszh5` documents has a meaningful name**, the same
  as its legend / key:

  | Kind | Name | Example |
  |---|---|---|
  | Parameter | `<meter>_<parameter>_<unit>` | `GBT_L1_Current_A`, `Main_Site_Feeder_Total_Real_Power_W`, `GBT_KW_Hours_Forward_kWh` |
  | Generic or repeated parameter | `<meter>_<table>_<parameter>` | `GBT_Real_Time_Power_Time` |
  | Time axis of a table | `<meter>_<table>_datetime` | `GBT_Voltage_Current_datetime` |
  | Page | `<meter>_<table>_p<n>`, `<meter>_overlay_<group>` | `GBT_Voltage_Current_p1` |

  Meters without a name in `METER_NAMES` use `m<last octet>` (`m50_...`).
* **Existing documents are renamed in place** on the first append by 1.9.1:
  the HDF5 datasets are moved (no data copied), the index and the Veusz pages
  are rewritten, and new rows continue in the renamed datasets.  Needs
  `vszh5_writer.py` 0.0.33 or later (in this folder).  `VSZH5_LEGACY_NAMES = 1` keeps the
  old `51_<table>_<param>` names.
* Overlay legends show the meter name and unit.  Scripts that read datasets
  by name should look them up in the file's index (`/VszAppend/abmeter_index`,
  `tables[<table>]["params"][<parameter>]`).

## Monitor 1.9.0

* **Pop-up help everywhere in the GUI.**  Every control, label, output option,
  button and menu entry shows a tool tip saying what it is, what it is for and
  how to use it; **Help > What's This?** (Shift+F1) then a click shows the same
  text for any control.  The plot panels (`ab_live_plots.py` 0.2.0) explain the
  View and Show boxes, the legend columns (Trace, At cursor, Newest) and the
  identity line; plots carry What's This text (no hover tip covering the data).
* Nothing else changed (polling, outputs, exporter, Grafana).

## Monitor 1.8.1

* **Meter names.**  `METER_NAMES` (same names as Grafana and the admin tool) gives
  the GUI tabs titles like `10.16.130.51  GBT` and the plot / page titles the name.
* **Veusz dataset names follow the legend** in new `.vszh5` files (1.9.1: all files, see above):
  `<meter>_<parameter>_<unit>`, e.g. `GBT_L1_Current_A`, `Main_Site_Feeder_Total_Real_Power_W`,
  `GBT_KW_Hours_Forward_kWh`; the table name is added only when two tables share
  a parameter name (`GBT_Real_Time_Power_Time`).  Time axes: `GBT_Voltage_Current_time`.
  Existing files keep their names (the index inside the file maps them);
  `VSZH5_LEGACY_NAMES = 1` keeps the 1.8.0 names for new files too.
* **Shadow comparison** (`--data-source shadow`): new verdicts `truncated`
  (energy counters - the N16 words carry whole kWh / kvarh, the web page shows a
  fraction) and `known` (Fiber Loop Back: web 64, table -3 on both cards); time
  rows within 2 s and real-time pages within 35 % count as `live`.  Real map
  errors remain `DIFFERENT`.

## Monitor 1.8.0

**Read‑only CSP data source.** The 11 tables can now come straight from the meter's data tables over
CSPv4 (TCP 2222) instead of the web pages. The new package [`ab_meter_reader/`](ab_meter_reader/) is
**read‑only by construction**:

* it contains no write builder at all;
* its transport refuses every frame except typed reads (CMD 0x0F / FNC 0xA2), echo and diagnostic
  status *before* a byte is sent;
* `tests/test_reader_readonly.py` proves both points.

All write commands stay in the separate `AB_Admin_Module`.

| Setting | Values | Default |
|---|---|---|
| `DATA_SOURCE` / env `AB_DATA_SOURCE` / `--data-source` | `csp`, `web`, `shadow` | **`csp`** |
| `CSP_PORT`, `CSP_TIMEOUT_SEC`, `CSP_INTERVAL_SEC` | TCP port, timeout (s), request pacing (s) | 2222, 5.0, 0.1 |
| `CSP_FALLBACK_TO_WEB` | 1 = a failed CSP page is read from the web page in the same poll | 1 |
| `CSP_MAP_PATH` | web row → table element map | `ab_meter_reader/csp_web_map.json` |

* **`csp`** fills exactly the same dicts as the web pages: same `#N` keys, names, units and Python
  types. Floats carry full float32 precision instead of the pages' 6 decimals. Each meter gets one
  CSP session per poll and whole‑table reads (one reply per table).
* **`web`** is the 1.7.x behaviour.
* **`shadow`** stores the web pages, reads the CSP values alongside, and appends every row's verdict
  (`same` / `live` / `DIFFERENT` / `missing`) to `logs/shadow_<date>.csv`. Use it to verify a new
  meter or firmware before switching.
* **Speed**, from `ab_admin_cli.py bench`, 10 cycles, 2026‑12‑03:
  * .51: 0.97 s CSP vs 1.49 s web;
  * .54: 1.02 s CSP vs 1.58 s web;
  * 0 CSP errors, against 4 web errors and one 17.8 s web cycle.
* **Prometheus exporter, dashboard JSON and `prometheus.yml` are unchanged.** The exporter calls
  `poll_all_devices()` and inherits `AB_DATA_SOURCE`.
* **Map verification on real meters** (read only):
  `python -m ab_meter_reader.tools.verify_map --ips 10.16.130.51,10.16.130.54 --cycles 3`.
  The packaged map comes from the 2026‑12‑03 websnap. Card firmware FRN 202 numbers and labels rows
  its own way; for example, page 5 shifts the demand labels by one. The map reproduces exactly what
  the web shows.
* **IP list:** 1.7.1 lists all five site meters (.50 – .54).

## Monitor 1.7.0

The GUI's picture previews (matplotlib, one re‑rendered PNG per tab) are
replaced by **interactive pyqtgraph plots** drawn by the new companion module
`ab_live_plots.py` (keep it next to the monitor, like `vszh5_writer.py`).

![Monitor 1.7.0 GUI: one tab per meter, plots per unit, crosshair and legend column (emulated meters, synthetic 2 h history)](docs/figures/gui_live_plots_light.png)

| Area | 1.6.x | 1.7.0 |
|---|---|---|
| Tabs | one per table and per overlay group (~40 for two meters) | **one per meter** |
| Plots | one picture per tab | one plot per **unit** (V, A, W, VAR, VA, %, Hz, kWh, …), or per table, or per overlay group (View box) |
| Reading values | none in the tab (separate frozen window) | **crosshair** in every plot of the meter; a **legend column** beside each plot lists every trace's value at the cursor and its newest value |
| Zoom / pan | separate snapshot window | in place, **while it updates**: drag = pan, right‑drag = zoom one axis, **Ctrl + wheel** = zoom (the plain wheel scrolls the tab), "A" = auto range; right‑click menu exports CSV / PNG / SVG |
| Time window | all data | **Follow newest** with *Show* presets 10 min … 7 d / all; any manual zoom stops following, so a poll never moves the view |
| Identity | — | per meter: polled address, the **address the meter reports** (red when different), serial number, rows in memory, answered / no answer in the last poll |
| Outages | straight line across | drawn as **gaps** (`LIVE_PLOT_GAP_FACTOR`) |
| Memory | a PNG of the visible tab | curves made once and updated in place; only the visible meter tab reads the store; hidden tabs drop their arrays (`LIVE_PLOT_RELEASE_HIDDEN`); traces min/max‑decimated to `LIVE_PLOT_MAX_POINTS` |
| Fallback | — | `PREVIEW_BACKEND = "matplotlib"`, a missing pyqtgraph, or one that fails the start‑up check give the 1.6 picture previews (WARNING in the console) |

**Dependencies:** + `pyqtgraph` (0.14.0 on Python 3.12, tested; 0.13.3 on 3.8).
Python 3.7: pyqtgraph 0.12.4 works only with **PySide6 ≤ 6.2.4**, so
`requirements-py37.txt` now pins PySide6 6.2.4 (was 6.5.3). With 6.5.3 the
monitor still starts and falls back to pictures by itself. In an existing
mamba environment: `mamba install -c conda-forge pyqtgraph`.

**Measured** (`tests/live_plot_memory_check.py`, one emulated meter, 44 traces,
Python 3.12.3 / 3.7.12):

| rows per table | store (MB) | plot update after a poll (s) | plot arrays (MB) | after the tab is hidden (MB) |
|---:|---:|---:|---:|---:|
| 1,000 | 3.4 | 0.03 / 0.02 | 2.7 | 2.2 |
| 10,000 | 33.7 | 0.06 / 0.05 | 6.4 | 2.2 |
| 50,000 | 168.6 | 0.30 / 0.25 | 9.0 | 2.2 |

**Fixed on the way:** with PySide6 6.2 every deleted pyqtgraph plot left its
11 right‑click menus behind (351 per view change) — now deleted with the plot;
a hidden tab kept pyqtgraph's display arrays (6.9 MB at 50 000 rows) — now
`PlotDataItem.clear()`; dark theme check boxes were invisible when unticked.

**Tests:** new `tests/test_live_plots.py` (8 checks: every drawn value and
every crosshair read‑out equals the stored value of *that* meter, legend,
Ctrl+wheel/scroll, follow, no widget leak, release, both fallbacks) passes on
Python 3.12.3 (PySide6 6.12.0 and 6.11.2, pyqtgraph 0.14.0), 3.8.20 (PySide6
6.6.3.1, pyqtgraph 0.13.3) and 3.7.12 (PySide6 6.2.4, pyqtgraph 0.12.4). GUI
soak 0.0.3: widget growth 0 (60–90 s on 3.12 and 3.7; 10 min on 3.12, RSS
flat after ~200 polls). **`tests/run_all_tests.py --quick`: 11/11 suites pass
on Python 3.12.3 and on 3.7.12** (Linux). The runner caught one more defect:
under its warnings‑as‑errors rule a deprecated PySide6 call made the start‑up
check fail and the GUI fall back silently — fixed, and the GUI soak now fails
if pyqtgraph is installed but not used. On 3.7 the runner had reported every
package as missing (no `importlib.metadata`) and skipped the GUI soak — fixed.

## Monitor 1.6.5

Triggered by the report that the GUI plots of the two real meters looked
alike. Staged follow-up work: [`docs/plans/PLAN_1.7.0_pyqtgraph_and_meter_check.md`](docs/plans/PLAN_1.7.0_pyqtgraph_and_meter_check.md).

| Area | Result |
|---|---|
| Data path audit | fetch (pages serial per meter, meters parallel), parse, store, CSV, Markdown, `.vszh5`, FITS, XLSX, GUI preview and exporter are all keyed by the polled IP — verified by `tests/test_ip_separation.py` on Python 3.12.3 and 3.7.12 |
| Test blind spot | the emulator served the same values to every host, so a mix‑up was undetectable; emulator 0.0.2 makes hosts distinguishable (scale, own IP, serial) |
| Identity check | a meter that reports another IP address than the one polled is warned about; poll meta `reported_ips` |
| `ab_check_meters.py` | run against the real meters or the CSV output: SAME SOURCE / WRONG ADDRESS / NEARLY EQUAL / DIFFERENT |
| Interactive plots | pyqtgraph prototype (crosshair read‑out, zoom, pan, follow newest) — integrated in 1.7.0 |

## Monitor 1.6.4

Prometheus / Grafana operation, Python 3.7 on RHEL 9 (monitor 1.6.4, exporter
0.2.0, dashboard builder 0.0.1, install.sh 1.2.0). Set‑up guide:
[`monitoring/README_monitoring.md`](monitoring/README_monitoring.md) (+ PDF).

| Area | Before | Now |
|---|---|---|
| Exporter modes | continuous pull only | **continuous** (pull, and/or push after every poll, `--count`) or **single run** `--once` (push to a Pushgateway, exit code 0/1/2); `--print-json` writes the dict as one JSON line per poll; Python API `poll_once()`, `iter_updates()`, `run(on_update=…)`, `snapshot()` |
| Files | — | the exporter writes **no files** (no outputs, no log file, no `__pycache__`), checked by test |
| Grafana | no dashboard | `ab_grafana_dashboard.py`: Overview row + one row per meter (IP), one time‑series panel per unit with every parameter of that unit as a trace, unit‑less values as a table; per‑meter or repeated rows; JSON file, provisioning or HTTP API upload. Verified with Grafana 12.2, Prometheus 3.5, Pushgateway 1.11 |
| Units | "kVA Hour Net" had no unit | `kVAh` (monitor 1.6.4) |
| Python 3.7 | pins syntax‑checked | verified on 3.7.12: every `requirements-py37.txt` pin installs as a wheel **after upgrading pip to 24.0** (3.7's own pip cannot read `manylinux_2_28` tags); monitor, exporter and dashboard tests pass |
| RHEL 9 | — | no Python 3.7 package there: `install.sh --mamba --py37` builds the env in `/opt/abmeter/env` (was root's home: unreadable for the service user, blocked by SELinux), labels it `bin_t`, opens the port in firewalld (`--open-port`), installs the single‑run timer (`--once-timer`) |
| systemd | `StartLimitIntervalSec` in `[Service]` (ignored by systemd ≥ 230) | in `[Unit]`; all units pass `systemd-analyze verify` |

## Monitor 1.6.3

First test on real Windows (txrx03: Windows 11 26H2, Intel i9, 32 GB).

| Area | 1.6.2 | 1.6.3 |
|---|---|---|
| GUI on Windows (conda‑forge env) | closed with exit code `-1066598273` = `0xC06D007F` (Visual C++ delay‑load "procedure not found") at the first preview plot | cause: Intel oneMKL **2026.1.0**, conda‑forge's default BLAS for NumPy on Windows, crashed inside `np.dot` (matplotlib's 3×3 transforms) on that CPU; not in this program. The Windows kit pins **OpenBLAS** (`libblas=*=*openblas`); confirmed on txrx03 (80 polls, all outputs, no warning). The headless monitor never multiplies matrices and was never affected. |
| BLAS threads | library default (one per CPU thread) | `OPENBLAS_NUM_THREADS=1` set before NumPy loads (`BLAS_MAX_THREADS`; a value already set is kept). OpenBLAS's per‑thread buffers were **2,971 MB** of commit charge, **18 MB** with one thread (measured on txrx03). |
| Offline meter | every page retried: ~67 s and 44 warnings per poll (defaults) | once a meter refuses the connection / cannot be reached, its other pages are skipped for that poll (`SKIP_PAGES_WHEN_UNREACHABLE = 1`); an HTTP error on a page that connected does not count |
| Run with no data | final writes reported `up to date` | `no data received`; `run_status()` adds `polls_with_data` |
| Windows kit | fixed 3 s wait for the emulator (first poll could be refused) | waits until the emulator answers (`tests/wait_for_port.py`); PowerShell/cmd notes in `START_HERE` |

**Your own conda environments on Windows:** if `numpy.show_config()` and
`mamba list "blas|mkl"` show `libblas … mkl` with `mkl 2026.1.0`, switch to
OpenBLAS: `mamba install -n <env> -c conda-forge "libblas=*=*openblas"`.

## Monitor 1.6.2

| Area | 1.6.1 | 1.6.2 |
|---|---|---|
| CSV / Markdown file **open in Excel** (Windows) | Excel blocks writes to an open file; the monitor logged an ERROR for every table on every poll, and a flush could not drop those rows while the file stayed open | one WARNING per file per 10 min; rows stay in memory and are written when the file is closed; a flush / Save Now / stop writes them to `<file>_<stamp>_rescue.csv` / `.md`, merged back in order on the next write (as FITS, XLSX and `.vszh5` already did) |
| Stopping on Windows | Ctrl+Break (`CTRL_BREAK_EVENT`) killed the headless monitor and the exporter without the final writes | handled like Ctrl+C / SIGTERM: graceful stop with the final writes (monitor 1.6.2, exporter 0.1.1) |
| Windows testing | — | `windows/` test kit: one-click setup, all suites, Task Manager check, GUI and headless checklists, results zip ([below](#windows-test-kit)) |

## Monitor 1.6.1

| Area | 1.6.0 | 1.6.1 |
|---|---|---|
| RAM flush on **Windows** | rows were dropped, but only `gc.collect()` ran: the process kept the freed memory and Task Manager showed no drop | after every flush `return_memory_to_os()` decommits free heap memory (`HeapSetInformation(NULL, HeapOptimizeResources)`) and trims the working set (`EmptyWorkingSet`), so Task Manager's **Memory** column drops at once |
| Duplicate‑row race | a flush / Save Now / stop that waited for a busy writer could read its cursor before it advanced and send the same rows again (seen as extra XLSX rows on Windows Python, possible on any OS) | cursors advance inside the writer task; re‑read after the previous write is confirmed done; a writer still running is never started twice on one file |
| Reporting | — | flush log and GUI show the release steps, RSS (working set) and, on Windows, commit charge; GUI check boxes for both new switches |

New switches `MEM_RETURN_TO_OS = 1`, `MEM_TRIM_WORKING_SET = 1`; new API
`return_memory_to_os()`, `describe_memory_release()`, `process_commit_mb()`.

## Monitor 1.6.0

Defects found and fixed (all reproduced first against the meter emulator in
`tests/`):

| Area | 1.5.5 behaviour | 1.6.0 |
|---|---|---|
| GUI memory | `QTabWidget.clear()` does not delete pages, so every poll leaked the preview tabs and pixmaps: **+1,440 widgets / +255 MB in ~45 s** at a 2 s period | tabs created once and updated in place; 140‑poll soak: widget count constant (445) |
| GUI log console | `QTextEdit` grew forever, DEBUG level | `QPlainTextEdit` capped at `GUI_LOG_MAX_LINES`, INFO level |
| GUI responsiveness | ~40 PNGs rendered on the GUI thread every poll; Poll Now blocked the GUI | only the visible tab is rendered (min/max decimated); polling, writing and flushing run in a worker thread |
| FITS | `EXTNAME = tname[:8]` collided (two pairs of tables); rows **doubled on every rewrite** (6 polls → 54–59 rows) | full table names; old files separated by `TBLNAME`; atomic writes |
| CSV / Markdown | in append mode across runs, writing stopped after the first poll | per‑row sequence cursors; files never re‑read to count rows |
| Store‑size flush | wrote files, never cleared the store; GUI never checked it | one flush path for GUI/headless/caller; always persists, then clears |
| RAM‑% flush | fired on every poll once *other* processes used the RAM | minimum interval + minimum store size; process‑RSS trigger added |
| Freed memory | `gc.collect()` only; RSS stayed high | `malloc_trim(0)` on Linux after a flush |
| Exporter | re‑exported a dead meter's last values indefinitely; `samples_total` was not monotonic | per‑table latest snapshot; down/stale tables not exported; real counters |
| Concurrency | `ALL_DEVICE_DATA` rebuilt while the GUI iterated it | swapped under a lock |
| Duplicates | duplicate IPs polled one meter from two threads; duplicate parameter names overwrote each other | IP list de‑duplicated; duplicate names kept as `Name [#N]` |
| Python 3.12 | `datetime.utcnow()` deprecation warnings | timezone‑aware UTC; test suite runs with `-W error::DeprecationWarning` |
| Service wrapper | `POLL_INTERVAL` was read but never passed to the monitor | passed as `--interval` |

Veusz output is now written natively with `vszh5_writer.py` (h5py) — the
`veusz` package is **not** needed to write files, only to view them.

---

## Component change log (to 1.8.0)

| Component | Version | Change |
|---|---|---|
| monitor | 1.8.0 | Read‑only CSP data source (`DATA_SOURCE` csp / web / shadow, default csp), `ab_meter_reader` 0.0.1 (frame guard, no write builder), shadow log, `tests/test_reader_readonly.py`, `tests/test_csp_source.py`; all tests pass on 3.7.12. |
| monitor | 1.7.1 | `IP_LIST` and the installer / Windows / systemd examples list all five site meters. |
| monitoring docs | 0.0.3 | 2026‑11‑28: dashboard JSON is now the per‑meter build (repo `e622f0f`); documented that the builder skips meters that do not answer, that the exporter's `--ips` decides what is shown, the five site meters, a Prometheus checklist and the 127.0.0.x (emulator data) clean‑up. No code change. |
| monitor | 1.7.0 | Interactive pyqtgraph plots (`ab_live_plots.py` 0.1.0): tab per meter, plot per unit, crosshair + legend column, zoom/pan while updating, identity line, gaps, fallback to pictures; `preview_groups()`, `meter_identity()`, `reported_ips` in the poll status. |
| requirements | 1.7.0 | + pyqtgraph; Python 3.7: PySide6 6.2.4 + pyqtgraph 0.12.4. |
| tests | 0.0.1 – 0.0.4 | `test_live_plots.py`, `live_plot_memory_check.py`; GUI soak 0.0.3 (fails on a silent fallback); runner 0.0.4 (+ live_plots; Python 3.7 package detection). 11/11 on 3.12.3 and 3.7.12. |
| monitor | 1.6.5 | Reported‑IP check; data‑path audit; `ab_check_meters.py`; emulator 0.0.2 (distinguishable meters); `tests/test_ip_separation.py`. |
| monitor | 1.6.4 | See [What changed](#what-changed-in-164): `kVAh` unit. |
| exporter | 0.2.0 | `--once`, `--count`, `--no-http`, Pushgateway push, `--print-json`, dict API, no files. |
| dashboard builder | 0.0.1 | First version: per‑meter rows, one panel per unit; provisioning / API upload. |
| install.sh / services | 1.2.0 | RHEL 9 + Python 3.7 (env in prefix, pip 24.0, SELinux, firewalld, single‑run timer); start limits in `[Unit]`. |
| monitor | 1.6.3 | See [What changed](#what-changed-in-163): Windows GUI crash traced to oneMKL 2026.1.0 (kit uses OpenBLAS); `OPENBLAS_NUM_THREADS=1`; unreachable meters skipped per poll; "no data received" status. |
| windows kit | 1.1.0 | OpenBLAS pins, emulator‑ready wait, PowerShell notes, txrx03 results. |
| vszh5_writer | 0.0.19 | Veusz render failures detected from its log. |
| monitor | 1.6.2 | See [What changed](#what-changed-in-162): Excel‑locked CSV/MD handled with rescue files; Ctrl+Break graceful stop. |
| exporter | 0.1.1 | Ctrl+Break (SIGBREAK) stops cleanly on Windows. |
| windows kit | 1.0.0 | Setup / run scripts, test runner, Windows memory check, file‑lock and headless soak tests. |
| monitor | 1.6.1 | See [What changed](#what-changed-in-161): RAM flush returns memory to Windows; duplicate‑row race in forced persists fixed. |
| monitor | 1.6.0 | See [What changed](#what-changed-in-160): GUI leak, FITS row multiplication, append‑mode CSV/MD, functional RAM flush, native appended `.vszh5`, run API, Python 3.12. |
| vszh5_writer | 0.0.18 | `VeuszAppender`, `VeuszWriter(resizable=True)`; revision history renumbered (0.0.16). |
| exporter | 0.1.0 | Latest‑snapshot data model; no stale re‑export; monotonic counters; `--timestamps`, `--stale-after`, `--bind`. |
| caller | 1.3.0 | Uses `begin_run/poll_cycle/end_run`. |
| examples / stop | 1.2.0 / 1.1.0 / 1.1.0 | House headers; `trim_store`; `ABMETER_OUTPUT_DIR`. |
| kit | 1.1.0 | Installer installs `vszh5_writer.py`, picks 3.12 requirements; wrapper passes `--interval`. |
| monitor | 1.5.5 | Restore stdout/stderr on unexpected loop errors. |
| monitor | 1.5.4 | CLI front‑end. |
| monitor | 1.5.2 | `ENABLE_RAM_FLUSH`. |
| monitor | 1.5.1 | `ENABLE_SIGNAL_HANDLERS`. |
