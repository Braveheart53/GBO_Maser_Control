---
doc_title: AB Power Meter software - architecture
version: 0.0.1
date: 2026-12-07
applies_to: monitor 1.9.2, ab_meter_reader 0.0.2, ab_live_plots 0.2.0, AB Admin 0.7.0, exporter 0.3.0, Grafana builder 0.1.0, vszh5_writer 0.0.33 (master)
author: William W. Wallace, NRAO/GBO
---

# AB Power Meter software - architecture

**Audience:** software engineers who maintain or extend the tools, and reviewers who need to know what touches the meters and how.

**Related documents:**

- `AB_Operator_Runbook.md`: the site procedures.
- `AB_Onboarding_Software_Team.md`: setup and conventions.
- `README.md` and `AB_Admin_Module/README_admin.md`: the reference manuals.
- `CHANGELOG.md`: the history of changes.

---

## 1. Context and goals

The Green Bank site has five Allen-Bradley **Bulletin 1403 Powermonitor II** meters. Each is a 1403-MM master module with a **1403-NENET Ethernet card** (card firmware FRN 202) [1], [2].

| IP | Name | Master firmware | Status 2026-12 |
|---|---|---|---|
| 10.16.130.50 | East Feeder and 40ft | - | not connected yet |
| 10.16.130.51 | GBT | FRN 304 (V3.04) | connected; L3 CT reversed (see the wiring guide) |
| 10.16.130.52 | 20m and 85-1 and Interferometer | - | not connected yet |
| 10.16.130.53 | 140ft | - | not connected yet |
| 10.16.130.54 | Main Site Feeder | FRN 306 (V3.06) | connected; clock about 9 h 31 min behind and deliberately not set yet |

The connected meters use PT 2400:120 (20:1) and CT 200:5 (40:1).

**Goals**

1. **Monitoring (read only).** Log every meter continuously to files, Prometheus and Grafana, with no possibility of changing a meter.
2. **Administration (controlled writes), kept separate from monitoring:**
   - inventory (MAC, ratios, firmware);
   - clock setting;
   - waveform (oscillograph) capture;
   - logs and harmonics;
   - configuration changes behind safety tiers, with backup, audit and undo.
3. **Constraints:**
   - Python 3.7 on the production host (RHEL).
   - Qt GUIs through Qt.py (admin) or qtpy (monitor), on PySide6.
   - Native Veusz `.vszh5` output.
   - Nothing is ever written to GitHub from these tools.

---

## 2. High-level design

![System context](figures/ab_sys_context.png)

There are **two independent programs**. They share no process, port or write path.

| Program | Talks to the meter with | Can it write to a meter? |
|---|---|---|
| **AB Power Meter Monitor** `ab_power_meter_monitor.py` (+ `ab_meter_reader/`, `ab_live_plots.py`, `ab_prometheus_exporter.py`) | CSPv4 **typed reads only** (default), or HTTP web pages | **No.** The reader has no write builder, and its transport refuses every frame except read, echo and diagnostic status (`ro_transport.ALLOWED_FRAMES`). A static test checks that no write code exists. |
| **AB Admin** `AB_Admin_Module/` (`ab_admin_cli.py`, `ab_admin_gui.py`, package `ab_admin/`) | CSPv4 reads and **tiered writes**; HTTP for the web cross-check and the MAC | **Yes.** Every write needs an access tier and a typed confirmation, and is audited (section 6). |

---

## 3. The meter interface

### 3.1 Two ways in

| Path | Port | Content | Used by |
|---|---|---|---|
| **CSPv4 "AB Ethernet"** | TCP 2222 | PCCC commands to SLC-style data files. **N** = 16-bit integer files N11 ... N32; **F** = 32-bit float files F14 ... F40. | monitor (read), admin (read/write) |
| **Embedded web server** | TCP 80 | 11 pages (0-10) rendered from the same tables. The index page `/` carries the MAC address. | monitor (web / shadow / fallback), admin (compare, MAC) |

Web page to table: 0 N11, 1 N12, 2 F14, 3 F15, 4 N16, 5 F17, 6 N30, 7 F19, 8 F20, 9 N21, 10 N30.

### 3.2 PCCC commands used [3]

| Command | CMD / FNC | Who |
|---|---|---|
| Echo | 0x06 / 0x00 | both |
| Diagnostic status | 0x06 / 0x03 | both |
| SLC typed read (3 address fields) | 0x0F / 0xA2 | both |
| SLC typed write | 0x0F / 0xAA | **admin only** |

- A whole table fits in one reply of at most 236 bytes. The cards accepted up to 252 bytes.
- The admin tool and the monitor read **whole tables**, one request per table.

### 3.3 Element numbering (measured 2026-12-04)

The site cards return manual element *p* for PCCC offset *p*, and clamp offset 0 to element 1. The **element base is therefore 0**, where element base is defined as the manual element number that maps to PCCC offset 0.

Consequences:

- Whole-table reads from offset 0 are correct under either base.
- Partial reads are one element early under base 1.
- In particular, the N30 write-status words (elements 36-37) came back as elements 35-36: General Purpose Status bits (0x0002 / 0x0003) and the block id. That produced the false "wrong password" messages before admin 0.4.0.

The admin tool now measures the base:

- It reads N30 whole, then 2 elements at offset 5.
- N30 elements 5-7 are the constants 1403, FRN and options.
- It stores the result per meter in `meters.json`.
- It checks again before every write (`ensure_element_base`). If the base cannot be decided, the write is refused.

### 3.4 Write-status words

N30 element 36 is the **Block Write Error Block Size ID** and element 37 is the **Parameter Number** [2].

- The size id is the *element count* of the refused table: 22 = N13, 9 = N22.
- `[0, 0]` means the last block write was accepted.

---

## 4. Monitor architecture

![Monitor poll data flow](figures/ab_monitor_flow.png)

### 4.1 Poll cycle
- `poll_cycle(cfg)` starts one worker thread per meter, so meters are polled in parallel.
- Inside a meter, the tables are read one after another, because the card answers one request at a time.
- A dead meter is skipped quickly (`SKIP_PAGES_WHEN_UNREACHABLE`) and retried on the next poll.

### 4.2 Data sources (`DATA_SOURCE`, `--data-source`, `AB_DATA_SOURCE`)

| Mode | Reads | Writes into the table dicts | Purpose |
|---|---|---|---|
| `csp` (default) | 10 tables over CSP; N30 serves pages 6 and 10 | `rows_to_table()`, which builds the **same dict** as `parse_html_table()` | Fast (0.47 s per meter against 1.55 s web, bench 2026-12-04), full float values |
| `web` | 11 HTML pages | `parse_html_table()` | The 1.7 behaviour |
| `shadow` | web pages **and** CSP tables | web values | Verification: every row is compared and logged to `logs/shadow_<date>.csv` |

- **Fallback.** A CSP error on a page logs a warning. The rest of that poll then uses the web pages (`CSP_FALLBACK_TO_WEB = 1`).
- **Map.** `ab_meter_reader/csp_web_map.json` turns table elements into web rows: index, name, codec, element and type. It reproduces the web page quirks, such as the shifted demand labels on page 5.
- **Shadow verdicts:**
  - `same`;
  - `live` (real-time pages move between the two reads; tolerance up to 35 %);
  - `truncated` (the N16 energy words hold whole kWh, while the web shows a fraction);
  - `known` (Fiber Loop Back: the web shows 64, the table -3);
  - `DIFFERENT`, which is a real map error.

### 4.3 Store and outputs
- **Store.** `TIME_SERIES_STORE` holds `ip -> table -> {timestamps, columns, units}` in RAM.
- **Writers:**
  - CSV and Markdown are appended every poll;
  - `.vszh5` is appended in place (`vszh5_writer.VeuszAppender`);
  - FITS and XLSX are rewritten every N polls, atomically.
- **RAM flush.** The writers persist first, then the rows are freed. The flush triggers on store size, process RSS or system RAM %.
- **`.vszh5` names (1.9.1):** datasets are named like their legend.
  - Pattern `<meter>_<parameter>_<unit>`, e.g. `GBT_L1_Current_A`.
  - Time axes are `GBT_Voltage_Current_datetime`.
  - Pages are `GBT_Voltage_Current_p1`.
  - The file's index (`/VszAppend/abmeter_index`) maps table and parameter to the dataset name.
  - Older files are renamed in place on the next append (`VeuszAppender.rename()`, writer 0.0.33).

### 4.4 Exporter, Prometheus, Grafana
- `ab_prometheus_exporter.py` 0.3.0 uses the monitor as a library. On port 9184 it serves `ab_meter_value{ip,table,parameter,unit}`, the health metrics and, since 0.3.0, `ab_meter_info{ip,name}`.
- **One meter list and one set of names.** The exporter polls the monitor's `IP_LIST` and names the meters with `METER_NAMES`; these equal the admin tool's `SITE_METERS` (checked by the admin test `TestNamesMatchMonitor`).
- `ab_grafana_dashboard.py` 0.1.0 titles per-ip rows `Meter 10.16.130.51  GBT`, as in the admin tool and the monitor tabs. Grafana only *queries* Prometheus, so the meters shown are the exporter's `--ips`.
- `AB_DATA_SOURCE` reaches the exporter through the environment. The service and `.bat` templates pin `web` until the shadow review; `csp` then needs TCP 2222 from the exporter host to the meters.
- Set-up, hand-off checklist and checks: `monitoring/README_monitoring.md`.

### 4.5 GUI
- One tab per meter, titled `IP  name` from `METER_NAMES`.
- `ab_live_plots.MeterPanel` (pyqtgraph) provides crosshair, legend column, zoom and pan.
- There is a dark/light menu, and pop-up help on every control (1.9.0).

---

## 5. Admin architecture

### 5.1 Package layout (`AB_Admin_Module/ab_admin/`)

| Module | Responsibility |
|---|---|
| `pccc.py`, `transport_csp.py` | PCCC frames and the CSPv4 session |
| `codec.py`, `schema_pm2.py` | Encodings and all 23 data files of 1403-IN005A App. B, with a write tier per field |
| `client.py` | `MeterAdminClient`: read and decode; plan, execute, verify and restore; element-base check |
| `safety.py` | Tiers, passwords (`PasswordBook`), backups, audit log, meter locks |
| `registry.py` | Per-meter settings in `meters.json`: element base, `clock_sync`, `clock_trim_s`, name |
| `commands.py` | Named N13 commands, N22 log selection, `read_harmonics()` |
| `batch.py` | Multi-meter write sessions: snapshot, web compare, one confirmation, restore / undo |
| `diag.py` | Read-only inventory, offsets test, websnap, bench, wiring check |
| `clocksync.py` | Clock setting from an NTP-disciplined PC |
| `waveform.py` | Oscillograph capture and `.vszh5` recording |
| `gui_help.py` | Pop-up help texts |

### 5.2 Write path

![Admin write path](figures/ab_admin_write.png)

Every write follows one path, `MeterAdminClient.execute`:

1. Policy tier check.
2. Password: per meter or shared, never stored.
3. Element-base check.
4. Meter lock.
5. Stale-plan check and backup (configuration tables).
6. N30 status before the write.
7. **Single** block write, never retried.
8. N30 status after the write.
9. Read-back (configuration tables).
10. Audit record.

### 5.3 Safety tiers

| Tier | Allows | Extra gate |
|---|---|---|
| 0 read only | Nothing written | - |
| T1 operational | Clock, logs, min/max clear, oscillograph and harmonic channel commands | Typed confirmation, password |
| T2 configuration | Demand, snapshot, setpoints without relay actions | Same |
| T3 CRITICAL | PT/CT, wiring mode, IP settings, relays, resets | `AB_ADMIN_ALLOW_CRITICAL=1` |

### 5.4 Clock sync

The meters have no NTP client [2], so `clocksync` uses the N13 *Set Time* command. Each meter's clock is measured at the midpoint of the read's round trip:

$$
\Delta t = t_\text{meter} - \frac{t_\text{send} + t_\text{reply}}{2}
$$

- A meter is written only if $|\Delta t| >$ the threshold (default 2 s) **and** its `clock_sync` setting is on. .54 is off by decision.
- The written value is $T + t_\text{trim}$:
  - $T$ is the target instant, on the meter's 1/100 s grid;
  - the write is sent at $T - \mathrm{RTT}/2$;
  - $t_\text{trim}$ is a per-meter calibration (.51 sat 1.1-1.6 s behind).
- After the write, the skew is measured again and a *suggested trim* is reported.

### 5.5 Waveform capture

![Waveform capture](figures/ab_waveform.png)

**Type 0 on site.**

- Ch-A = V1, Ch-B = I1.
- 2592 points per channel at $N_c = 184.92$ points per line cycle, so

$$
f_s = N_c \cdot f_\text{line} \approx 184.92 \times 59.99 \approx 11.09\ \text{kHz},
$$

  which is about 14 cycles.
- $N_c$ is measured on every capture from the rising zero crossings (linear interpolation, median spacing). $f_\text{line}$ comes from F14.

**Scaling** (1403-IN005A Table B.29):

$$
x = c\,\sqrt{2}\,\frac{X_\text{max}}{4095}\,\frac{\text{primary}}{\text{secondary}},\qquad
X_\text{max}=\begin{cases}138\ \text{V} & V_\text{sec}<138\ \text{V}\\ 399\ \text{V} & \text{otherwise}\end{cases},\quad
7.10\ \text{A (5 A module)}
$$

- Every capture records the waveform RMS divided by the F14 RMS (F14 is read before and after). The first captures read about 2 % low for voltage; this is still open.

**Time axes.**

- `_t_s` is seconds from the first sample.
- `_t_local` and `_t_utc` are Veusz date datasets.
- The absolute time is the PC (NTP) time of the trigger write minus the pretrigger cycles.
- The meter's own stamp is kept as read.

### 5.6 Power-factor sign and the wiring check

The meter reports $\operatorname{sign}(\mathrm{PF}) = -\operatorname{sign}(P\,Q)$ (1403-IN001A Fig. 4.3 / Table 4.5) [1]. A negative PF is therefore *lagging*, not a fault.

`diag.wiring_check` uses F14/F15 to flag:

- a single phase in quadrant III while the others import;
- current unbalance above 50 % with balanced voltages.

If inverting one phase balances the currents ($I^-/I^+$ from 134 % to 1 % on .51 L3), that phase's CT is reversed.

---

## 6. Key decisions and trade-offs

| Decision | Why | Trade-off |
|---|---|---|
| Admin tool separate from the monitor | A monitoring host must never be able to change a meter | Two code bases share protocol code by copy (`ab_meter_reader` is a stripped read-only subset) |
| Read whole tables | One request per table; robust against the offset quirk | Slightly more bytes than partial reads |
| CSP as the default source, with web fallback | 3.3x faster, full floats, less load on the card | Map maintenance; verified by shadow mode before switching production |
| Shadow before production switch | Proves row-by-row equality on real meters | 24-72 h of extra web traffic |
| Element base measured, never assumed | The site cards differ from standard SLC numbering | 2 extra small reads before the first write of a process |
| Writes never retried | A retried write could apply twice (e.g. a toggle command) | A network glitch means "status unknown"; the operator re-checks |
| One master `vszh5_writer` (0.0.33) | Avoids version collisions across projects | The registry must be checked before a bump (`vszh5_writer_version_check_2026-12-07.md`) |
| Legend-style dataset names, renamed in place | Readable Veusz documents; no data copy | Scripts must look names up in the index |
| Python 3.7 language level | Production RHEL host | No walrus or other 3.8+ features; checked with the py37 test environment |

---

## 7. Data and state locations

| What | Where |
|---|---|
| Monitor outputs | `OUTPUT_BASE_DIR` (default `./ab_meter_output`): `csv/`, `logs/`, `veusz/`, `fits/`, `xlsx/`, `spill/`; shadow logs in `logs/shadow_<date>.csv` |
| Admin state | `%USERPROFILE%\.ab_admin` or `~/.ab_admin` (`AB_ADMIN_HOME` overrides): `meters.json`, `audit.jsonl`, `clocksync.jsonl`, `backups/`, `sessions/`, `locks/` |
| Waveform recordings | `.vszh5` chosen by the operator (default `<state dir>/waveforms.vszh5`) |
| Releases | 7z bundles in `C:\Users\wwallace\Claude\Projects\AB Power Meter Monitor\`; plans and handoffs in `docs/plans/` |

---

## 8. Known limits (2026-12-07)
- **.54 clock** is not set, by decision.
- **.51 hardware:** the L3 CT is reversed, and the N29 oscillogram stamp reads invalid (battery?).
- **Waveform voltage scale** reads about 2 % low; to be confirmed with the RMS ratio of new captures.
- **Energy counters** over CSP are whole units, because N16 carries no fraction.
- **Firmware:** no field update path is documented for the 1403-MM or the 1403-NENET.

## References
| # | Reference (IEEE) |
|---|---|
| [1] | Rockwell Automation, *Bulletin 1403 Powermonitor II Instruction Sheet*, Pub. 1403-IN001A-US-P. [Online]. Available: https://literature.rockwellautomation.com/idc/groups/literature/documents/in/1403-in001_-en-p.pdf |
| [2] | Rockwell Automation, *Bulletin 1403 Ethernet Communications Card Installation Instructions*, Pub. 1403-IN005A-EN-P, App. B. [Online]. Available: https://literature.rockwellautomation.com/idc/groups/literature/documents/in/1403-in005_-en-p.pdf |
| [3] | Rockwell Automation, *DF1 Protocol and Command Set Reference Manual*, Pub. 1770-6.5.16, 1996. [Online]. Available: https://literature.rockwellautomation.com/idc/groups/literature/documents/rm/1770-rm516_-en-p.pdf |
| [4] | Rockwell Automation, *Bulletin 1403 Powermonitor II Firmware V3.xx Release Note*, Pub. 1403-RN001B-EN-P, 2001. [Online]. Available: https://literature.rockwellautomation.com/idc/groups/literature/documents/rn/1403-rn001_-en-p.pdf |
