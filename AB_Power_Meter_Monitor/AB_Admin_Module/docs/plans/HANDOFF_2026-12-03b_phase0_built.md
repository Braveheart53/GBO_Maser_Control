---
title: HANDOFF - Phase 0 built (admin 0.0.2, monitor 1.7.1 change set)
date: 2026-12-03
plan: docs/plans/AB_Reader_Admin_Waveform_Plan_v0.0.5.md (sections 0D, 0C, 0B first); PF analysis: AB_PF_Wiring_Analysis_2026-12-03.md
supersedes: HANDOFF_2026-12-03_AB_reader_admin_waveform.md
---

# Resume point: Phase 0 has run on the real meters; admin 0.0.3 fixes the first-run issues

**Status 2026-12-03 evening:** the user ran `inventory`, `offsets`, `websnap` and `bench`. The results are in plan v0.0.4, section 0C.

* CSP is about 1.5x faster than web, with 0 errors, so the monitor 1.8.0 default is CSP.
* MAC fixed in admin 0.0.3 (index page).
* `offsets` was inconclusive; 0.0.3 prints an element map.

Next, the user reruns:

```
python ab_admin_cli.py inventory --ips 10.16.130.51,10.16.130.54
python ab_admin_cli.py --ip 10.16.130.51 offsets
python ab_admin_cli.py --ip 10.16.130.54 offsets
python ab_admin_cli.py --interval 0.02 bench --ips 10.16.130.51,10.16.130.54 --cycles 10 --out bench
```

Then Phase 1 starts (plan v0.0.5, section 0D).

**PF and wiring (re-read from 1403-IN001A Table 4.5):** a negative PF means lagging; .54 is normal; on .51 the L3 CT is reversed (see `AB_PF_Wiring_Analysis_2026-12-03.md`). A `wiring` check is staged for admin 0.1.0.


## What is saved locally (never on GitHub)

* `AB Power Meter Monitor\AB_Admin_Module\` is now **admin 0.0.2**.
  * New: `ab_admin\diag.py` and the CLI commands `inventory`, `offsets`, `websnap` and `bench`. All are read-only.
  * New: `environment-admin-py37.yml`.
  * Updated: the README (md and pdf), the requirements, and the version headers on every file.
  * `vszh5_writer.py` 0.0.32 is in the same folder.
  * Tests: 37 pass on Python 3.7.12 and 3.13, including the offscreen GUI test.
* `AB Power Meter Monitor\AB_Power_Meter_Monitor_1.7.1_changes\` holds the 5-meter change set for the software team.
  * `new\` contains the 5 changed files; `orig\` contains the 1.7.0 versions.
  * The diff is `monitor_1.7.0_to_1.7.1.diff`.
  * Copy `new\*` over a 1.7.0 tree to get 1.7.1.
  * The Grafana JSON and `prometheus.yml` are unchanged; they need no IPs.

## Standing rule (user, 2026-12-03): full bundle after every update

After every update, build a **7z of the whole AB Power Meter section**, not the whole repo:

1. Start from the GitHub folder `GBO_Maser_Control/AB_Power_Meter_Monitor_1.7.0`, downloaded read-only from the newest commit.
2. Overlay every local change. That includes the monitor files, `AB_Admin_Module`, and the plans and handoffs in `AB_Admin_Module/docs/plans`.
3. Add each monitor change as a `patch/00NN-*.diff`, and update `BUNDLE_MANIFEST.txt`.
4. Regenerate `SHA256SUMS.txt`.
5. Keep the top folder name as it is on GitHub, so the archive extracts straight over the repo folder.
6. Save the archive to `C:\Users\wwallace\Claude\Projects\AB Power Meter Monitor\` as `AB_Power_Meter_Monitor_<monitor ver>_admin_<admin ver>_<date>.7z`.

**Never push to GitHub.**

* First bundle: `AB_Power_Meter_Monitor_1.7.1_admin_0.0.2_2026-12-03.7z`. It is built on commit 09b6c3c, where the user had set `IP_LIST` to .51 and .54; 1.7.1 lists all five.
* Run the admin tools from the bundle or from the Claude folder. The GitHub working copy still has admin 0.0.1 until the user copies the bundle over it.

## Run next (read-only; from the `AB_Admin_Module` folder)

```
python ab_admin_cli.py inventory --ips 10.16.130.51,10.16.130.54
python ab_admin_cli.py --ip 10.16.130.51 offsets
python ab_admin_cli.py --ip 10.16.130.54 offsets
python ab_admin_cli.py websnap --ips 10.16.130.51,10.16.130.54 --out websnap
python ab_admin_cli.py bench --ips 10.16.130.51,10.16.130.54 --cycles 10 --out bench
```

Send back:

* the console output of each command;
* the `websnap_*` folder, zipped;
* `bench\bench_*.json`.

Once the other meters are connected, `inventory` with no `--ips` checks all five and records each in `%USERPROFILE%\.ab_admin\meters.json`.

## Open points for the user

1. **PT ratio.** The meters are programmed 2400:120 (20:1). The "1:1" figure is the analog-input (Vaux) scale. Confirm against the drawings.
2. **Oscillograph type is 0 on both meters.** That gives only 12-cycle V1 and I1 captures, 432 points each. Changing it to 1-6 (7 channels, up to 10.8 kHz) is a T2 write through the admin flow. Decide when Phase 3 starts.
3. **Clock on .51 is 2022.** The first real write will be `set_time` (local time by default) after Phase 1's snapshot and restore exist.

## After the runs: Phase 1

1. Build the reader package `ab_meter_reader`. It has a frame guard and is read-only on Python 3.7.
2. Build the web-to-CSP map from the websnap.
3. In admin 0.1.0, add:
   * batch operations;
   * the full snapshot and restore;
   * web-compare-first;
   * a MAC column in the GUI.
4. Build monitor 1.8.0-rc1 with `DATA_SOURCE` (CSP full float on by default for the float tables) and the shadow diff.

## Resume prompt

> Resume the AB Power Meter work from `AB_Admin_Module\docs\plans\HANDOFF_2026-12-03b_phase0_built.md` and plan v0.0.5 (section 0D is the Phase 1 work list). Here are the Phase 0 outputs: ... Start Phase 1. Save locally only; never write to GitHub.
