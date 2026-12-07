---
title: AB Reader / Admin / Waveform - next-step plan after first real-meter tests
version: 0.0.7
date: 2026-12-07
supersedes: AB_Reader_Admin_Waveform_Plan_v0.0.6.md
inputs: user test run 2026-12-04 (inventory, wiring, offsets, bench, clocksync, wave, GUI screenshots, audit.jsonl, clocksync.jsonl, verify_20261204_142603.csv/json, bench_20261204_143157.*)
bundle: AB_Power_Meter_Monitor_1.8.0_admin_0.3.1_2026-12-04.7z (unchanged - no code edited in this step)
---

# Plan v0.0.7 - after first real-meter tests

## 0. Standing decisions (unchanged, plus new)
- Never write to GitHub; all deliverables go to the bracca folder `C:\Users\wwallace\Claude\Projects\AB Power Meter Monitor\` plus the project.
- Python 3.7 target; a full 7z bundle after every code update.
- **NEW:** .51 clock is set. **Do NOT set .54 yet.** Scheduled clocksync must run with `--ips 10.16.130.51` only, until the user says otherwise.
  Add a per-meter `clock_sync: false` flag in `meters.json`; clocksync skips flagged meters even if they are listed.

## 1. What the results showed
| Item | Result | Meaning |
|---|---|---|
| bench | CSP 0.47 s vs web 1.53-1.55 s per meter (3.3x); web had 3 timeouts of about 8 s on .54, CSP had 0 errors | CSP confirmed; switch after shadow |
| offsets | single-element reads land ONE ELEMENT EARLY on both meters; replies up to 252 B accepted | **element base must be 0** for anything addressed by offset (all writes) |
| probe | "element_base 1: 3/3 OK, 0: 3/3 OK -> 1" | probe is wrong: whole-table reads cannot tell the base; must use the single-element test |
| clocksync CLI (base 1) | audit: "write-rejected [2,0]", yet 10 s later .51 read 2026-12-04 with -1.13 s skew | the write DID land; N30 error words are sticky (last error, not this write's) - see 2.2 |
| residual skew after set | constant -1.09 to -1.17 s over 6 checks | meter applies the time about 1.1 s late, or drops the 1/100 s; calibrate (2.4) |
| wave (CLI, no --element-base) | trigger [3,0] / [2,22], release [2,0] / [2,22] | base-1 offset write and/or stale N30 status; it is NOT the password |
| GUI waveform with panel base 0 | still failing | Waveform tab builds its own clients and ignores the panel's element base (and its tick boxes) |
| N22 log select | base 1 -> "[2,0]" (block 2 is N13: a stale error from the waveform tries); base 0 -> write-ok | confirms both the base-0 and the stale-status findings |
| Min/Max first param 80 or 76 with 10 records | [9,2] = N22 element 2 (record count) out of range | start + count runs past the last Min/Max parameter; clamp it |
| harmonics F23-F28 | all 0, channel "unknown (0)" | no harmonic channel selected; needs the N13 "harmonic channel" command (tier 1) before reading |
| inventory MAC | "web index: timed out" | the index page is slow; MAC blank |
| verify_map | .51: 624 same / 85 live / 50 DIFFERENT; .54: 488 / 128 / 27 | see 2.7 |

## 2. Code work (admin 0.4.0, monitor 1.8.1, reader 0.0.2)

### 2.1 Element base (highest priority, blocks waveform)
- Default element base **0** for card FRN 202 / meter FRN 304/306.
- `probe` uses the single-element offset test, not whole-table reads.
- Store `element_base` and `element_base_verified_utc` per meter in `meters.json`; the CLI and GUI read it from there.
- **Write interlock:** refuse any write to a meter whose element base has not been verified. Shifted writes can land in the wrong element.
- The GUI Waveform, Meters and Logs tabs all use one client factory that takes base, port, timeout and max-bytes from the left panel or the registry.

### 2.2 Write-result logic (stale N30 error words)
- Read N30 "block write error" ID and parameter BEFORE each write and again AFTER it.
- Report "rejected" only if the words changed after the write, or if the PCCC STS is non-zero.
- When the words are unchanged and non-zero, report "accepted (N30 shows an older error: block X, parameter Y)".
- Verify writes by read-back where possible: set_time by measuring skew; oscillograph by N30 element 35 bit 0 or the N29 timestamp; N22 by reading the log.
- Add the decoded block name to messages (2=N13, 9=N22, ...), using the table from 1403-IN001A App. B (N30 description). Check the mapping against the manual before shipping.

### 2.3 Waveform
- Fixes 2.1 and 2.2 first, then a step trace: `--debug-steps` logs every write and read with time, status and N30 before/after.
- The release step runs only if the trigger was accepted. A failed release is a warning, not the capture result.
- The GUI Waveform tab takes its meter list from its own tick boxes. The default is unticked; tick states are remembered per IP.
- Command bits for type 0 (FRN <= V2.10 compatible): re-check cmd1 b4 (trigger) and b3 (release) and the N29 channel select against Table B.7/B.29 for FRN 304/306.

### 2.4 Clock sync
- Calibrate the residual: add `--trim S` (default 0). Measure 5 sets on .51 and pick the median, likely about +1.1 s. Store the trim per meter in the registry.
- Test the hundredths: set a target of xx.00 and of xx.50 and compare the residuals.
- Honour `clock_sync: false` (.54).

### 2.5 Logs / harmonics
- Min/Max: clamp the record count to `last_param - first + 1`. Read the parameter list and its maximum from Table B.21 (check whether FRN 304 lists L4 IEEE THD as 80).
- Harmonics: a "Select channel and read" button in Tables F23-F28 (tier 1 N13 command, wait one update, read), and a CLI `harmonics --ips --channel`.

### 2.6 GUI cosmetics
- Qt.py QtMultimedia warnings are harmless (PySide6 build without multimedia DLLs). Silence them by filtering that stderr message around the import.
- Inventory: web index timeout raised to 10 s with one retry; fall back to the MAC cached in the registry.

### 2.7 Map fixes (from verify)
- **Live rows:** almost all DIFFERENT and live rows are real-time values sampled about 0.1-0.5 s apart (power, PF, currents, demand, Time ±1 s). Compare against the same-cycle F15 timestamp, or widen the tolerance for live rows. This is not a map error.
- **Energy truncation:** kWh/kvarh Reverse shows -185.59 on the web vs -185.0 from CSP, and -3.179 vs -3.0. The N16 integer split loses the fraction. Combine all of the N16 elements for each counter (Table B.16), or read the float file if there is one.
- **Fiber Loop Back:** web 64 vs CSP -3 on pages 6 and 10. The decode is wrong: check the N30 element type and bitfield, and whether the web shows a different element.
- **Config floats:** PT primary 2399.999756 on the web vs 2399 from N11. Keep pages 0 and 1 on web or float as planned, or map them to F-file equivalents if any exist.

### 2.8 Monitor vszh5 trace names (user request)
- Dataset names follow the legend: `<meter name>_<parameter>_<unit>`, for example `GBT_L1_Current_A` and `Main_Site_Feeder_Total_Real_Power_W`.
  Sanitise to `[A-Za-z0-9_]` and make names unique. Each dataset also gets the `vsz_name` attribute and the full human label as its `key`.
- Write a `name_map` (old to new) into the file metadata. Keep an option `VSZH5_LEGACY_NAMES=1`.
- Apply the same rule to the admin bench and waveform files (e.g. `GBT_V1_V`, `GBT_I1_A`; bench `GBT_web_cycle_s`).
- The Prometheus exporter and Grafana JSON are not touched.

### 2.9 Tests
- Emulator: model the one-early offsets, the sticky N30 error words and the clock-apply delay, so 2.1-2.4 are tested without the meters.
- Keep all 51 existing tests passing; add tests for the interlock, the stale-status logic, the tick-box selection and the name sanitiser.
- Rebuild and verify the 7z, commit to bracca, update the handoff.

## 3. User tests possible NOW (no new code)
1. Waveform with base 0 (this is the key test):
   `python ab_admin_cli.py --element-base 0 --tier 1 wave --ips 10.16.130.54 --channels all --out first.vszh5 --execute`
   If it still fails, immediately read N30 (Tables tab) and N29 element 1, and send the Diagnostics probe text.
2. Min/Max with a short range: first parameter 80, records 1 (GUI Logs, base 0). Send the result.
3. Weekend shadow run (step 5) as planned: `--data-source shadow`.

## 4. Data still needed
- Output of the tests in section 3.
- Shadow logs, 24-72 h.
- The electrician's .51 L3 CT finding and the .51 battery check.
- Whether .54 may later be clock-synced, and when.
