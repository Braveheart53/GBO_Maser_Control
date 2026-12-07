---
doc_title: AB Power Meter software - operator runbook
version: 0.0.1
date: 2026-12-07
applies_to: monitor 1.9.2, AB Admin 0.7.0, exporter 0.3.0, Grafana builder 0.1.0, vszh5_writer 0.0.33
author: William W. Wallace, NRAO/GBO
---

# AB Power Meter - operator runbook

**When to use this runbook:**

- installing or upgrading the tools;
- checking the meters;
- setting meter clocks;
- recording waveforms;
- reading logs and harmonics;
- changing a meter setting;
- switching the monitor from web pages to the faster CSP data source.

How the pieces work is explained in `AB_Architecture.md`. Setup for developers is in `AB_Onboarding_Software_Team.md`.

> **Golden rules**
>
> 1. Everything is **read only** unless you pass `--tier N --execute` (CLI) or raise the access level (GUI) **and** type the confirmation.
> 2. The unit password is never on the command line. It comes from `AB_ADMIN_PASSWORD` (or `AB_ADMIN_PASSWORD_10_16_130_51` per meter) or a hidden prompt.
> 3. **Do not set the .54 clock** until it is decided. It is excluded with `meter-settings --clock-sync off`.
> 4. Nothing is written to GitHub by these tools. Releases are 7z bundles in `C:\Users\wwallace\Claude\Projects\AB Power Meter Monitor\`.

---

## 0. Prerequisites and access

| Need | Detail |
|---|---|
| Network | The PC must reach 10.16.130.50-.54 on **TCP 2222** (CSP) and **TCP 80** (web). Test with `probe`. |
| Python | A mamba environment, `ab_admin` or the py37 one (see `AB_Onboarding_Software_Team.md`). Admin CLI: standard library only. Admin GUI: PySide6 + Qt.py + pyqtgraph. Monitor: see `requirements-*.txt`. |
| Unit password | The same on all site meters (0-9999). Never stored. |
| PC clock | Must follow NTP for clock sync and waveform time stamps. Windows: `w32tm /query /status`; Linux: `chronyc tracking`. |
| Working folder | CLI commands below run from `AB_Admin_Module\` unless stated. Monitor commands run from the bundle root. |

---

## 1. Install or upgrade a release

1. **Back up first:**
   - the monitor output folder (`ab_meter_output\veusz\` at least);
   - `%USERPROFILE%\.ab_admin\`.
2. **Close** Veusz and any program that has monitor output files open.
3. **Extract** the newest `AB_Power_Meter_Monitor_<ver>_admin_<ver>_<date>.7z` to a **copy** of the repo folder.
   - The archive's top folder is `AB_Power_Meter_Monitor_1.7.0`, the GitHub folder name.
   - Never extract over the production host folder while the service runs.
4. **Verify the archive:** every line of `SHA256SUMS.txt` must match. For example, in PowerShell: `Get-FileHash <file> -Algorithm SHA256`.
5. **Run the offline self-tests:**
   ```
   python AB_Admin_Module\tests\run_admin_tests.py        # expect: OK (59 tests)
   python tests\run_all_tests.py --quick                  # expect: every suite PASS
   ```
6. **Rollback:** go back to the previous bundle copy and its environment. Admin state in `.ab_admin` is compatible both ways.

---

## 2. Read-only health check (any time; nothing is written)

```
python ab_admin_cli.py probe --ip 10.16.130.51            # repeat for every connected meter
python ab_admin_cli.py meter-settings --ips site
python ab_admin_cli.py inventory --ips 10.16.130.51,10.16.130.54
python ab_admin_cli.py wiring --ips 10.16.130.51,10.16.130.54
python ab_admin_cli.py clocksync --ips 10.16.130.51,10.16.130.54     # dry run
```

| Check | Good | Act if |
|---|---|---|
| probe | `CSP session OK`, `-> element base 0 measured ... saved` | `UNCLEAR` means writes will be refused; send the output (section 10) |
| inventory Status | `ok`, or `partial` (the web index page was slow; the MAC comes from the registry) | `not connected`: check the network or the meter power |
| wiring | `ok` | `CHECK WIRING` on .51 is the known L3 CT reversal; anything new goes to the electrician |
| clocksync | `ok (within threshold)`; `.54 excluded` | `would set` on .51 means run section 3 |

---

## 3. Set meter clocks (T1)

1. **Exclude meters that must not be set** (once; stored in `meters.json`):
   ```
   python ab_admin_cli.py meter-settings --ips 10.16.130.54 --clock-sync off
   ```
2. **Set .51:**
   ```
   python ab_admin_cli.py --tier 1 clocksync --ips 10.16.130.51 --execute
   ```
   Type `SYNC CLOCKS`, then enter the password.
   - Expect the action `set` and a *Suggested trim s* value.
3. **Store the trim once,** if suggested (about +1.1 to +1.6 s on .51), then run step 2 again with `--threshold 0.5`. The skew should then stay under about 0.3 s.
   ```
   python ab_admin_cli.py meter-settings --ips 10.16.130.51 --clock-trim <suggested>
   ```
4. **Schedule a daily sync** (optional):
   - Windows: `scheduling\clocksync_task.bat`. Edit `PY`, `IPS`, and `AB_ADMIN_HOME` (the shared state folder with the trim).
   - Linux: `scheduling/ab-clocksync.service` + `.timer`.
   - Both templates list **only .51**.
   - The password lives in the task account's environment or `/etc/ab_admin/clocksync.env`.
5. **Rollback:** a wrong time is corrected by running step 2 again. There is no setting to undo.
   - To stop the schedule: `schtasks /Change /TN "AB meter clock sync" /DISABLE`, or `systemctl disable --now ab-clocksync.timer`.

**GUI:** Meters tab, then **Check clocks** and **Sync clocks now (T1)**. The access level must be T1.

---

## 4. Record waveforms (T1)

**CLI, one capture of both meters:**
```
python ab_admin_cli.py --tier 1 wave --ips 10.16.130.51,10.16.130.54 --channels all --out w.vszh5 --time-axis local --execute
```
Type `CAPTURE 2 METERS`, then enter the password.

Expect, per meter:

- `fs about 11090 Hz (184.9 points/cycle)`;
- the first-sample time, local and UTC;
- `V1 rms ... vs F14 ... ratio ~1.0` and the same for I1;
- no WARNING.

**Scheduled captures:** `--every 15m --count 8 --start 02:00`. Ctrl+C stops the schedule and releases the hold.

**Change the x axis of an existing file:**
```
python ab_admin_cli.py wave-axis w.vszh5 utc       # or capture | local
```

**GUI (Waveform tab):**

1. Tick the meters, then press **Read settings**: the channel ticks are set to what those meters record (N11 1.28 / 1.29). The ticks are remembered.
2. Choose **View > Waveform time axis**.
3. Press **Capture now** or **Start schedule**.

**Rollback / recovery:** if a capture reports `release failed`, the meter keeps the capture held. Release it with:
```
python ab_admin_cli.py --ip 10.16.130.54 --tier 1 cmd clear_osc_hold_1 --execute
```

---

## 5. Logs and harmonics (T1)

```
python ab_admin_cli.py --ip 10.16.130.51 --tier 1 log event --count 20
python ab_admin_cli.py --ip 10.16.130.51 --tier 1 log minmax --first-param 80 --count 10
python ab_admin_cli.py --ip 10.16.130.54 --tier 1 harmonics V1
```

- Min/Max has 84 parameters, so a range past 84 is cut, e.g. 80 + 10 becomes 5 records.
- Harmonics: the command selects the channel and then reads F23-F28.
- **GUI:**
  - Logs tab.
  - Tables tab: **Select channel + read F23-F28 (T1)**.

---

## 6. Change a meter setting (T2 / T3) with snapshot and undo

1. **Plan (dry run, nothing sent):**
   ```
   python ab_admin_cli.py set N11 demand_period_length=15 --ips 10.16.130.51
   ```
2. **Execute:** run the same command with `--tier 2 --execute` added. Type the shown phrase (`WRITE 1 METER`) and enter the password.
   - Every meter is snapshotted and compared with its web page first.
   - Each meter gets its own backup.
   - A session manifest is saved.
3. **T3 (PT/CT, wiring mode, IP, relays):**
   - Also set `AB_ADMIN_ALLOW_CRITICAL=1` for that shell only.
   - **Do not change N12 (IP settings) remotely** unless someone is at the meter.
4. **Rollback:**
   ```
   python ab_admin_cli.py sessions
   python ab_admin_cli.py --tier 2 restore --undo-last --execute       # or: restore --session <ID>
   ```

---

## 7. Monitor: shadow run, then switch to CSP

The monitor defaults to the CSP source when `ab_meter_reader/` is present.

1. **Shadow run** (24-72 h; reads both and logs every row comparison):
   ```
   python ab_power_meter_monitor.py --headless --count 0 --data-source shadow
   ```
   Under systemd, add `Environment=AB_DATA_SOURCE=shadow` to `abmeter.service` (and to `ab-exporter.service`).
2. **Review** `logs\shadow_<date>.csv`:
   - Allowed verdicts: `same`, `live`, `truncated`, `known`.
   - Any `DIFFERENT` row: stop and send the file (section 10).
3. **Switch:** set `AB_DATA_SOURCE=csp` (or remove the variable), then restart the service.
   - Expect about 0.5 s per meter per poll instead of about 1.5 s.
4. **Rollback:** `AB_DATA_SOURCE=web` restores exactly the 1.7 behaviour.

**First start of 1.9.x on existing `.vszh5` files:**

- The log says `N dataset(s) renamed to legend-style names`. Names become e.g. `GBT_L1_Current_A`.
- Rollback: restore the backup copy of `veusz\`, and set `VSZH5_LEGACY_NAMES = 1` in the script.

---

## 8. Prometheus and Grafana

The Prometheus and Grafana servers are run by the monitoring host administrators.
Give them the bundle and `monitoring/README_monitoring.md`. Its **section 0** is the
hand-off checklist: exporter host, network (TCP 80, and 2222 for CSP, to the meters;
TCP 9184 from Prometheus), `AB_DATA_SOURCE`, the Prometheus job, the Grafana data
source and the dashboard build.

**Upgrade to exporter 0.3.0 (administrator):**
1. Install the bundle on the exporter host and restart `ab-exporter` (Windows: `ab_exporter_continuous.bat`). The templates keep `AB_DATA_SOURCE=web`.
2. Rebuild the dashboard with named rows and import it:
   ```
   python ab_grafana_dashboard.py --ips 10.16.130.50,10.16.130.51,10.16.130.52,10.16.130.53,10.16.130.54 --out ab_power_meters.json
   ```
3. Rollback: the previous exporter and dashboard JSON. Metric names and labels did not change.

**Check (anyone who can reach the exporter host):**
```
curl -s http://<exporter-host>:9184/metrics | grep -E "ab_meter_up|ab_meter_info|ab_meter_build_info"
```

- `ab_meter_up{ip=...} 1` for every connected meter (.51, .54); 0 for the others.
- `ab_meter_info{ip="10.16.130.51",name="GBT"} 1`: the same names as the admin tool.
- `ab_meter_build_info{version="0.3.0",...}`.
- The Grafana rows read `Meter 10.16.130.51  GBT`. Rebuild the dashboard when a new meter is connected.

**After the shadow review (section 7):** the administrator sets `AB_DATA_SOURCE=csp` for the exporter as well (`systemctl edit ab-exporter`), opens TCP 2222 from the exporter host to the meters, and restarts it.

---

## 9. Troubleshooting

| Symptom | Likely cause | Action |
|---|---|---|
| "meter rejected the write ... wrong password" | Really the wrong password, or a value out of range; the block id names the table (22 = N13, 9 = N22) | Check the password; read the parameter number; run `probe` (element base) |
| `element base could not be verified - write refused` | Unusual card response | Run `probe` and `offsets`; send the output |
| `cannot connect to ...:2222 - timed out` | Meter not connected or network | `probe` shows the open ports; meters .50/.52/.53 are not connected yet |
| Inventory `partial` | Web index page slow | Harmless; the MAC comes from the registry |
| Waveform `capture #1 not ready within 5 s` | Trigger not accepted, or the meter busy | Release with `cmd clear_osc_hold_1` (section 4) and retry |
| Waveform RMS ratio far from 1 | Load changed, or scaling | Send the file and the console (open item: voltage about 2 % low) |
| Clock still off after sync | Meter applies the time late | Store the suggested trim (section 3) |
| Min/Max rows show `invalid (2000-00-00 ...)` and 0 | Parameters 80-84 are L4 (neutral) current quantities; a meter without a neutral CT never records them | Read from parameter 1 (L1 current). Valid stamps there mean the log and clock are fine; invalid stamps everywhere after a power cut point to the RTC battery |
| Monitor shadow `DIFFERENT` | Map error | Keep `web` or `shadow`; send `shadow_*.csv` |
| `.vszh5` "open in another program" | Veusz has the file | Close Veusz; rows are written on the next poll |
| GUI shows only pictures | pyqtgraph / Qt missing | See README Troubleshooting |

---

## 10. Escalation

| Issue | Who |
|---|---|
| Software (these tools), test failures, map differences | W. W. Wallace (author), NRAO/GBO. Send the console output, `audit.jsonl`, `clocksync.jsonl`, `shadow_*.csv`, `.vszh5` files |
| CT / PT wiring (.51 L3), meter hardware, RTC battery | Site electrician; see `AB_GBT_051_CT_Wiring_Install_Troubleshoot_v0.0.1.pdf` |
| Meter firmware, replacement modules | Rockwell Automation TechConnect / PCDC |
| Network or firewall (TCP 2222 / 80 / 9184) | NRAO network administrators |
| Prometheus / Grafana servers | Monitoring host administrators (the software team) |
