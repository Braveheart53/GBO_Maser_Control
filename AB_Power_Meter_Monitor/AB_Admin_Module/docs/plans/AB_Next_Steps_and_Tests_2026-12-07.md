---
title: AB Power Meter - next steps and tests (monitor 1.9.2, admin 0.7.0)
date: 2026-12-07
bundle: AB_Power_Meter_Monitor_1.9.2_admin_0.7.0_2026-12-07.7z
location: C:\Users\wwallace\Claude\Projects\AB Power Meter Monitor\
supersedes: the "Next tests" list in HANDOFF_2026-12-07_admin0.5.0_monitor1.8.1.md
---

# Next steps and tests - monitor 1.9.2 / admin 0.6.1

## Results so far (2026-12-07, real meters) and what changed

| Step | Result | Action |
|---|---|---|
| 2 offline tests | Admin 56/56 OK on bracca (py3p12); monitor suites pass | none |
| 3.1 probe | .51 and .54: element base 0 measured and saved; FRN 304 / 306; block write error 0 | none |
| 4 settings, harmonics | N11 1.28 / 1.29 writes on .51 work; harmonics button works | none |
| 4.6 Min/Max 80 + 10 | 5 records plus an empty 6th row; all stamps invalid and values 0 | 6th row fixed (commands 0.4.1). Params 80-84 are L4 (neutral) quantities: re-read from parameter 1 to judge the log / battery |
| 5 Waveform, local axis | ticks showed only "03.870" | admin 0.7.0: whole ISO-8601 instant on every major tick (GUI and Veusz) |
| 5 Read settings | channel ticks not changed | admin 0.7.0: ticks set to the recorded channels (e.g. V3 + I3) |
| Monitoring names | Grafana rows by IP only | exporter 0.3.0 `ab_meter_info{ip,name}`; Grafana builder 0.1.0 rows "Meter 10.16.130.51  GBT" |
| 7 shadow run | pending (weekend) | - |

**Next on the meters:**
- **4.6b:** `log minmax --first-param 1 --count 10` on .51 and .54. Valid stamps there mean the log and clock work, and params 80-84 are just not measured.
- **5 again:** with 0.7.0, check the ISO ticks with Local and UTC, and Read settings with a meter set to V3 / I3.

## 0. Versions in this bundle

| Component | Version | What changed since the last real-meter run |
|---|---|---|
| `ab_power_meter_monitor.py` | **1.9.2** | Ships the master `vszh5_writer.py` 0.0.33 (1.9.2). Every `.vszh5` dataset has a legend-style name, and existing files are renamed in place (1.9.1). GUI tabs show `IP  name`. Pop-up help. Shadow verdicts `truncated` / `known`. |
| `vszh5_writer.py` (monitor **and** admin) | **0.0.33** | Master 0.0.32 (RFI Evaluator) plus `VeuszAppender.rename()`. The AB-only "0.0.20" from the 1.9.1 bundle is withdrawn (number collision); see `vszh5_writer_version_check_2026-12-07.md`. |
| `ab_live_plots.py` | **0.2.0** | Pop-up help on the plot controls and legend columns. |
| `ab_meter_reader/` | **0.0.2** | Compare verdicts and map notes. |
| `tests/run_all_tests.py` | **0.0.5** | New suites: `legend_names`, `reader_readonly`, `csp_source`. |
| `AB_Admin_Module` (`ab_admin`) | **0.6.1** | The fixes listed below, plus pop-up help. |

Admin changes since the last real-meter run:
- Element base is measured and re-checked before every write. This was the cause of the "wrong password" messages.
- Per-meter passwords (option).
- Waveforms: sample rate measured, RMS check, legend names, time axis (capture / local / UTC).
- Clock trim and per-meter exclusion.
- Min/Max range clamped.
- Harmonics: select a channel, then read.

Dataset names written by the monitor (1.9.1):

| Kind | Name pattern | Example |
|---|---|---|
| Parameter | `<meter>_<parameter>_<unit>` | `GBT_L1_Current_A`, `Main_Site_Feeder_Total_Real_Power_W` |
| Date / Time / repeated parameter | `<meter>_<table>_<parameter>` | `GBT_Real_Time_Power_Time` |
| Time axis of a table | `<meter>_<table>_datetime` | `GBT_Voltage_Current_datetime` |
| Page | `<meter>_<table>_p<n>`, `<meter>_overlay_<group>` | `GBT_Voltage_Current_p1`, `GBT_overlay_Current_A` |

Waveform datasets written by the admin tool (0.4.0 and later):
- `c001_GBT_V1_V`, `c001_GBT_I1_A`
- `c001_GBT_V1_counts`
- `c001_GBT_t_s`, `c001_GBT_t_local`, `c001_GBT_t_utc`

## 1. Before you start
0. **Writer version.** Check the RF project's `vszh5-writer-registry.md`, and the computer wallerlapacer, for a `vszh5_writer` above 0.0.32. If you find one, tell me and I will renumber 0.0.33.
1. **Back up the existing monitor outputs.** Copy the `veusz\` folder of the running monitor, for example `ABMeter_10_16_130_51.vszh5`.
   - Monitor 1.9.1 renames the datasets inside those files on its first append. The data are not copied or changed, but scripts that look up the old names (`51_Voltage_Current_Table_L1_Current`) must read the file index instead.
   - To keep the old names, set `VSZH5_LEGACY_NAMES = 1`.
2. Close Veusz on the monitor's `.vszh5` files. An open file only postpones the append and the renaming to the next poll.
3. Extract the 7z over a **copy** of the repo folder, or anywhere, never over the production host's folder. The folder name `AB_Power_Meter_Monitor_1.7.0` is kept so it extracts straight over the repo folder.

## 2. Offline self-tests on bracca (no meter access)

```
cd <extract>\AB_Power_Meter_Monitor_1.7.0
python AB_Admin_Module\tests\run_admin_tests.py
python tests\run_all_tests.py --quick
```

**Expect:**
- Admin: `Ran 56 tests ... OK`.
- Monitor: every suite `PASS`. `gui_soak` needs PySide6; `live_plots` GUI checks need qtpy, PySide6 and matplotlib.

**Send back:** the two console outputs, or the zip that `run_all_tests` writes.

## 3. Admin tool - read-only checks (from `AB_Admin_Module`)

| # | Command | Expect |
|---|---|---|
| 3.1 | `python ab_admin_cli.py probe --ip 10.16.130.51` (then `.54`) | `-> element base 0 measured (... elements 5-6); saved` |
| 3.2 | `python ab_admin_cli.py meter-settings --ips site` | Element base 0 for .51 and .54 |
| 3.3 | `python ab_admin_cli.py inventory --ips 10.16.130.51,10.16.130.54` | Status ok or partial; MAC filled (web, or registry fallback) |
| 3.4 | `python ab_admin_cli.py clocksync --ips 10.16.130.51,10.16.130.54` | .51 about -1.x s "ok"; .54 "would set (dry run)" |

## 4. Admin tool - settings and writes (T1)

| # | Command | Expect / send back |
|---|---|---|
| 4.1 | `python ab_admin_cli.py meter-settings --ips 10.16.130.54 --clock-sync off` | .54 shows Clock sync OFF; the clocksync dry run says "excluded" |
| 4.2 | `python ab_admin_cli.py --tier 1 clocksync --ips 10.16.130.51 --execute` (type `SYNC CLOCKS`) | Action `set`, plus a "Suggested trim s" value. Send the console output. |
| 4.3 | `python ab_admin_cli.py meter-settings --ips 10.16.130.51 --clock-trim <suggested>` | Then repeat 4.2 with `--threshold 0.5`; the skew afterwards should be under 0.3 s |
| 4.4 | `python ab_admin_cli.py --tier 1 wave --ips 10.16.130.51,10.16.130.54 --channels all --out w.vszh5 --time-axis local --execute` (type `CAPTURE 2 METERS`) | Per meter: `fs about 11090 Hz (184.9 points/cycle)`, first-sample time in local and UTC, the RMS ratio against F14 for V1 and I1, no WARNING. **Send `w.vszh5` and the console output.** |
| 4.5 | `python ab_admin_cli.py wave-axis w.vszh5 utc`, then `... capture` | The pages are re-drawn; open in Veusz after each |
| 4.6 | `python ab_admin_cli.py --ip 10.16.130.51 --tier 1 log minmax --first-param 80 --count 10` | "record count reduced to 5"; 5 records, no rejection |
| 4.7 | `python ab_admin_cli.py --ip 10.16.130.54 --tier 1 harmonics V1` | F23-F28 with non-zero values and Channel Number "L1 Voltage" |

## 5. Admin GUI (`python ab_admin_gui.py`)
1. **Help:** hover any control, column header or cell; it should say what it is, what it is for and how to use it. Try **Help > What's This?** (Shift+F1).
2. **Left panel:** Element base "auto". Tick **Different password per meter** once and confirm the GUI asks per meter.
3. **Meters tab:**
   - Read inventory, then hover a `partial` Status cell; it should show the reason.
   - Check clocks.
   - Sync clocks now: .54 should show "excluded".
4. **Waveform tab:**
   - Tick only GBT, untick the rest, and press Capture now. Only .51 should be captured.
   - Change **View > Waveform time axis** to Local, then UTC. The live plot's x axis changes, and the tool offers to re-draw the recording.
5. **Tables tab:**
   - Drag column widths.
   - Use "Select channel + read F23-F28 (T1)".
6. **Logs tab:** Min/Max, first parameter 80, 10 records. Expect 5 records.

**Send back:** screenshots of anything unclear or wrong, especially any tool tip that does not explain its control well.

## 6. Monitor 1.9.1
1. **GUI, shadow mode:** `python ab_power_meter_monitor.py --data-source shadow`, then Poll Now.
   - Tabs read `10.16.130.51  GBT` and `10.16.130.54  Main Site Feeder`.
   - Hover the controls for help.
2. **Veusz:** after one poll with "Veusz .vszh5" ticked, the log says `N dataset(s) renamed to legend-style names`.
   - Open the file with "Open in Veusz".
   - Dataset names should look like `GBT_L1_Current_A` and `GBT_Voltage_Current_datetime`.
   - Pages should look like `GBT_Voltage_Current_p1`.
3. **Weekend run:** `python ab_power_meter_monitor.py --headless --data-source shadow` for 24-72 h.
   - **Send `logs\shadow_*.csv` and `logs\ab_monitor.log`.**
   - Expected verdicts: `same`, `live` (real-time pages), `truncated` (energy) and `known` (Fiber Loop Back).
   - Any `DIFFERENT` row is a map error to fix before switching to `csp`.
4. **After the shadow review:** switch the production host with `AB_DATA_SOURCE=csp`. That is about 3x faster, with the web pages as fallback.

## 7. Data to send back

| From | Files / output | Used for |
|---|---|---|
| 2 | Test console outputs or the results zip | Confirms the environment on bracca |
| 3.1-3.4 | Console outputs | Element base, MAC, clocks |
| 4.2-4.3 | Console output, `%USERPROFILE%\.ab_admin\clocksync.jsonl` | Clock trim calibration |
| 4.4 | `w.vszh5` and console | Sample rate, scaling (RMS ratio), time axes |
| 4.6-4.7 | Console | Min/Max clamp, harmonics |
| 5 | Screenshots / notes | GUI and help texts |
| 6.3 | `logs\shadow_*.csv`, `logs\ab_monitor.log` | Decision to switch the monitor to CSP |
| Site | Electrician's .51 L3 CT finding; .51 battery check | Wiring diagnosis; invalid N29 stamp on .51 |
| 1.0 | Highest vszh5_writer version in the RF registry / on wallerlapacer | Confirms 0.0.33 is free |

## 8. Open items and decisions
- **Waveform voltage scale.** It read about 2 % low against F14 in the first captures. Decide after the RMS ratios from 4.4.
- **.54 clock.** Excluded until you decide otherwise: `meter-settings --ips 10.16.130.54 --clock-sync on`.
- **Firmware.** No field or network update path is documented for the 1403-MM or the 1403-NENET. The meters already run V3.04 and V3.06. Ask Rockwell (PCDC / TechConnect) about newer firmware.
- **Production monitor host.** It still runs web mode until the shadow review (6.3).
