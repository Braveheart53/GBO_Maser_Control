---
doc_title: AB Power Meter Admin - change history
version: 0.7.0
date: 2026-12-07
---

# AB Power Meter Admin - change history

Newest first. Moved out of `README_admin.md` on 2026-12-07; the text is unchanged.

## Admin 0.7.0 (2026-12-07)

From the real-meter test feedback of 2026-12-07:

* **Waveform time axes (local / UTC).** Every major tick shows the whole ISO-8601 instant, e.g. `2026-12-06T20:04:03.870-05:00`. Before, pyqtgraph shortened the labels to `03.870` on a 0.23 s capture. The new `ab_admin/iso_axis.py` sets the tick step from the label width; minor ticks have no text.
* **Veusz pages** use the same instant as their tick format (`%VDY-%VDm-%VDdT%VDH:%VDM:%VDS.%VDf-05:00`; Veusz has no millisecond code, so the fraction has 6 digits). The writer puts the date and the time on two lines when the labels must be rotated to fit. The page title marks the meter's own stamp as "meter clock".
* **Read settings** (Waveform tab) ticks exactly the channels the ticked meters record (for example Ch-A = V3, Ch-B = I3 ticks V3 and I3) and unticks the rest.
* **Min/Max log** reads only the records the meter was asked for: first parameter 80 + 10 records gave 5 records plus an empty 6th row (`commands` 0.4.1).
* Tests: 59 (new: ISO axis, Min/Max record count, ticks after Read settings, Veusz tick format, and `TestNamesMatchMonitor`: `SITE_METERS` must equal the monitor's `METER_NAMES`, the names the exporter and Grafana use).

## Admin 0.6.1 (2026-12-07)

* `vszh5_writer.py` 0.0.32 is replaced by **master 0.0.33**, which adds
  `VeuszAppender.rename()` and changes nothing else.
* The monitor now ships the same file, so one writer version is used across
  the AB tools.
* Waveform recordings are identical.

## Admin 0.6.0 (2026-12-07)

**Pop-up help everywhere in the GUI.**

* Every control, label, tab, menu entry, combo entry, column header and table
  cell shows a tool tip. The tip says what the item is, what it is for and how
  to use it.
* **Help > What's This?** (Shift+F1), followed by a click on any control, shows
  the same text.
* In the Tables tab, each Value cell gives the decoded value, its encoding and
  the manual note.
* Cells you cannot edit say why (read only, command table, or a higher access
  level needed).
* The texts are kept in `ab_admin/gui_help.py`.

## Admin 0.4.0 and 0.5.0 (2026-12-07)

**Root cause of the "wrong password" rejections.**  The site 1403-NENET cards
count data-table offsets from 1 (offset *p* returns manual element *p*; offset 0
is clamped to element 1).  Whole-table reads therefore worked with either
element base, but the N30 write-status read (elements 36-37) returned elements
35-36 with base 1: the General Purpose Status bits (0x0002 "snapshot buffer
full", 0x0003 when a capture is ready) and the block id.  Every write was then
reported as rejected although most of them had worked.  The password was never
wrong.

| Area | Change |
|---|---|
| Element base | Default = the value **measured** for the meter (registry), else 0. `probe` measures it with a 2-element read at N30 offset 5. **Every write re-checks it** first; a wrong configured base is corrected, an undecidable one refuses the write. |
| Write status | N30 words read before and after the write; the block id is named (size 22 = N13, 9 = N22). |
| Passwords | Option: one password per meter (GUI tick box "Different password per meter", CLI `--per-meter-passwords`, variables `AB_ADMIN_PASSWORD_10_16_130_51`). Default: one password for all. Never stored. |
| Waveform | Sample rate **measured** (type 0 on site: 2592 points, 184.9 points per line cycle, about 11.09 kHz, 14 cycles); RMS of every channel checked against F14 read before and after; meter stamp kept as read, with the F14 clock as fallback (.51's N29 stamp reads invalid); release only after an accepted trigger. Dataset names follow the legend: `c001_GBT_V1_V`, `c001_GBT_I1_A`, `c001_GBT_V1_counts`, `c001_GBT_t_s`. |
| Time axis (0.5.0) | View > Waveform time axis (GUI) or `wave --time-axis {capture, local, utc}`: capture = seconds from the first sample; local = date/time with UTC offset (2026-12-06T20:04:00.123-05:00 in the page label); UTC. All three are stored (`_t_s`, `_t_local`, `_t_utc`); `wave-axis FILE AXIS` re-draws an existing recording. The absolute time is the PC (NTP) time of the trigger write minus the pretrigger cycles. |
| GUI Waveform tab | Uses the tick boxes **at capture time** (0.3.x used the list of the last "Read settings"); ticks remembered; settings re-read per capture; names in labels and legends. |
| Clock sync | `meter-settings --ips 10.16.130.54 --clock-sync off` excludes a meter; per-meter `--clock-trim` (s) added to the written time; each set reports a suggested trim (.51 sat 1.1-1.6 s behind after the first set). |
| Logs / harmonics | Min/Max selection clamped to parameter 84 (80 + 10 records was rejected); `harmonics V1` (CLI) / "Select channel + read F23-F28" (GUI). |
| GUI | Draggable column widths; "partial" explained in a tool tip (a web source failed, usually the slow index page with the MAC; the MAC then comes from the registry); Qt.py multimedia warnings hidden. |
| Inventory | Index page retried with 12 s and 20 s timeouts. |

![Tables tab, light theme (emulated meter)](docs/gui_light_tables.png)

---

## Version table

| Version | Date | Change |
|---|---|---|
| 0.0.1 | 2026-12-03 | First internal draft: package, CLI, GUI, emulator, 31 offline tests (Python 3.8 and 3.12). |
| 0.6.1 | 2026-12-07 | Master `vszh5_writer.py` 0.0.33 (rename added; additions only). |
| 0.6.0 | 2026-12-07 | Pop-up help (tool tips + What's This) on every GUI control, column and cell; `gui_help.py`; coverage test. |
| 0.5.0 | 2026-12-07 | Waveform time axis (capture / local ISO 8601 / UTC) in the GUI View menu and `wave --time-axis`, `wave-axis`; date datasets per capture; 56 tests. |
| 0.4.0 | 2026-12-07 | Real-meter fixes: measured element base checked before every write (false "wrong password" cause), registry, per-meter passwords, waveform fs measured + RMS check + legend names, clock trim / exclusion, Min/Max clamp, harmonics, draggable columns. |
| 0.3.0 | 2026-12-04 | `clocksync` (CLI, GUI Meters tab, `scheduling/` templates for Task Scheduler and systemd): read-only measurement, set only meters beyond the threshold, 1/100 s target instant, verify, `--unattended`; 4 tests (50 total). |
| 0.2.0 | 2026-12-04 | Waveform recorder (`waveform.py`, CLI `wave`, GUI Waveform tab with live pyqtgraph, `.vszh5` sessions); emulator oscillograph model; 46 tests pass on Python 3.7.12 and 3.13. |
| 0.1.0 | 2026-12-04 | Multi-meter write sessions (`batch.py`): snapshot, web compare first, one confirmation, password once, `set_time` burst `--clock local|utc`, `restore --session/--undo-last`, `snapshot`, `sessions`; `wiring` check; GUI Meters tab; default reply size 236 B. |
| 0.0.3 | 2026-12-03 | First real-meter run: MAC from the index page, ratios from web floats, skew in d/h/min, `offsets` element map and votes, reply-size test up to 252 B. |
| 0.0.2 | 2026-12-03 | Phase 0: read-only `inventory` / `offsets` / `websnap` / `bench`; base-tie flag; monitor path search; default `--max-bytes 236`; `environment-admin-py37.yml`; 37 tests pass on Python 3.7.12 (PySide6 6.4.0) and 3.13; vszh5_writer 0.0.33 included. |
