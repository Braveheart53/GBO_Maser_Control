---
title: AB Power Meter Admin - direct data-table access to the Powermonitor II meters
version: 0.0.2
date: 2026-12-03
author: William W. Wallace, NRAO/GBO
---

# AB Power Meter Admin 0.0.2

A **separate, higher-access companion** of the AB Power Meter Monitor.  The
monitor keeps reading the meters' web pages and is **not changed**; this tool
talks to the meters' **data tables** directly - the same tables RSLinx, RSPower
and PLC message instructions use - so it can read everything the card exposes
(harmonics, logs, diagnostics, configuration) and, with explicit permission,
**change settings and run commands** [1].

> **Status: internal draft, verified offline only.**  Every function is tested
> against the bundled CSP emulator on Python 3.7, 3.8 and 3.12, and the web
> cross-check is tested against the monitor's own parser.  On 2026-12-03 the read-only commands `probe` and `read N11 N30` worked
> on the real meters 10.16.130.51 and .54 (FRN 304 / 306, card FRN 202).
> **No write has been tried on a real meter yet**; keep to the read-only
> commands (section 3A) until the Phase 0 results have been reviewed.

![Tables tab, light theme (emulated meter)](docs/gui_light_tables.png)

## 1. What is in the folder

| File | Purpose |
|---|---|
| `ab_admin/pccc.py` | PCCC commands: SLC typed read/write (FNC A2/AA), echo, status codes [2][3] |
| `ab_admin/transport_csp.py` | CSPv4 "AB Ethernet" session on TCP 2222 [4][5][6] |
| `ab_admin/codec.py` | value encodings: mantissa/exponent, energy counters, time stamps, bit fields |
| `ab_admin/schema_pm2.py` | all 23 data files of Pub. 1403-IN005A App. B (693 fields) with safety tiers |
| `ab_admin/client.py` | `MeterAdminClient`: read, decode, plan, execute, verify, restore |
| `ab_admin/safety.py` | tiers, password handling, backups, audit log, writer lock |
| `ab_admin/commands.py` | 22 named N13 commands, N22 log selection, log reading |
| `ab_admin/compare.py` | element-numbering check; cross-check against the monitor's web parser |
| `ab_admin_cli.py` | command line |
| `ab_admin_gui.py` | Qt GUI (Qt.py -> PySide6), light/dark theme |
| `tests/ab_csp_emulator.py` | offline Powermonitor II emulator (CSP + web pages) |
| `tests/run_admin_tests.py` | 31 offline tests |
| `environment-admin.yml`, `environment-admin-py38.yml`, `requirements-admin.txt` | environments |

Keep the folder next to `AB_Power_Meter_Monitor_1.7.0` (as on bracca); `compare`
then finds the monitor by itself.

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
3. the **element numbering** (Section 6) by scoring F14 anchors;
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

**`inventory`** reads everything later scripts need, for every meter, automatically.

* **MAC address.** It comes from the header that every 1403-NENET web page carries ("Ethernet Address"). If the page cannot be read, the diagnostic reply is searched for Rockwell's OUI `00:00:BC`.
* **N11 settings:** PT and CT primary/secondary with the resulting ratios, the oscillograph type, the 12-cycle channels A and B, the buffer type, and the pretrigger cycles.
* **N30 identity:** master and card firmware (FRN), device ID and options.
* **Meter clock** and its skew from this PC, in local time.

The results are merged into `<state dir>/meters.json`. Meters that are not connected yet are listed as "not connected" and picked up on a later run. A MAC that changes for an IP is flagged.

**`offsets`** works out whether the card honours the PCCC element offset. On 10.16.130.51, `probe` scored both element bases equally, which suggests the offset is ignored. If it is, only whole-table reads are correct. Since 0.0.2 the default `--max-bytes` is 236, so every table except F40 (376 B) is read in one reply.

**`bench`** times two ways of reading each meter:

* the monitor's way: 11 web pages, read one after another on one keep-alive session;
* the CSP way: the 10 matching tables, each as one whole read on an open session.

It writes CSV and JSON (full values, never rounded), plus a `.vszh5` when `vszh5_writer.py` (0.0.32, in this folder) and numpy/h5py are installed. For comparison, the exporter's web poll time reported on 2026-12-03 was 1.578 s for a cycle covering both meters in parallel.

## 4. Command line

| Command | Effect |
|---|---|
| `tables`, `schema N11` | list tables / fields with tiers and notes (offline) |
| `read F14 F15 N16` | read and decode (`--json`, `--raw`, `--reserved`) |
| `dump --out meter50.json` | every readable table to JSON |
| `watch F15 --every 5` | repeated reads, one line each (no history kept in RAM) |
| `meters` | F14 + N30 of all five site meters **in parallel** (one thread per meter) |
| `compare` | direct reads vs. the monitor's web pages (unchanged monitor parser) |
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
(probe), Audit.  All meter traffic runs in a background thread; only one
operation runs at a time.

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

**Element numbering.** The manual numbers elements from 1; PCCC from 0.  By
default manual element $n$ is read at PCCC element $n-1$ (`--element-base 1`).
The probe reads F14 elements 1-28 under both hypotheses and scores the
anchors (year in element 1, mains frequency in element 26, phase rotation
0/1/2 in element 27).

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
python tests/run_admin_tests.py          # 31 tests, ~12 s, no meter needed
python tests/ab_csp_emulator.py --port 22222 --http-port 28080   # manual play
python ab_admin_cli.py --ip 127.0.0.1 --port 22222 probe
```

Verified 2026-12-03: Python 3.12 (PySide6 6.12.1) and 3.8.20 (PySide6
6.6.3.1), Qt.py 2.0.7: 31/31 pass on both, including the offscreen GUI test
and the web compare against the unchanged `ab_power_meter_monitor.py` 1.7.0.

## 9. Known limits (0.0.2)

* Not yet run against a real card: CSP details (LSAP control byte, station
  addresses), the element numbering and the largest accepted reply size are
  settled by the probe on site.
* F19 is decoded in its default 46-parameter layout; the 16/8/4/3+7/1
  parameter record layouts (Tables B.14-B.18) are read raw.
* Waveform capture (N29) is read raw; the capture / channel / release
  sequence and Veusz export are planned for a later version.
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

## Revision history

| Version | Date | Change |
|---|---|---|
| 0.0.1 | 2026-12-03 | First internal draft: package, CLI, GUI, emulator, 31 offline tests (Python 3.8 and 3.12). |
| 0.0.2 | 2026-12-03 | Phase 0: read-only `inventory` / `offsets` / `websnap` / `bench`; base-tie flag; monitor path search; default `--max-bytes 236`; `environment-admin-py37.yml`; 37 tests pass on Python 3.7.12 (PySide6 6.4.0) and 3.13; vszh5_writer 0.0.32 included. |
