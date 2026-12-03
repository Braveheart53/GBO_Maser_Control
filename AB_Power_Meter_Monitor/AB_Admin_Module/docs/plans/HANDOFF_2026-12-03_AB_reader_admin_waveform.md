---
title: HANDOFF - AB reader / admin / waveform work (resume point)
date: 2026-12-03
plan: docs/plans/AB_Reader_Admin_Waveform_Plan_v0.0.2.md
status: PLAN APPROVED IN PRINCIPLE - Phase 0 waits for items A and B below
---

# Resume point, 2026-12-03

## Where things stand

* **AB_Admin_Module 0.0.1** is built and saved here; it is unchanged since its build.
  * 31 emulator tests pass.
  * It is read/write and tiered, and every write needs `--execute`.
* **Plan v0.0.2** is in `docs/plans/`. Section 0A records every answer the user gave.
* **vszh5_writer 0.0.32** (from the RFI Evaluator) is saved in this folder as `vszh5_writer.py`.
  * SHA-256 `121c720b408f7538a8a8959c304be33961737859b7b62bb382b856f4dd12238b`.
  * It parses under the Python 3.7 grammar.
* **Monitor 1.7.0** is untouched. The Grafana JSON and `prometheus.yml` need **no** change for 5 meters: both are IP-free. Only the IP lists change, in monitor 1.7.1 (Phase 0).
* **Nothing has been written to GitHub, now or ever.**

## Waiting on the user (blocks Phase 0)

**A. Oscillograph settings, read-only, for .51 and .54.** Use either method:

1. Browser: open `http://10.16.130.51/0` and `http://10.16.130.54/0`. Note these values:
   * Oscillograph Type
   * Oscillograph Overwrite Timeout
   * PT Primary and PT Secondary
   * CT Primary and CT Secondary
2. Command line, from this folder (read-only):
   ```
   python ab_admin_cli.py --ip 10.16.130.51 --json read N11 N30 --raw > n11_n30_51.json
   python ab_admin_cli.py --ip 10.16.130.54 --json read N11 N30 --raw > n11_n30_54.json
   ```

**B. Web timing baseline**, from Windows PowerShell 5.1 or later. It makes read-only HTTP GETs only. Run it 3 times and paste the output.

```powershell
$ips = '10.16.130.51','10.16.130.54'
foreach ($ip in $ips) {
  $tot = 0
  foreach ($p in 0..10) {
    $t = Measure-Command {
      try   { Invoke-WebRequest -UseBasicParsing -TimeoutSec 8 "http://$ip/$p" | Out-Null }
      catch { Write-Host "$ip page $p failed: $($_.Exception.Message)" }
    }
    "{0} page {1,2}: {2,6:N3} s" -f $ip, $p, $t.TotalSeconds
    $tot += $t.TotalSeconds
  }
  "{0} total 11 pages: {1:N2} s" -f $ip, $tot
}
```

Alternatively, run the exporter locally. No Prometheus is needed:

```
python ab_prometheus_exporter.py --ips 10.16.130.51,10.16.130.54 --count 5 --interval 30
```

While it runs, open `http://localhost:9184/metrics` and read `ab_meter_poll_duration_seconds`.

## Phase 0 work list (build in the cloud, save here, never to GitHub)

| Version | Work |
|---|---|
| admin 0.0.2 | read-only tools `offsets`, `websnap`, `bench`, `mac` (web, diagnostic-reply OUI and label methods; no ARP, because the PC is routed) |
| admin 0.0.2 | `detect_element_base` tie flag; `compare.load_monitor` parent-folder search |
| admin 0.0.2 | `environment-admin-py37.yml`: python 3.7, pyside6 6.4.0 (or pyside2 5.15.6), qt.py 2.0.3, pyqtgraph 0.12.4, numpy 1.21.6, h5py 3.7.0, backports.zoneinfo + tzdata (verify) |
| admin 0.0.2 | runtime test on Python 3.7: the admin tests, the GUI started offscreen, and vszh5_writer 0.0.32 writing one file |
| monitor 1.7.1 | 5 meters (.50-.54) in `IP_LIST`, the two Windows `.bat` files, `install.sh` and the service example |
| monitor 1.7.1 | fast fail on a dead meter (if page 0 fails, skip that meter's other pages for the cycle) |
| monitor 1.7.1 | README, SHA256SUMS and version bump; JSON/YAML untouched |
| emulator | offset-ignore mode, an index page with a MAC, an N29 waveform generator, log-pointer behaviour |

After Phase 0 come Phases 1-4, as listed in plan v0.0.2 section 9.

## Resume prompt (paste into a new session)

> Resume the AB Power Meter work from `AB Power Meter Monitor\AB_Admin_Module\docs\plans\HANDOFF_2026-12-03_AB_reader_admin_waveform.md` and plan v0.0.2. Here are items A and B: ... Start Phase 0. Save locally only; never write to GitHub.
