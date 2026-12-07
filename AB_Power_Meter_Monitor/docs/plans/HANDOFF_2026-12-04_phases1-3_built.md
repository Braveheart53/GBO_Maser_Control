---
title: HANDOFF - Phases 1-3 built + clock sync (reader 0.0.1, monitor 1.8.0, admin 0.3.1)
date: 2026-12-04
plan: docs/plans/AB_Reader_Admin_Waveform_Plan_v0.0.6.md (section 0E first)
supersedes: HANDOFF_2026-12-03b_phase0_built.md
bundle: AB_Power_Meter_Monitor_1.8.0_admin_0.3.1_2026-12-04.7z (extracts over GBO_Maser_Control/AB_Power_Meter_Monitor_1.7.0)
---

# Resume point, 2026-12-04: everything is built; real-meter steps are next

**Built and tested offline** (the emulator and a cloud copy of the tree):

* Python 3.7.12 / PySide6 6.4.0 / pyqtgraph 0.12.4: every test passes;
* Python 3.13: the admin tests pass.

**Nothing has been run on the real meters since 2026-12-03, and nothing has ever been written to a real meter.**

## Where things are

* **Bundle** (standing rule): `C:\Users\wwallace\Claude\Projects\AB Power Meter Monitor\AB_Power_Meter_Monitor_1.8.0_admin_0.3.1_2026-12-04.7z`
* **Monitor 1.8.0 change set**: `...\AB_Power_Meter_Monitor_1.8.0_changes\`. It contains:
  * `ab_power_meter_monitor.py`, `README.md` and `README.pdf`;
  * `ab_meter_reader\`;
  * 2 tests;
  * the 0008 and 0009 diffs.
* **Admin 0.3.0**: `...\AB_Admin_Module\`, which includes the GUI screenshots in `docs\` and the scheduler templates in `scheduling\`.
  * **0.3.0 adds `clocksync`.** The meters have no NTP client, so an NTP-synchronised PC sets only the meters whose clock is off by more than 2 s.
  * It is available on the CLI, in the GUI Meters tab, and as Task Scheduler and systemd templates.
  * There are 50 admin tests.
* **Exact list of monitor-script changes:** `AB_Monitor_changes_1.7.0_to_1.8.0.md`.

## Decisions (user, 2026-12-04)

* **Oscillograph type: keep type 0** (Ch-A = V1, Ch-B = I1, 12 cycles). The first real capture uses `--channels all`, which on type 0 means Ch-A and Ch-B. Whether to change the type is decided after the real data have been seen.
* **Monitor rollout: shadow first, then CSP.** The software team runs `--data-source shadow` (or `AB_DATA_SOURCE=shadow`) for 24-72 h and reviews `logs/shadow_*.csv`, then switches to the `csp` default.
* **First real write: `set_time` on .51 and .54, run by the user** after the read-only checks (step 1) look right. Local time; parallel; snapshot first.

## User steps, in order

**1. Read-only checks**, run from the extracted bundle folder `AB_Power_Meter_Monitor_1.7.0`:

```
python -m ab_meter_reader.tools.verify_map --ips 10.16.130.51,10.16.130.54 --cycles 3 --out verify
cd AB_Admin_Module
python ab_admin_cli.py inventory --ips 10.16.130.51,10.16.130.54
python ab_admin_cli.py --ip 10.16.130.51 offsets
python ab_admin_cli.py --ip 10.16.130.54 offsets
python ab_admin_cli.py --interval 0.02 bench --ips 10.16.130.51,10.16.130.54 --cycles 10 --out bench
python ab_admin_cli.py wave --ips 10.16.130.51,10.16.130.54 --channels all             (dry run only)
```

Send back the console output, `verify\verify_*.json` and `bench\bench_*.json`.

**2. First real write (clock)**, once step 1 looks right. Use `clocksync`, which only writes meters that are off:

```
python ab_admin_cli.py clocksync --ips 10.16.130.51,10.16.130.54                              (check only)
python ab_admin_cli.py --tier 1 clocksync --ips 10.16.130.51,10.16.130.54 --execute           (type SYNC CLOCKS)
```

When that works, schedule it daily with `scheduling\clocksync_task.bat` (Windows) or `ab-clocksync.timer` (RHEL).

**3. First waveform**, after step 2: one meter, type 0, Ch-A and Ch-B, about 4 s:

```
python ab_admin_cli.py --tier 1 wave --ips 10.16.130.54 --channels all --out first.vszh5 --execute
```

**4. Monitor:** run `python ab_power_meter_monitor.py --headless --data-source shadow` for a day, then send `logs\shadow_*.csv`.

## Resume prompt

> Resume the AB Power Meter work from `AB_Admin_Module\docs\plans\HANDOFF_2026-12-04_phases1-3_built.md` and plan v0.0.6. Here are the real-meter outputs: ... Save locally only; never write to GitHub; build the full 7z bundle after each update.
