---
title: AB Power Meter - read-only CSP reader, admin batch/restore, waveform recorder (plan)
version: 0.0.6 (plan; Phases 1-3 built and tested offline 2026-12-04; real-meter runs pending)
date: 2026-12-03
author: William W. Wallace (NRAO/GBO), with Claude
status: PLAN ONLY - no code written for this plan yet
applies_to: AB_Power_Meter_Monitor 1.7.0, AB_Admin_Module 0.0.1, vszh5_writer 0.0.32
---

# AB Power Meter: read-only reader, admin batch/restore, waveform recorder

## 0E. Status 2026-12-04 - Phases 1, 2 and 3 built (offline-tested; real-meter steps pending)

| Phase | Deliverable | Version | Tests |
|---|---|---|---|
| 1 | `ab_meter_reader`: read-only reader (frame guard; no write builder; whole-table reads), `csp_web_map.json` built from the websnap, `compare.py`, `tools/verify_map.py` | reader 0.0.1 | static, guard and 200-poll soak: 0 writes |
| 1 | Admin: `batch.py` write sessions (snapshot, web compare first, one confirmation, password once, `set_time` burst `--clock local|utc`), `restore --session / --undo-last`, `snapshot`, `sessions`, `wiring` (also in `inventory`), GUI Meters tab, default 236 B replies | admin 0.1.0 | 46 admin tests |
| 2 | Monitor `DATA_SOURCE` = **csp** (default) / web / shadow; per-meter web fallback; shadow log; dict, exporter and JSONs unchanged | monitor 1.8.0 | `test_csp_source.py` (csp == web dicts, shadow, fallback) plus all earlier monitor tests on 3.7.12 |
| 3 | Waveform recorder: `waveform.py` (type 0 Ch-A/Ch-B and types 1-6; Table B.29 scaling; release always), CLI `wave` (now or scheduled), GUI Waveform tab (tick boxes, live pyqtgraph per block, Stop/Abort), `.vszh5` sessions rendered in real Veusz 4.2.1 | admin 0.2.0 | 4 waveform tests plus the GUI capture test |

**Design decisions recorded:**

* **Whole-table reads everywhere** (236 B). This makes the reader independent of the unresolved element-offset behaviour. N29 is read whole as well: each read advances the meter's block pointer, so a chunked read would skip data.
* **The map reproduces the web exactly**, including card firmware FRN 202's own row numbering and the shifted demand labels on page 5. `verify_map` and shadow mode confirm it on real meters.
* **Config pages 0 and 1 over CSP give the N11/N12 integers.** For example PT primary reads 2399 instead of the web's 2399.999756, a difference of 4e-5. If the shadow log shows this matters, set `CSP_WEB_PAGES`. This is a future option; it is not needed yet.
* **The set_time time is taken at the moment of the write**, not at planning. The meters are written in parallel.

**Open (needs the user and the real meters):**

1. Run the read-only checks:
   * `verify_map`: 3 cycles on .51 and .54;
   * `offsets` on both;
   * `bench --interval 0.02`;
   * `inventory`, which now includes the wiring check.
2. First real write: `set_time` on .51 and .54 (local time).
3. Waveform:
   * keep type 0 (Ch-A/Ch-B, 12 cycles), or set `oscillograph_type=1` (T2, with undo);
   * first test capture on one meter.
4. Monitor 1.8.0 rollout: `--data-source shadow` for 24-72 h on a test PC, then `csp`. The software team does the deployment.
5. Electrician: the L3 CT on .51.

## 0D. Phase 1 - staged work list (start when the rerun outputs are in)

| # | Item | Version |
|---|---|---|
| 1 | Read-only reader package `ab_meter_reader`: frame guard (only 0x0F/0xA2, echo, diag), whole-table reads, Python 3.7 | reader 0.0.1 |
| 2 | Web-to-CSP map built from the websnap: rows "#N" -> (file, element, codec, unit); the integer configuration pages stay on the web | reader 0.0.1 |
| 3 | `wiring` read-only check: per-phase quadrant, $\varphi$, $I_+/I_-$, single-CT-inversion test, rotation; included in `inventory` | admin 0.1.0 |
| 4 | Batch operations with one confirmation, full snapshot before any write, restore / undo, web comparison first, MAC column in the GUI | admin 0.1.0 |
| 5 | First real write: `set_time` (local by default, `--clock utc` option) on .51 and .54, with snapshot and verification | admin 0.1.0 |
| 6 | Monitor 1.8.0-rc1: `DATA_SOURCE=csp` by default (web fallback per meter), shadow diff, dict unchanged, Python 3.7 | monitor 1.8.0-rc1 |
| 7 | Bundle 7z after each step (standing rule) | - |

Inputs still awaited from the user: rerun `inventory`, `offsets` (both meters) and `bench --interval 0.02`.

## 0C. Phase 0 results on 10.16.130.51 and .54 (2026-12-03 17:23 local) - read first

### Speed (`bench`, 10 cycles per meter, the same 11 pages vs. the 10 matching tables)

| Meter | Web median / p95 | Web errors | CSP median / p95 | CSP errors | CSP connect | Web / CSP |
|---|---|---|---|---|---|---|
| .51 | 1.486 s / 1.547 s | 0 | **0.971 s / 1.020 s** | 0 | 0.022 s | **1.53x** |
| .54 | 1.580 s / 1.607 s (one cycle took 17.8 s) | 4 | **1.016 s / 1.388 s** | 0 | 0.024 s | **1.55x** |

* Per request, CSP tables take 0.06-0.14 s and web pages 0.08-0.28 s (page 0 is the slowest).
* The 0.1 s request pacing (`--interval`) is part of the CSP time. A rerun with `--interval 0.02` will show how much faster CSP can go.
* **Decision, following the user's rule "if it is faster, switch fully":** the monitor (1.8.0) reads the data tables by **CSP by default**. The web pages remain as a per-meter fallback, and as the source for the integer configuration tables when the shadow comparison prefers them.

### Precision

* The web pages print every float with `%f`, which gives 6 decimals, for example 4282.469727 V.
* For values of 1 or more, that already shows almost all of the float32 precision. CSP gains for small values (neutral current 0.003984 A keeps all 7 significant digits) and for the timestamps.
* CSP also removes HTML parsing entirely.
* The configuration pages are the opposite case. N11 and N12 are integer tables (PT primary 2399), while the web shows the float (2399.999756).

### Other results

* **MAC:** blank in the first run. The table pages carry no header; the "Ethernet Address" block is on the index page `/`. **Fixed in admin 0.0.3**, which reads `/` and follows frames if there are any.
* **Ratios:** PT = 2399.999756 / 120 = 19.999998, which is 20:1 within float32 rounding. CT = 200 / 5 = 40. Admin 0.0.3 takes these from the page-0 floats.
* **Clocks: both are wrong.**
  * .51 is 1434 days behind (2022-12-30).
  * .54 is **9 h 31 min behind** (07:52 when the PC read 17:23).
  * Both need `set_time`, local time by default, once Phase 1's snapshot and restore are in place.
* **Element offset:** inconclusive (votes not decisive). Admin 0.0.3 prints a full element map; rerun `offsets`.
* **Reply size:** 120, 236 and **240** B are accepted; 248 and 252 B are tested in 0.0.3. F40 (376 B) needs two reads, so it depends on the offset result.
* **Power factor and wiring** (the full analysis is in `AB_PF_Wiring_Analysis_2026-12-03.md`). **Corrected in v0.0.5:**
  * Per 1403-IN001A Table 4.5 and Fig. 4.3, the PF sign shows **lead (+) or lag (−)**, not the direction of power: $\operatorname{sign}(\mathrm{PF})=-\operatorname{sign}(PQ)$.
  * **.54:** all phases are in quadrant I (+kW, +kvar), so −86 % means 0.86 lagging. **Normal.** The earlier "reversed CT polarity" remark was wrong.
  * **.51:** L3 alone is in quadrant III (−31.1 kW, −101.6 kvar). Rebuilding the current phasors with L3 inverted turns $I_-/I_+$ from 137 % (the meter shows 167 %) into **1 %**, so **the L3 CT, or its leads, is reversed**.
    * The .51 totals are wrong until it is fixed: 49.5 kW is shown, about 111.7 kW is real.
    * Even after the fix the PF is still low, 0.30 lagging; re-check it then.
    * This needs an electrician; the meter configuration cannot fix it.
  * Both meters report phase rotation code 2.

## 0B. Real-meter findings and Phase 0 status (2026-12-03) - read first

### Meters

| | 10.16.130.51 (GBT) | 10.16.130.54 (Main Site Feeder) |
|---|---|---|
| MAC (web header "Ethernet Address", Rockwell OUI) | 00:00:BC:08:06:DB | 00:00:BC:08:06:DA |
| Master FRN / card FRN / display FRN | 304 / 202 / 110 | 306 / 202 / 110 |
| Device ID | 154 | 60 |
| Options | high voltage, 5 A | high voltage, 5 A |
| Clock (N30 stamp) | **2022-12-30** (wrong) | 2026-12-03 07:10 - **9 h 31 min behind** (see 0C) |
| Voltage mode | 4-wire wye | 4-wire wye |
| PT primary : secondary | 2400 : 120 (web 2399.999756; N11 integer 2399) | same |
| CT primary : secondary | 200 : 5 | same |
| Oscillograph type (N11 1.22) | **0 = V2.10-compatible** | **0** |
| Oscillograph buffer (N11 1.30) | 0 = Hold | 0 = Hold |
| 12-cycle Ch A / Ch B, pretrigger | V1 / I1, 3 cycles | same |
| Keep Alive / Inactivity | 30 s / 30 min | same |

* **PT ratio.** The meters are programmed **2400:120, which is 20:1, not 1:1**. The 1:1 figure on the page is the *analog input* (Vaux) scale, rows 8 and 9. The 20:1 ratio is consistent with the 2473 V L1-N reading, which is 123.7 V secondary × 20. If the meters are in fact wired straight to 120 V with no PT, every voltage and power value is 20 times too high. Please confirm with the site drawings. The recorder uses the ratio programmed in the meter, with a manual override.
* **The web pages come from the older card firmware (FRN 202) and show the V2-era list of N11 parameters.**
  * Web row "#30 Oscillography Type" corresponds to N11 1.30, the buffer Hold/Overwrite setting.
  * N11 1.19-1.23 (snapshot parameters, oscillograph type, overwrite timeout) are **not on the web** and can be read only over CSP.
  * The web-to-CSP map must therefore match on name and row number, not on the manual's parameter number alone.
* **Precision is not always better over CSP.** N11 and N12 are *integer* tables: PT primary reads 2399 over CSP and 2399.999756 on the web. The float tables (F14, F15, F17, F19, F20) carry full float32 over CSP.
  * The monitor transition therefore chooses the source **per table**: CSP for the float tables, web for pages 0 and 1, unless the shadow comparison shows otherwise.
  * "Full float" (CSP) becomes an option that is **on by default** in the monitor, following the user's decision of 2026-12-03. If `bench` shows CSP is also faster, the monitor switches fully to CSP for the real-time tables.
* **Web speed baseline:** `ab_meter_poll_duration_seconds` = **1.578 s** for one exporter poll of both meters (11 pages each, the two meters in parallel), or about 0.14 s per page.
* **Waveform impact of oscillograph type 0:**
  * Only two 12-cycle oscillograms exist: channel 8 = Ch A = V1 and channel 9 = Ch B = I1.
  * Each has 432 points, which is 36 samples/cycle, or about 2.16 kHz at 60 Hz. This is derived from the manual and must be confirmed on the first capture.
  * Each channel takes 9 reads, so a capture is roughly 18 reads and 3-7 s.
  * Full 7-channel, 10.8 kHz captures need N11 1.22 set to 1-6. Both master FRNs (304/306) are V3.00 or later, so this is supported. It is a **T2 write**, made only through the snapshot, web-compare and confirm flow, with a restore available.
  * The waveform panel shows the current type and offers that change. It never changes the type on its own.

### Phase 0 deliverables (built 2026-12-03)

* **admin 0.0.2** (read-only additions):
  * `inventory`: MAC, ratios, oscillograph settings, firmware, clock skew. It runs on all site meters automatically and records them in `meters.json`; meters connected later are picked up on the next run.
  * `offsets`, `websnap`, `bench`.
  * The base-tie flag and the monitor-path search.
  * The default `--max-bytes` is now 236, so tables are read whole.
  * `environment-admin-py37.yml`.
  * **37 tests pass on Python 3.7.12 (PySide6 6.4.0, pyqtgraph 0.12.4, numpy 1.21.6, h5py 3.7.0) and on 3.13.** vszh5_writer 0.0.32 writes a document on 3.7.
* **monitor 1.7.1:** a change set (5 files plus a diff) that puts all five meters in `IP_LIST`, `install.sh`, the Windows `.bat` files and the systemd example.
  * No polling code changed: since 1.6.3 an unreachable meter costs one page, about 18 s at worst, which is inside the 30 s period.
  * The Grafana JSON and `prometheus.yml` carry no meter IPs and are unchanged.
* **Next, run on the real meters (read only):** `inventory`, `offsets` on .51 and .54, `websnap`, then `bench --cycles 10`. Their output starts Phase 1.

## 0A. Decisions from the user's answers (2026-12-03) - these override anything below

| # | Answer | Effect on the plan |
|---|---|---|
| Q1 | .51 and .54 connected now; **.50-.54 (5 meters)** later | The dashboard JSON and `prometheus.yml` hold **no meter IPs**. The dashboard builds its meter list from `label_values(ab_meter_up{job=~"$job"}, ip)`, and Prometheus scrapes only the exporter (`localhost:9184`). **So no JSON or YAML change is needed**: every meter the exporter polls appears. Only the exporter/monitor IP lists hold IPs. They move to all 5 in Phase 0 as **monitor 1.7.1**: `IP_LIST` in `ab_power_meter_monitor.py`, `monitoring/windows/ab_exporter_once.bat`, `ab_exporter_continuous.bat`, `install.sh` (default `IPS`) and the `ab-exporter-once.service` example. **Check before release:** offline meters (.50, .52, .53) must not stretch the 30 s cycle. Each per-meter thread can spend up to about 11 pages x (8 s timeout x 2 attempts + 2 s delay) on a dead meter. Phase 0 adds a fast fail: if page 0 fails, the rest of that meter's pages are skipped for the cycle. |
| Q2 | Not on the meters' subnet; no Grafana/Prometheus admin rights; the software team will deploy | ARP **cannot** give the meter MAC (it would return the router's). The MAC comes from the web pages, the diagnostic reply (OUI `00:00:BC` scan) or the card label. Everything is delivered as a package plus instructions for the software team. |
| Q3 | Same password on all meters | Batch operations ask for the password **once per session**. It is held only in memory and cleared on exit. |
| Q4 | Waveform: own panel, channel tick boxes, **pyqtgraph live build-up**, Veusz recording, **manual and scheduled** triggers in both CLI and GUI | See section 6.5 below. |
| Q5 | No Grafana access | Durations come from: (a) the Phase 0 `bench` tool; (b) the exporter run locally with `--count`, read at `http://localhost:9184/metrics`; (c) the PowerShell timing one-liner in the handoff. |
| Q6 | Newest writer = RFI Evaluator | The **attached `vszh5_writer.py` is 0.0.32** (modified 2026-11-18, SHA-256 `121c720b408f7538a8a8959c304be33961737859b7b62bb382b856f4dd12238b`, 341,220 B). It has the same size as the local `GBO_Power_RFI\PowerLineRFI\rfi_evaluator\vszh5_writer.py`. The GitHub repo PowerLineRFI is not reachable from this session (private / not enabled). 0.0.32 parses under the Python 3.7 grammar and has `from __future__ import annotations`; a runtime test on 3.7 is a Phase 0 item. **0.0.32 replaces 0.0.31 everywhere in this plan.** |
| Q7 | Monitor host probably Python 3.7 -> **everything must run on 3.7** | Reader, admin, recorder and GUI all target **3.7-3.12**. All admin 0.0.1 files already parse under the 3.7 grammar (checked); a runtime test on 3.7 is in Phase 0. Conda-forge has these 3.7 builds (checked 2026-12-03): `pyside6 6.4.0` (fallback `pyside2 5.15.6`, both through Qt.py), `numpy 1.21.6`, `h5py 3.7.0`, `qt.py 2.0.3`. pyqtgraph is noarch; pin **0.12.4**, the last release that supports 3.7. A new `environment-admin-py37.yml` is planned. |
| Q8 | `set_time`: an option in CLI and GUI, **default local time** | `--clock local|utc` (default `local`, America/New_York with DST) and a GUI radio button. The audit log records both the local and UTC times written. |
| Q9 | Start Phase 0 once all answers are in; weekly limit is close | Phase 0 waits for the oscillograph type/sample rate and the web timing numbers. Everything is staged locally (`AB_Admin_Module\docs\plans\` plus `HANDOFF_*.md`) for a clean resume. |

### 6.5 Waveform panel (GUI tab "Waveform") and CLI (`wave`) - from Q4

* **Meters:** tick boxes, one per meter in the 5-meter list. Only the reachable meters are enabled.
* **Channels:** tick boxes V1 V2 V3 I1 I2 I3 I4. The "Capture #2" set is enabled only when N11 1.22 is a 2-capture type. Channels that are not ticked are skipped; the select command jumps straight to each ticked channel.
* **Meter settings shown (read-only):**
  * oscillograph type and the resulting $f_s$;
  * the expected data count, capture length and estimated transfer time;
  * the PT/CT ratios;
  * an "Change sample rate..." button that goes through the T2 snapshot and confirm flow.
* **Trigger:**
  * *Manual*: a "Capture now" button.
  * *Scheduled*: a start time, an interval, and a count or an end time.
  * Captures are queued, so a schedule tick that falls during a transfer starts right after it.
  * The CLI uses the same scheduler: `wave --now`, or `wave --start 02:00 --every 15m --count 8`. For unattended runs, Windows Task Scheduler or a systemd timer calls `wave --now`.
* **Live display (pyqtgraph):** a voltage panel and a current panel in primary units. Each 48-point block is drawn as it arrives, with a block n/64 progress bar and an ETA. The light/dark theme follows the admin menu.
* **Recording:** one vszh5 session file per run via `VeuszAppender` (writer 0.0.32). Each capture is appended and flushed when it completes. Each capture also gets a `grid_page`, and notes hold the meter, timestamp, $f_s$, ratios and channels. Only one capture is held in RAM (about 42 kB).
* **Safety:** "Abort" always sends the hold-release command. A trigger is a T1 write, so it is a dry run unless `--execute` is given, or unless the GUI confirm dialog is answered with the password asked for once per session.

## 0. Ground rules carried into every phase

* **Nothing is ever written to GitHub.** Work is built in the cloud workspace and saved only to the local bracca folder `C:\Users\wwallace\Claude\Projects\AB Power Meter Monitor\`. GitHub is used only for read-only downloads.
* **The Grafana and Prometheus files are not changed**: `ab_power_meters.json`, the provisioning YAML and `prometheus.yml`. They are read only as the reference for meter IPs and names.
* **Every write command lives only in the admin interface** (`AB_Admin_Module`). The monitor gets a new *read-only* package that physically cannot send a write.
* **The monitor's output contract stays byte-for-byte the same.** That covers:
  * the `{ip: {table_name: {"_meta": …, "#N": name, "#N_value": v, "#N_unit": u}}}` dict;
  * the 11 `TABLE_NAMES`;
  * parameter names and units;
  * the exporter's metric names and labels.
* Versions follow semantic versioning. Every code drop bumps its patch number, and the header block matches the house style. The Spyder `# %%` cells are kept. Python targets:
  * the reader: 3.7 to 3.12, because the RHEL exporter host runs 3.7.11;
  * the admin tools and the recorder: 3.8 and 3.12.

## 1. What the 10.16.130.51 probe showed

| Item | Result | Consequence |
|---|---|---|
| TCP 2222 (CSPv4) | open; session registered; LSAP control 0x05 works; echo OK | The CSP/PCCC path works without RSLinx. |
| TCP 44818 (EtherNet/IP) | refused | Only CSP is available; this matches the 2000-era 1403-NENET [1]. |
| TCP 80 | open | The web pages remain available for comparison. |
| Element-base test | Base 0 and base 1 both scored 3/3 **with identical values** | The card probably **ignores or clamps the PCCC element offset**. Every monitor table fits in one reply (largest is F20 at 136 B, under the 236 B limit), so this matters only for F40 (376 B) and for chunked reads. It must be confirmed with the offset diagnostic in §3.1. |
| Diagnostic status | contains "1403 PM-II"; master FRN 304, card FRN 202, device ID 154; high-voltage 5 A unit | The identity can be verified without writes. |
| Meter clock | reads 2022 | The RTC is wrong. A batch `set_time` is the first real use case for the admin module. |
| L1-N voltage | 2473 V | Consistent with a 4.16 kV system (2402 V nominal L-N, so about 3 % high). Informational only. |

## 2. Architecture: a hard read/write split

```
AB Power Meter Monitor\
├── AB_Power_Meter_Monitor_1.8.0\        (future; 1.7.0 is left untouched)
│   ├── ab_meter_reader\                 NEW - READ-ONLY, Python 3.7+
│   │   ├── pccc_read.py      typed read (0x0F/0xA2), echo, diag-status builders only
│   │   ├── transport_ro.py   CSPv4 session + FRAME GUARD (whitelist below)
│   │   ├── schema_ro.py      table layouts and decoders (moved out of admin)
│   │   ├── csp_web_map.json  web "#N" -> (file, element, codec, scale, unit)
│   │   ├── source_csp.py     read_meter_csp(ip) -> the exact monitor dict
│   │   └── tools\            offsets, websnap, bench, mac   (all read-only)
│   └── ab_power_meter_monitor.py   only the fetch step gains DATA_SOURCE
└── AB_Admin_Module\  0.1.0
    └── ab_admin\     imports ab_meter_reader for every read;
                      keeps ALL write builders (0xAA writes, N13 commands, N22)
```

**Frame guard (enforced in code, not by convention).** Before any bytes reach the socket, `transport_ro.transact()` parses the outgoing PCCC frame. It raises `ReadOnlyViolation` unless (CMD, FNC) is one of three pairs:

* (0x06, 0x00), echo;
* (0x06, 0x03), diagnostic status;
* (0x0F, 0xA2), protected typed logical read with three address fields [2].

The guard is checked three ways:

1. A static test fails the build if the reader package contains any write function code.
2. A runtime test sends a forged write frame and expects a refusal.
3. An emulator soak runs 1,000 monitor cycles in CSP mode and asserts the emulator's write counter is still 0.

The admin package keeps its own write builders. It imports the reader, so there is one decoder and one schema.

## 3. Phase 0: read-only diagnostics (build first, run on .51 and .54)

### 3.1 Offset diagnostic: `ab_meter_reader.tools.offsets`

* Reads F14 one element at a time at offsets 0…28. If the card ignores the offset, every reply equals element 0.
* Reads F14 whole (116 B) and compares the result with the per-element reads.
* Reads F40 with 236 B and with 120 B.
* Reports whether the offset is honoured, the maximum reply size, and the per-transaction latency.
* Also fixes `compare.detect_element_base`: a tie now reports **"ambiguous (offset ignored?)"** instead of silently picking base 1.

### 3.2 Web snapshot: `websnap`

* Saves the index page and all 11 table pages of each meter, as raw HTML plus the parsed dict, into a time-stamped folder.
* Its purposes:
  * to build `csp_web_map.json` (names, units and display resolution of every web parameter);
  * to find the MAC address if the card prints it;
  * to act as the reference for the shadow comparison.

### 3.3 Benchmark: `bench`

For N cycles per meter, it times:

* the web path: 11 pages, as the monitor fetches them now;
* the CSP path: the same 11 tables;
* CSP F40 alone, if the offset test passes.

It reports the median, 95th percentile and maximum, the error count, and bytes on the wire. Results go to CSV plus a vszh5 plot.

### 3.4 MAC address: `mac`

Four methods are tried in order, and each result is labelled with its method:

1. **Host ARP cache** after a TCP contact: `arp -a` on Windows, `/proc/net/arp` or `ip neigh` on Linux. This is valid only when the PC is on the meter's subnet. If the entry equals the gateway's MAC, it is flagged **"routed - not the meter"** [5].
2. **Rockwell OUI scan** of the diagnostic-status reply and the web pages for a 6-byte pattern beginning `00:00:BC`, Rockwell Automation's OUI [6].
3. **Web text** containing "Ethernet/Hardware/MAC address" (from the websnap).
4. **Manual entry** from the card label, stored in the meters registry.

The MAC is shown in the CLI `meters` table and in a new GUI column. It also becomes an identity check: a warning appears if an IP's MAC changes.

### 3.5 Small fixes found during the review

* `compare.load_monitor` also searches the parent folder, for the repo layout `AB_Power_Meter_Monitor_1.7.0/AB_Admin_Module`.
* The tie flag in §3.1.

## 4. Admin module 0.1.0: batch, compare-first, full snapshot and restore

### 4.1 Multi-IP batch operations

* **Targets:** `--ips 10.16.130.51,10.16.130.54`, `--ips-file meters.txt`, or `--site` (IPs and names read from the Grafana rebuild-command text; read-only). The GUI shows a checkbox list with name, MAC, FRN, device ID and clock skew.
* **Flow:**
  1. Read every meter in parallel.
  2. Run a **web comparison** for each meter (on by default).
  3. Take a **full snapshot** of each meter.
  4. Build one write plan per meter.
  5. Show **one consolidated confirmation**: a table of every meter and change, then type `WRITE <n> METERS` and enter the password.
  6. Execute **sequentially**, stopping on the first failure. `set_time` instead runs as a parallel burst so the clocks agree. Each meter gets its own "now" at send time.
  7. Read back and check the N30 block-write status for each meter.
  8. Report a per-meter result row. The post-write clock skew is listed for `set_time`.
* **Clock:** `set_time` uses local time by default, with an option for UTC (see question Q8). It reports skew before and after.

### 4.2 Pre-write web comparison (on by default)

* The write is refused if the web page and the CSP read disagree beyond the web display resolution, or if the web page cannot be reached.
* `--skip-web-compare` requires `--reason "…"`. The reason is recorded in the audit log.

### 4.3 Full state snapshot and restore

* **When it runs:** before any write, as part of every write session, for every target meter.
* **What it captures:**
  * N11 (device configuration);
  * N12 (communications configuration);
  * N31 setpoints 1–20. Each must be selected first; that selection write is non-destructive and is itself audited;
  * N16 energy registers, N30 diagnostics and the meter clock, as references;
  * the last N22/N13 selections the admin tool sent. N22 is write-only and cannot be read back.
* **Storage:** each snapshot is stored as decoded JSON plus raw words in hex, with a SHA-256, under `~/.ab_admin/snapshots/<ip>/<UTC>_<session>.json`. Snapshots are never deleted automatically.
* **Restore** can target one table, one meter, a whole batch session, or the "undo last session" button. It shows a diff of the current values against the snapshot first.
* Restore tiers:

| Restore target | Tier |
|---|---|
| N11, N31 | T2 |
| N12 (IP, mask and gateway can drop the link) | **T3 only** |
| Energy presets | **T3 only** |
| Clock | never "restored" to an old time; offered as `set_time` instead |

* Every restore is itself snapshotted first, so it can be undone too.

## 5. Monitor transition to read-only CSP (monitor 1.8.0)

1. **Mapping.**
   * `csp_web_map.json` is generated from the websnap captures by matching web names and values to manual Table B.x elements.
   * Each match records the file, element, codec, scale, the **web unit string exactly as shown**, and the web display resolution.
   * Any entry that does not match automatically is left for you to review.
2. **Switch.** `DATA_SOURCE = web | csp | auto | shadow`, set by an environment variable so the exporter code is untouched.
   * `auto` chooses CSP or web **per table**: CSP where the map is verified, web elsewhere. If CSP fails for a meter, that meter falls back to web for that cycle.
3. **Shadow mode.**
   * The monitor publishes web data while the CSP reader runs alongside and writes a diff report per key.
   * Acceptance after 72 h:
     * 100 % of keys are present in both sources;
     * units are identical;
     * |Δ| is no more than half of the web display's last digit;
     * the CSP error rate is no higher than the web error rate.
4. **Production.** Switch to `auto`. Web stays as the fallback.

**Risk 1: the log pages.** Pages 7, 8 and 9 show F19, F20 and N21, which the card fills according to its **N22 log-selection state**. A read-only reader cannot change N22. If the card auto-increments the record on each read, CSP and web will show different records. Shadow mode detects this; if it happens, those three pages stay on web in `auto`.

**Risk 2: precision.** CSP gives full IEEE-754 float32 values, while the web shows rounded text. Grafana series will gain digits, but no names change. Nothing in the JSONs changes.

## 6. Waveform recorder (admin 0.2.0; uses T1 command writes)

### 6.1 Capture sequence

The sequence follows the manual's N30 note [1]:

1. Read N11 1.22 (oscillograph type) and the PT/CT ratios.
2. Trigger a capture through the N13 command word, or wait for a setpoint trigger.
3. Poll N30 element 35 (bit 0 = capture #1 ready, bit 3 = capture #2 ready). The manual allows up to 1.2 s.
4. Select the channel (N13 command 2 plus the channel number).
5. Read N29 repeatedly. Each read returns 48 points of one block, and the meter advances through blocks and then channels by itself.
6. **Release the hold** (N13). This is guaranteed by `try/finally` and by a watchdog, so an aborted run never leaves the meter holding the capture.

### 6.2 Scaling

From Table B.29 [1]: full scale is 4095 counts, equal to the peak of the RMS rating $X_{\max}$:

$$
x[n] \;=\; \underbrace{\frac{\sqrt{2}\,X_{\max}}{4095}}_{\text{secondary units / count}}\;\cdot\;\underbrace{\frac{N_{\mathrm{pri}}}{N_{\mathrm{sec}}}}_{\text{PT or CT ratio}}\;\cdot\;c[n]
$$

where $X_{\max}$ is:

* 138 V when the PT secondary is below 138 V, otherwise 399 V;
* 1.42 A for a 1 A module or 7.10 A for a 5 A module (.51 is a 5 A unit).

Secondary resolution per count:

| $X_{\max}$ | $\sqrt{2}\,X_{\max}/4095$ |
|---|---|
| 138 V | 0.047658 V |
| 399 V | 0.137795 V |
| 7.10 A | 2.452 mA |

Example: with a 4200:120 PT ($N_{\mathrm{pri}}/N_{\mathrm{sec}} = 35$), one count is $0.047658 \times 35 = 1.668$ V primary.

### 6.3 Capture length and transfer time

The capture length is the data count divided by $f_s$. Points per channel (N29 element 6) are 432, 1518, 2592 or 3036. Reads per channel are $\lceil \text{count}/48 \rceil$.

| Data count | Reads per channel | Length at 10.8 kHz | Length at 5.4 kHz | Length at 2.7 kHz |
|---|---|---|---|---|
| 3036 | 64 | 281 ms (16.9 cycles at 60 Hz) | 562 ms | 1124 ms |
| 2592 | 54 | 240 ms | 480 ms | 960 ms |
| 1518 | 32 | 141 ms | 281 ms | 562 ms |
| 432 | 9 | 40 ms | 80 ms | 160 ms |

Which count goes with which oscillograph type is read from the meter; the table covers every combination.

**Transfer time** (estimate, to be confirmed by the benchmark). The largest case is 7 channels × 64 reads = 448 reads. At 0.13 to 0.40 s per read, that is **about 1 to 3 minutes per capture**; a single channel takes about 8 to 26 s. The per-read range comes from two sources:

* Rockwell's performance graph [1, p. D-2], which shows about 30 ms per real-time item and about 300 ms per non-real-time item;
* the 0.1 s pacing the admin client uses.

**Conclusion:** the Powermonitor II records **triggered snapshots, not continuous waveforms**. At best its duty cycle is about 0.3 s of waveform per 1 to 3 min (under 0.5 %). True continuous recording needs separate acquisition hardware; see §8.

### 6.4 Output

* **vszh5** via `vszh5_writer` **0.0.32** (RFI Evaluator copy; §0A Q6). Each capture produces:
  * int16 raw counts plus scaled float64 datasets in V and A;
  * a time axis in s;
  * a `grid_page` with a voltage panel and a current panel;
  * page notes holding the meter, trigger time stamp (N29 elements 1–4), chronological reference, oscillograph type, $f_s$ and the PT/CT ratios.
* A session file grows capture by capture with `VeuszAppender`, so RAM holds only the capture in progress (7 × 3036 × 2 B ≈ 42 kB) and each capture is flushed to disk when it completes.
* An optional per-capture FFT computes THD and harmonics, for cross-checking against the meter's F23–F28.
  * numpy is the default. cupy is used when present, but at these sizes the CPU is usually faster.
  * Meters run in parallel, one thread each.
  * Captures from different meters are *not* phase-synchronous; communication jitter is roughly 0.1 s.
* **Changing the sample rate** means writing N11 1.22. That is a T2 whole-table write and goes through the snapshot and confirmation flow; the recorder never changes it on its own.

## 7. vszh5 writer survey (local files)

| Copy | Version | Modified | Size |
|---|---|---|---|
| `GBO_Power_RFI\PowerLineRFI\rfi_evaluator\vszh5_writer.py` (= attached file) | **0.0.32** | 2026-11-18 | 341,220 B |
| `GBO_PostProcessing\FitsAutoPlot\vszh5_writer.py` | 0.0.31 | 2026-11-16 | 336,238 B |
| `Maser Analysis\mhm2010_t4_workbench_v0.3.1\vszh5_writer.py` | 0.0.29 | 2026-11-10 | 239,419 B |
| `AB Power Meter Monitor\AB_Power_Meter_Monitor_1.7.0\vszh5_writer.py` | 0.0.19-line (AB 1.6.2) | – | 98,240 B |
| `EMF Envelope FFT\…` | older | – | 65,065 B |

The 0.0.31 header names a master copy in another Claude project (`claude/vszh5_writer.py` plus `claude/vszh5-writer-registry.md` in the "RF project"). This session cannot read that project.

**Plan:**

* Use **0.0.32** (RFI Evaluator, attached by the user) for the recorder; bump to 0.0.33 only if the recorder needs a writer change.
* The monitor's older copy is **not** swapped. 0.0.31 is a drop-in only for programs already on 0.0.25 or later, so a swap waits for an appender regression run.

## 8. Speed and trade-offs (expected; the benchmark confirms or corrects these)

| | Web scrape (today) | CSP read-only (proposed) | Admin / recorder (writes) |
|---|---|---|---|
| Requests per meter per cycle | 11 HTTP pages | 10 PCCC reads (N30 is read once and serves both page 6 and page 10) | – |
| Expected time per meter | unknown here: please send `ab_meter_poll_duration_seconds` from Grafana | ≈1.3–2.9 s (4 real-time tables at ≈0.03 s + 6 non-real-time at ≈0.3 s + 0.1 s pacing each) [1] | – |
| Precision | rounded display text | full float32 / int16 | full |
| Parsing risk | HTML layout | none (fixed binary tables) | none |
| Extra data available read-only | none | F40 combined, F23–F28 harmonics for the currently selected channel, raw N30 status | logs (via N22), all harmonic channels, waveforms (via N13) |
| Write capability | none | **impossible by design** (frame guard) | yes, tiered and audited |
| Load on the card | HTML generation is heavy for a 2000-era card | small binary replies | heaviest during waveform pulls |
| Failure modes | HTTP timeouts | CSP session drops; Keep Alive 30 s; the card reboots after 30 min of inactivity by default [1] | as for CSP; hold left set (mitigated by release-in-`finally`) |

**Continuous waveform alternative.** A dedicated recorder on the PT/CT secondaries, such as an IEC 61000-4-30 Class A power-quality instrument [3] or a DAQ with isolated transducers, sized to the harmonic-measurement framework in IEC 61000-4-7, is the only route to gap-free waveform recording [4]. Its data could be written with the same vszh5 writer.

## 9. Phases, versions and deliverables

| Phase | Deliverable | Writes to meters? |
|---|---|---|
| 0 | admin 0.0.2: offsets / websnap / bench / mac tools, tie flag, path fix | **no** |
| 1 | reader 0.0.1 + admin 0.1.0: split, frame guard, batch, snapshot/restore v2, MAC column, web compare default | admin only, on confirmation |
| 2 | monitor 1.8.0-rc1: DATA_SOURCE + shadow diff report; exporter and JSONs untouched | **no** |
| 3 | admin 0.2.0: waveform recorder + GUI tab + vszh5 0.0.32 export | T1 commands only |
| 4 | monitor 1.8.0: `auto` in production after shadow acceptance | **no** |

Every phase is tested against the emulator first: the emulator gains offset-ignore mode, a web index page with a MAC, an N29 waveform generator and log-pointer behaviour. Each phase is then run read-only on .51 and .54 before any write.

## 10. Information still needed (blocks Phase 0)

* **A.** From .51 and .54, the oscillograph type, sample rate, PT/CT ratios and firmware. The easiest way is the browser: open `http://10.16.130.51/0` (Device Configuration) and read "Oscillograph Type" plus the PT/CT primary and secondary values. Repeat for .54. Alternatively, a read-only CLI command (no writes):
  `python ab_admin_cli.py --ip 10.16.130.51 --json read N11 N30 --raw > n11_n30_51.json`
  Oscillograph type is N11 element 26: 0 = V2.10 mode, 1/2 = 10.8 kHz (1 or 2 captures), 3/4 = 5.4 kHz, 5/6 = 2.7 kHz. The master FRN is N30 element 6; types 1-6 need firmware V3.00 or later.
* **B.** Web timing baseline. Use either the PowerShell timing loop in the handoff, or the exporter run locally:
  `python ab_prometheus_exporter.py --ips 10.16.130.51,10.16.130.54 --count 5 --interval 30`
  While it runs, open `http://localhost:9184/metrics` and look for `ab_meter_poll_duration_seconds`.

## References

| # | Reference (IEEE style) |
|---|---|
| [1] | Rockwell Automation, *Bulletin 1403 Ethernet Communications Card Installation Instructions (Cat. No. 1403-NENET)*, Publ. 1403-IN005A-EN-P, Jun. 2000, App. B (Tables B.29, B.30), App. D (p. D-2). Local copy: `PowerMeter_Manuals\abb_1403-in005_-en-p.pdf`. Online: https://literature.rockwellautomation.com/idc/groups/literature/documents/in/1403-in005_-en-p.pdf |
| [2] | Rockwell Automation, *CIP and PCCC*, v1.1. [Online]. Available: https://dev2-aem.rockwellautomation.com/content/dam/rockwell-automation/sites/downloads/pdf/CIPandPCCC_v1_1.pdf ; command set per Rockwell *DF1 Protocol and Command Set Reference Manual*, Publ. 1770-6.5.16 (Rockwell URL not verified in this session) |
| [9] | Rockwell Automation, *Bulletin 1403 Powermonitor II Firmware V3.xx* release notes, Publ. 1403-RN001. [Online]. Available: https://literature.rockwellautomation.com/idc/groups/literature/documents/rn/1403-rn001_-en-p.pdf |
| [3] | *Electromagnetic compatibility (EMC) – Part 4-30: Testing and measurement techniques – Power quality measurement methods*, IEC 61000-4-30, Ed. 4. [Online]. Available: https://webstore.iec.ch/en/publication/71611 |
| [4] | *IEEE Recommended Practice for Monitoring Electric Power Quality*, IEEE Std 1159-2019. [Online]. Available: https://standards.ieee.org/ieee/1159/6124 |
| [5] | D. C. Plummer, "An Ethernet Address Resolution Protocol," RFC 826, IETF, Nov. 1982. [Online]. Available: https://www.rfc-editor.org/rfc/rfc826 |
| [6] | IEEE Registration Authority, OUI 00-00-BC (Rockwell Automation); lookup: https://maclookup.app/macaddress/0000bc |
| [7] | Rockwell Automation, *Bulletin 1403 Powermonitor II Instruction Sheet*, Publ. 1403-IN001A-US-P. Local copy: `PowerMeter_Manuals\abb_1403-in001_-en-p.pdf` |
| [8] | J. Sanders, *Veusz – a scientific plotting package*. [Online]. Available: https://veusz.github.io/ |
