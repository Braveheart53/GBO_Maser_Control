---
doc_title: AB Power Meter Admin - direct data-table access to the Powermonitor II meters
version: 0.7.0
date: 2026-12-07
author: William W. Wallace, NRAO/GBO
---

# AB Power Meter Admin 0.7.0

**What it is.** The **separate, higher-access companion** of the AB Power Meter Monitor.

- The monitor only *reads* the meters: read-only CSP data tables, or the web pages.
- This tool talks to the same **data tables** as RSLinx, RSPower and PLC messages [1]. It can:
  - read everything the card exposes: harmonics, logs, diagnostics, configuration, waveforms;
  - with explicit permission, **set the clock, run commands and change settings**.
- Every write is tiered, confirmed, backed up and audited.

> **Status (2026-12-07): in use on the real meters**, .51 GBT and .54 Main Site Feeder (FRN 304 / 306, card FRN 202).
>
> - Tested against the bundled CSP emulator on Python 3.7 and 3.13 (59 tests).
> - The site cards number elements from 1 (element base 0). The tool measures this and checks it before every write.

## Quick start (5 minutes, read only)
```
mamba env create -f environment-admin.yml && mamba activate ab_admin     # 3.7 host: environment-admin-py37.yml
python ab_admin_cli.py probe --ip 10.16.130.51        # ports, session, element base (saved), identity
python ab_admin_cli.py inventory --ips 10.16.130.51,10.16.130.54
python ab_admin_cli.py clocksync --ips 10.16.130.51,10.16.130.54     # dry run
python ab_admin_gui.py                                 # GUI; hover anything for help (Shift+F1: What's This)
python tests/run_admin_tests.py                        # offline self-test
```

- Nothing is written unless you pass `--tier N --execute` (CLI) or raise the access level (GUI), **and** confirm.
- Site procedures: [`../docs/AB_Operator_Runbook.md`](../docs/AB_Operator_Runbook.md).

## Documentation map
| Document | For |
|---|---|
| [`../docs/AB_Operator_Runbook.md`](../docs/AB_Operator_Runbook.md) | Step-by-step site procedures, rollback, escalation |
| [`../docs/AB_Architecture.md`](../docs/AB_Architecture.md) | Protocol facts, write path, safety tiers, clock sync and waveform maths, decisions |
| [`../docs/AB_Onboarding_Software_Team.md`](../docs/AB_Onboarding_Software_Team.md) | Environments, tests, house rules, development tasks |
| [`CHANGELOG_admin.md`](CHANGELOG_admin.md) | Every "What changed" section and the version table |
| `docs/plans/` | Plans, handoffs, next steps, wiring guide, writer version check |

![Tables tab, light theme (emulated meter)](docs/gui_light_tables.png)

## 1. What is in the folder

| File | Purpose |
|---|---|
| `ab_admin/pccc.py` | PCCC commands: SLC typed read/write (FNC A2/AA), echo, status codes [2][3] |
| `ab_admin/transport_csp.py` | CSPv4 "AB Ethernet" session on TCP 2222 [4][5][6] |
| `ab_admin/codec.py` | value encodings: mantissa/exponent, energy counters, time stamps, bit fields |
| `ab_admin/schema_pm2.py` | all 23 data files of Pub. 1403-IN005A App. B (693 fields) with safety tiers |
| `ab_admin/client.py` | `MeterAdminClient`: read, decode, plan, execute, verify, restore; element-base check |
| `ab_admin/safety.py` | tiers, passwords (one or per meter), backups, audit log, writer lock |
| `ab_admin/registry.py` | per-meter settings in `meters.json`: element base, clock sync on/off, clock trim, name |
| `ab_admin/commands.py` | named N13 commands, N22 log selection, log reading, harmonics |
| `ab_admin/batch.py` | multi-meter write sessions: snapshot, web compare, one confirmation, restore / undo |
| `ab_admin/diag.py` | read-only inventory, offsets, websnap, bench, wiring check |
| `ab_admin/clocksync.py` | clock setting from an NTP-synchronised PC |
| `ab_admin/waveform.py` | oscillograph capture, live plot data, `.vszh5` recording with three time axes |
| `ab_admin/iso_axis.py` | whole ISO-8601 instant on every major tick of the local / UTC time axes (GUI and Veusz) |
| `ab_admin/compare.py` | cross-check against the monitor's web parser |
| `ab_admin/gui_help.py` | pop-up help texts of the GUI |
| `ab_admin_cli.py` / `ab_admin_gui.py` | command line / Qt GUI (Qt.py -> PySide6), light/dark theme |
| `vszh5_writer.py` | master Veusz writer 0.0.33 (same file as the monitor's) |
| `scheduling/` | Task Scheduler and systemd templates for the daily clock sync (0.6.1: .51 only, shared state folder) |
| `tests/ab_csp_emulator.py` | offline Powermonitor II emulator (CSP + web pages, real-card element numbering) |
| `tests/run_admin_tests.py` | 59 offline tests (CSP emulator + offscreen GUI) |
| `environment-admin*.yml`, `requirements-admin.txt` | environments (3.12, 3.8, 3.7) |

Keep the folder next to the monitor, as in the bundle. `compare` then finds the monitor by itself.

## 2. Install (mamba)

```
mamba env create -f environment-admin.yml        # Python 3.12
mamba env create -f environment-admin-py38.yml   # Python 3.8 (PySide6 6.6.x)
mamba env create -f environment-admin-py37.yml   # Python 3.7 (RHEL host; PySide6 6.4.0)
mamba activate ab_admin
```

The package and the CLI need **only the Python standard library**; PySide6 +
Qt.py are for the GUI, requests/beautifulsoup4/lxml for `compare`.  In Spyder,
every file is split into `# %%` cells; each module's last cell is a self test.

## 3. First use - the probe (read only)

```
python ab_admin_cli.py --ip 10.16.130.50 probe
```

It checks, **without writing anything**:

1. TCP ports 2222 (CSP), 44818 (EtherNet/IP), 80 (web);
2. the CSP session (register) and a PCCC echo; LSAP control byte 0x05, then 0x00;
3. the **element numbering** (Section 6). Since 0.4.0 it is *measured*: N30 is read whole, then 2 elements at offset 5. The result is saved per meter;
4. the identity from N30: bulletin 1403, master-module and card firmware (FRN),
   options (high/low voltage, 1 A / 5 A), device id, last block-write status.

Compare the printed sample (L1-N voltage, L1 current, frequency) with the web
page or the Display Module.  If the probe says *ELEMENT NUMBERING UNCLEAR* or
the CSP session fails, **stop and send the output** - do not write.

## 3A. Phase 0 read-only diagnostics (0.0.2)

None of these commands writes to a meter. They send only PCCC reads, echo and diagnostic status, plus HTTP GETs, and the emulator test checks that no write was sent.

```
python ab_admin_cli.py inventory                       # all five site meters
python ab_admin_cli.py inventory --ips 10.16.130.51,10.16.130.54
python ab_admin_cli.py --ip 10.16.130.51 offsets       # is the element offset honoured?
python ab_admin_cli.py websnap --out websnap           # pages 0-10, HTML + parsed JSON
python ab_admin_cli.py bench --cycles 10 --out bench   # web pages vs. CSP tables
```

**`inventory`** reads everything later scripts need, for every meter, automatically. Since 0.0.3 the MAC comes from the web *index* page `/` (following frames if any); the table pages carry no header. The PT and CT ratios use the page-0 floats (for example 2399.999756 / 120), because the N11 integer table truncates them (2399). Clock skew is shown in days, hours and minutes.

* **MAC address.** It comes from the header that every 1403-NENET web page carries ("Ethernet Address"). If the page cannot be read, the diagnostic reply is searched for Rockwell's OUI `00:00:BC`.
* **N11 settings:** PT and CT primary/secondary with the resulting ratios, the oscillograph type, the 12-cycle channels A and B, the buffer type, and the pretrigger cycles.
* **N30 identity:** master and card firmware (FRN), device ID and options.
* **Meter clock** and its skew from this PC, in local time.

The results are merged into `<state dir>/meters.json`. Meters that are not connected yet are listed as "not connected" and picked up on a later run. A MAC that changes for an IP is flagged.

**`offsets`** (0.0.3: prints an element map — for every single-element read, which whole-table element holds the same value — and a vote: honoured / ignored / base −1 / base +1) works out whether the card honours the PCCC element offset. On 10.16.130.51, `probe` scored both element bases equally, which suggests the offset is ignored. If it is, only whole-table reads are correct. Since 0.0.2 the default `--max-bytes` is 236, so every table except F40 (376 B) is read in one reply.

**`bench`** times two ways of reading each meter:

* the monitor's way: 11 web pages, read one after another on one keep-alive session;
* the CSP way: the 10 matching tables, each as one whole read on an open session.

It writes CSV and JSON (full values, never rounded), plus a `.vszh5` when `vszh5_writer.py` (master 0.0.33, in this folder) and numpy/h5py are installed. For comparison, the exporter's web poll time reported on 2026-12-03 was 1.578 s for a cycle covering both meters in parallel.

## 3B. Multi-meter write sessions, snapshot and restore (0.1.0)

`set` and `cmd` take `--ips A,B,...`, or `--ips site` for all five meters. A single `--ip` works the same way. Every write session runs these steps:

1. **Read only, all meters in parallel:**
   * a **snapshot** of N11, N12, N16, N30 and F14 (which holds the meter clock), saved to `<state dir>/sessions/<id>/<ip>.json`;
   * the **web comparison** (pages 2 and 3 against F14 and F15). A meter that disagrees is *blocked*. `--skip-web-compare` needs a `--reason`, which goes to the audit log;
   * the plan.
2. **One confirmation:** type `WRITE n METERS`, or pass `--confirm "WRITE n METERS"`. The password is asked **once**, because all site meters share it.
3. **Writes**, each verified by read-back and N30 status:
   * by default one meter after another, stopping at the first failure (`--continue-on-error` keeps going);
   * `set_time` instead runs as a **parallel burst**, and each meter gets its own "now".
4. **Session manifest** and audit entry.

```
python ab_admin_cli.py cmd set_time --ips 10.16.130.51,10.16.130.54                 # dry run
python ab_admin_cli.py --tier 1 cmd set_time --ips 10.16.130.51,10.16.130.54 --execute
python ab_admin_cli.py --tier 1 cmd set_time --ips site --clock utc --execute     # UTC instead of local
python ab_admin_cli.py sessions                                                    # list
python ab_admin_cli.py --tier 2 restore --undo-last --tables N11 --execute         # undo last session
python ab_admin_cli.py --tier 2 restore --session <id> --tables N11 --ips 10.16.130.51 --execute
python ab_admin_cli.py snapshot --ips site                                         # snapshot only
```

**Restore tiers:**

* **N11** (configuration) is T2.
* **N12** (IP settings) is T3 only, because a wrong value can drop the network link.
* **N31** setpoints need a select write for each setpoint, so they are not part of the automatic snapshot.
* **The clock is never "restored"** to an old time: run `set_time` again instead.

**`wiring`** is read only and is also part of `inventory` and the GUI Meters tab. For each phase it shows P, Q, φ, the quadrant and lead/lag, using the sign conventions of 1403-IN001A Fig. 4.3 and Table 4.5. It rebuilds I+ and I− and tests "one CT reversed".

On 2026-12-03 it flagged **.51: L3 CT reversed** (inverting L3 cuts the I−/I+ ratio from 137 % to 1 %) and found .54 ok. The procedure for the electrician is in `docs/plans/AB_GBT_051_CT_Wiring_Install_Troubleshoot_v0.0.1.pdf`.

## 3C. Waveforms (0.2.0)

The Powermonitor II records **triggered snapshots**, not continuous waveforms. Each capture sends tier-1 N13 commands:

1. trigger;
2. wait for the ready bit (N30 element 35);
3. select a channel, then read N29 block by block (48 points per read), for each channel;
4. **release**. The release always runs, also after an error or Abort.

```
python ab_admin_cli.py wave --ips 10.16.130.51,10.16.130.54 --channels V1,I1          # dry run: settings
python ab_admin_cli.py --tier 1 wave --ips 10.16.130.51,10.16.130.54 --channels all --out w.vszh5 --execute
python ab_admin_cli.py --tier 1 wave --ips site --every 15m --count 8 --start 02:00 --execute
```

* **Oscillograph type 0**, which both meters used on 2026-12-03:
  * gives two 12-cycle oscillograms, Ch-A (= V1) and Ch-B (= I1), with 432 points each, so fs = 36 × f_line (about 2.16 kHz);
  * 7 channels at up to 10.8 kHz need `set N11 oscillograph_type=1` (tier 2, snapshot and undo as above).
* **Scaling** follows Table B.29: $x = c\,\sqrt{2}\,X_{\max}/4095 \cdot N_{pri}/N_{sec}$.
* **Output:** each capture is appended to the `.vszh5` session file with:
  * raw counts and primary V and A;
  * one page per capture, with a voltage panel and a current panel;
  * notes holding the meter time, fs and ratios.
  
  The file was rendered in real Veusz 4.2.1 (conda-forge) during the tests.
* **GUI Waveform tab:**
  * tick boxes for the meters and channels;
  * *Capture now* or a schedule (every N minutes, count);
  * **live pyqtgraph build-up** for each 48-point block;
  * *Stop / Abort*.
  
  ![Waveform tab (emulator, type 1, 6 channels)](docs/gui_dark_waveform_tab.png)
* **Timing:** reads are paced 0.1 s apart. A full type-1 capture of 6 channels takes about 40 s (6 × 64 reads); a type-0 capture of Ch-A and Ch-B takes about 4 s.

**GUI Meters tab** (0.1.0): a read-only inventory of all site meters showing MAC, ratios, oscillograph type, FRN, device ID, clock skew and wiring.

![Meters tab](docs/gui_dark_meters_tab.png)

## 3D. Clock sync from an NTP-synchronised PC (0.3.0)

The Powermonitor II has **no NTP or SNTP client**. The 1403-NENET's only network settings are IP, mask, gateway, port, Keep Alive and Inactivity Timeout, and the clock can be set only from the Display Module or with the N13 *Set Time (DV6)* command (1403-IN005A Table B.7). `clocksync` turns that command into a time service run from a PC that follows NTP: Windows Time (`w32tm /query /status`) or chrony (`chronyc tracking`). For each meter, in parallel:

1. **Measure** (read only). F14 is read in one reply, and the PC reference is the midpoint of the round trip:
   $\text{skew} = t_{\text{meter}} - \tfrac12\,(t_{\text{send}}+t_{\text{reply}})$.
2. **Decide.** If $|\text{skew}| \le$ the threshold (default 2 s), **nothing is written**, so there is no event-log entry. A meter that does not answer is reported and skipped.
3. **Set.** The time written is $T$ = now + 0.3 s, on the meter's 1/100 s grid. The write is sent at $T - \text{RTT}/2$ (tier 1, password, lock, N30 status, audit).
4. **Verify.** The tool measures again and reports the skew before and after. Every run appends one line per meter to `<state dir>/clocksync.jsonl`.

```
python ab_admin_cli.py clocksync --ips site                                   # check only
python ab_admin_cli.py --tier 1 clocksync --ips site --execute                # type SYNC CLOCKS
python ab_admin_cli.py --tier 1 clocksync --ips site --execute --unattended   # scheduler
```

* **Scheduled runs** use the templates in `scheduling/`:
  * `clocksync_task.bat` with the `schtasks` command in its header, for Windows Task Scheduler;
  * `ab-clocksync.service` and `ab-clocksync.timer` (daily 03:17, `Persistent=true`, password from a mode-0640 `EnvironmentFile`), for RHEL/systemd.
* **Unattended runs** need `--execute --tier 1 --unattended`, and the password only from `AB_ADMIN_PASSWORD` in the scheduled account's environment.
* **GUI:** the Meters tab has *Check clocks (read only)* and *Sync clocks now (T1)*, with the threshold and local/UTC.
* **Expected accuracy:** tens of milliseconds on the site LAN. The CSP round trip measured 0.06–0.14 s. The F14 time stamp belongs to the latest 28–90 ms metering update, which is why the 2 s default threshold avoids needless writes.
* **Before relying on the clock**, check the battery of .51: its clock read 2022 (1403-IN001A p. 3-2).

## 4. Command line

| Command | Effect |
|---|---|
| `tables`, `schema N11` | list tables / fields with tiers and notes (offline) |
| `read F14 F15 N16` | read and decode (`--json`, `--raw`, `--reserved`) |
| `dump --out meter50.json` | every readable table to JSON |
| `watch F15 --every 5` | repeated reads, one line each (no history kept in RAM) |
| `meters` | F14 + N30 of all five site meters **in parallel** (one thread per meter) |
| `compare` | direct reads vs. the monitor's web pages (the monitor's own parser) |
| `inventory`, `wiring`, `offsets`, `websnap`, `bench` | read-only diagnostics (section 3A) |
| `clocksync`, `meter-settings` | clock check / sync and per-meter settings (section 3D) |
| `wave`, `wave-axis` | oscillograph capture and time-axis re-draw (section 3C) |
| `harmonics V1` | select the harmonic channel (tier 1) and read F23-F28 |
| `snapshot`, `sessions`, `restore --session / --undo-last` | multi-meter sessions (section 3B) |
| `backup N11 N12 N31` | save tables to JSON (no write) |
| `set N11 demand_period_length=15` | plan a configuration change - **dry run** |
| `cmd set_time` / `cmd harmonic_channel "L2 Voltage"` | plan a command - **dry run** |
| `log event --count 20` | select (N22, tier 1) and read a log |
| `restore <backup.json>` | plan putting a backup back (only differing fields) |
| `audit` | show the audit log |

Writes need `--execute`, a high enough `--tier`, the typed IP (or
`--confirm <ip>` in scripts) and the unit password (from `AB_ADMIN_PASSWORD`
or a hidden prompt - there is no password option on the command line):

```
python ab_admin_cli.py --ip 10.16.130.50 set N11 demand_period_length=15 --tier 2 --execute
python ab_admin_cli.py --ip 10.16.130.50 cmd set_time --tier 1 --execute
```

## 5. GUI

```
python ab_admin_gui.py --ip 10.16.130.50
```

Same layout ideas and dark palette as the monitor (*View -> Switch to Dark
Theme*).  Left: meter (the five site meters are in the list), connection
options, **access tier** (opens read only; *T3* is greyed out unless
`AB_ADMIN_ALLOW_CRITICAL=1` was set before starting).  Tabs: Tables (read,
auto-refresh, edit *New value*, *Plan changes*), Commands, Logs, Diagnostics
(probe), Audit, plus Meters (inventory, clock check / sync) and Waveform (tick boxes, live plot, schedule; View > Waveform time axis).  All meter traffic runs in a background thread; only one operation runs at a time.

**Pop-up help (0.6.0).** Every control, column header and cell explains itself on hover. Help > What's This? (Shift+F1) then a click shows the same text. Column widths can be dragged.  **Different password per meter** (tick box in Access) asks one password per meter.

![Admin mode T2: only T2 fields are editable](docs/gui_dark_admin_edit.png)

Every write opens a confirmation dialog with the full plan; *Execute* stays
disabled until the meter IP is typed and the password entered (masked,
cleared after use, never logged):

![Confirmation dialog](docs/gui_confirm_dialog.png)

## 6. How the module talks to the meter

**Transport.** The 1403-NENET "emulates an SLC 500" and works with PLC-5/SLC
typed read/write messages and RSLinx [1].  Legacy Allen-Bradley Ethernet
devices use CSPv4 ("AB Ethernet") on TCP port 2222 [4][5]; Rockwell's later
Powermonitor 3000 lists CSP on 2222, CIP on 44818 and HTTP on 80 [6].  Frame:
28-byte big-endian header, 4-byte LSAP, then the PCCC frame [7].  Timeouts
follow the card manual (connect 15 s, reply 10 s) [1]; requests are spaced
by 0.1 s [6].

**Commands.** SLC protected typed logical read / write with three address
fields (CMD 0x0F, FNC 0xA2 / 0xAA) [2][3]; N files are 16-bit integers, F files
IEEE-754 singles, both little endian.

**Element numbering.** The manual numbers elements from 1.

- On the site cards, PCCC offset $p$ returns manual element $p$, and offset 0 is clamped to element 1. The **element base is therefore 0** (measured 2026-12-04).
- With base 1, partial reads are one element early. This caused the false "wrong password" reports of 0.3.x: the N30 status read returned the General Purpose Status bits.
- The probe measures the base and saves it in `meters.json`.
- Every write re-checks it (`ensure_element_base`), and an undecidable result refuses the write.
- `--element-base` overrides the setting, but the write check still applies.

**Encodings** (Tables B.2, B.10, B.14, B.29):

* mantissa/exponent pairs: $V = m \cdot 10^{e}$, $|m| \le 9999$; the encoder
  picks the smallest $e$ in the allowed range for which
  $m = V \cdot 10^{-e} \in \mathbb{Z}$, e.g. $13\,800 = 1380 \cdot 10^{1}$,
  and refuses values it cannot store exactly (e.g. 480.5 V);
* energy counters (5 words): $E = \sum_{i=0}^{4} w_i \cdot 1000^{i}$;
* packed words: $\text{high} = \lfloor w/256 \rfloor$, $\text{low} = w \bmod 256$
  (Month,Day / Hour,Minute / Seconds,Hundredths);
* waveform points (N29, Table B.29):
  $x = c \cdot \dfrac{\sqrt{2}\,X_\text{max}}{4095} \cdot \dfrac{\text{primary}}{\text{secondary}}$
  with $X_\text{max} = 138$ V or 399 V (PT secondary < / $\ge$ 138 V) and
  1.42 A or 7.10 A (1 A / 5 A module).

**Power-factor sign.** True and displacement PF are signed lead (+) / lag (-)
[8]: $\text{sgn}(\text{PF}) = -\,\text{sgn}(P \cdot Q)$, so a normal inductive
load reads negative.

## 7. Safety

| Tier | Covers | Needs |
|---|---|---|
| T0 read only | every read | default |
| T1 operational | set clock, clear min/max / snapshot log, sync demand, select harmonic / oscillograph channel, select setpoint, log selection (N22) | `--tier 1` |
| T2 configuration | demand period / count, snapshot and oscillograph set-up, IEEE-519 limits, Vaux mode, filter mode, setpoints without relay / energy actions, self test, status counters, battery timer | `--tier 2` |
| T3 CRITICAL | voltage mode, PT/CT ratios, password, IP / subnet / port / keep-alive / inactivity, KYZ pulse relay, relay force, set kWh / kVARh, factory defaults, setpoints with actions 1, 2, 19, 20 | `--tier 3` **and** `AB_ADMIN_ALLOW_CRITICAL=1` |

Every write: **plan** (dry run) -> **policy** -> **typed IP** -> **password** ->
**writer lock** -> **fresh read + stale-plan check** -> **backup** -> **one
block write, never retried** -> **N30 block-write status** (elements 36/37,
0 = OK) -> **read-back** -> **audit**.  Writes always send the whole table, as
the card and Rockwell's sample ladder do [1]; for N11 the *New Password*
element is forced to -1 ("keep") unless a T3 password change is requested.

State folder `~/.ab_admin` (override with `AB_ADMIN_HOME`): `backups/`,
`audit.jsonl`, `locks/`.  Backups and the audit log never contain the
password (the meter reads it back as -1).

## 8. Tests

```
python tests/run_admin_tests.py          # 59 tests, ~45 s, no meter needed
python tests/ab_csp_emulator.py --port 22222 --http-port 28080   # manual play
python ab_admin_cli.py --ip 127.0.0.1 --port 22222 probe
```

Verified 2026-12-07: Python 3.7.12 (PySide6 6.4.0, Qt.py 2.0.3) and 3.13: 59/59 pass on both, including the offscreen GUI test (with a check that every control has pop-up help). Earlier: 3.12 and 3.8.20.

## 9. Known limits (0.7.0)

* Waveform voltage RMS was about 2 % below F14 in the first captures; the
  RMS check printed by every new capture will tell whether the Table B.29
  scaling needs a correction.
* F19 is decoded in its default 46-parameter layout; the 16/8/4/3+7/1
  parameter record layouts (Tables B.14-B.18) are read raw.
* Event type / code values of N18 are shown as numbers (their texts are in
  the master-module manual, not in the card manual).

## References

| # | Reference (IEEE) |
|---|---|
| [1] | Rockwell Automation, *Bulletin 1403 Ethernet Communications Card Installation Instructions*, Pub. 1403-IN005A-EN-P, ch. 1, App. B, App. C. Local: `PowerMeter_Manuals/abb_1403-in005_-en-p.pdf` |
| [2] | Rockwell Automation, *DF1 Protocol and Command Set Reference Manual*, Pub. 1770-6.5.16, Oct. 1996. [Online]. Available: https://literature.rockwellautomation.com/idc/groups/literature/documents/rm/1770-rm516_-en-p.pdf |
| [3] | Rockwell Automation, *Logix 5000 Controllers Data Access*, Pub. 1756-PM020, "SLC Communication Commands." [Online]. Available: https://literature.rockwellautomation.com/idc/groups/literature/documents/pm/1756-pm020_-en-p.pdf |
| [4] | L. A. Linse, "Cellular to Allen-Bradley SLC5/05 on TCP 2222," *Industrial Protocols over IP*, Apr. 2007. [Online]. Available: http://iatip.blogspot.com/2007/04/cellular-to-allen-bradley-slc505-on-tcp.html |
| [5] | Industrial Control Communications, Inc., *EtherNet/IP Client Driver Manual*, Oct. 2014, sec. 1.1. [Online]. Available: https://www.iccdesigns.com/products/millennium/documents/EtherNet%20IP%20Client.pdf |
| [6] | Rockwell Automation, *Bulletin 1404 Powermonitor 3000 User Manual*, Pub. 1404-UM001F-EN-P, Nov. 2009. [Online]. Available: https://literature.rockwellautomation.com/idc/groups/literature/documents/um/1404-um001_-en-p.pdf |
| [7] | K. Kumajaya, *PCCCComm - PCCC Communication Library for .NET* (CSPTransport.cs), GPL-3.0, 2026. [Online]. Available: https://github.com/kumajaya/PCCCComm |
| [8] | Rockwell Automation, *Bulletin 1403 Powermonitor II Instruction Sheet*, Pub. 1403-IN001A-US-P, Table 4.5, Fig. 4.3. Local: `PowerMeter_Manuals/abb_1403-in001_-en-p.pdf` |
| [9] | *IEEE Standard Definitions for the Measurement of Electric Power Quantities Under Sinusoidal, Nonsinusoidal, Balanced, or Unbalanced Conditions*, IEEE Std 1459-2010, doi: 10.1109/IEEESTD.2010.5439063. |

Full change history: [`CHANGELOG_admin.md`](CHANGELOG_admin.md).
