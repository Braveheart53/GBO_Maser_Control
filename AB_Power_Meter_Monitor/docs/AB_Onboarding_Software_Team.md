---
doc_title: AB Power Meter software - onboarding guide for the software team
version: 0.0.1
date: 2026-12-07
applies_to: monitor 1.9.2, AB Admin 0.7.0, exporter 0.3.0, Grafana builder 0.1.0, vszh5_writer 0.0.33
author: William W. Wallace, NRAO/GBO
---

# AB Power Meter - onboarding guide

**Audience:** developers taking over or extending the monitor, the exporter and the admin tool.

Read `AB_Architecture.md` first (about 15 minutes). `AB_Operator_Runbook.md` describes how the tools are used on site.

---

## 1. First hour: environment and a green test run

### 1.1 Python environments (mamba / miniforge)

| Purpose | File | Name | Python | Notes |
|---|---|---|---|---|
| Monitor, production host | `environment-py37.yml` (+ `requirements-py37.txt`) | `abmeter37` | 3.7.12 | pip 24.0; PySide6 6.2.4 + pyqtgraph 0.12.4 + qtpy 2.4.3 |
| Monitor, development | `environment.yml` / `environment-conda.yml` | - | 3.12 | primary development target |
| Admin, RHEL / 3.7 | `AB_Admin_Module/environment-admin-py37.yml` | `ab_admin_py37` | 3.7.12 | PySide6 6.4.0, Qt.py 2.0.3, pyqtgraph 0.12.4, numpy, h5py |
| Admin, workstation | `AB_Admin_Module/environment-admin.yml` | `ab_admin` | 3.12 | |

Create an environment:
```
mamba env create -f environment-py37.yml            # run where requirements-py37.txt is
mamba env create -f AB_Admin_Module/environment-admin-py37.yml
mamba activate abmeter37
```

The admin core and CLI need only the standard library. The GUI and the waveform recorder need PySide6 + Qt.py (admin) or qtpy (monitor), plus numpy, h5py and pyqtgraph.

### 1.2 Run every test (no meter needed)

```
python AB_Admin_Module/tests/run_admin_tests.py     # 59 tests, CSP emulator + offscreen GUI
python tests/run_all_tests.py --quick               # monitor suites incl. 2-min headless soak
QT_QPA_PLATFORM=offscreen python tests/run_all_tests.py --only live_plots,gui_soak   # Linux, no display
```

Everything must pass on **Python 3.7** and on the current Python before a release.

### 1.3 Play with emulated meters
```
python AB_Admin_Module/tests/ab_csp_emulator.py --port 22222 --http-port 8080   # real-card numbering (base 0)
python AB_Admin_Module/ab_admin_cli.py --ip 127.0.0.1 --port 22222 probe
python tests/ab_meter_emulator.py --hosts 127.0.0.2,127.0.0.3 --port 8080         # monitor web emulator
```

---

## 2. Repository and bundle layout

| Path | What |
|---|---|
| `ab_power_meter_monitor.py` | Monitor: poller, store, writers, RAM flush, GUI, CLI (about 5700 lines, `# %%` cells) |
| `ab_meter_reader/` | Read-only CSP reader: `ro_transport.py` (frame guard), `ro_pccc.py`, `ro_codec.py`, `source_csp.py`, `compare.py`, `csp_web_map.json`, `tools/verify_map.py` |
| `ab_live_plots.py` | pyqtgraph panels for the monitor GUI |
| `ab_prometheus_exporter.py`, `ab_grafana_dashboard.py`, `monitoring/` | Prometheus / Grafana integration |
| `vszh5_writer.py` | **Master** Veusz writer 0.0.33. The same file is in `AB_Admin_Module/` |
| `tests/` | Monitor tests and emulator, `run_all_tests.py` |
| `AB_Admin_Module/` | Admin package `ab_admin/`, `ab_admin_cli.py`, `ab_admin_gui.py`, `tests/`, `scheduling/`, `docs/plans/` |
| `docs/` | This guide, the architecture doc, the runbook, figures, the LuaLaTeX manual (1.7.0; superseded where the READMEs differ) |
| `CHANGELOG.md`, `AB_Admin_Module/CHANGELOG_admin.md` | Full change history |
| `BUNDLE_MANIFEST.txt`, `SHA256SUMS.txt` | Release description and checksums |

The folder keeps the GitHub name `AB_Power_Meter_Monitor_1.7.0`, so a bundle extracts over the repo folder. The base is GitHub `Braveheart53/GBO_Maser_Control` commit 09b6c3c.

---

## 3. House rules

1. **Never push to GitHub from these sessions.** Work in local folders; releases are 7z bundles in `C:\Users\wwallace\Claude\Projects\AB Power Meter Monitor\`. Reading from GitHub is fine.
2. **Semantic versioning, `MAJOR.MINOR.PATCH`, from 0.0.1:**
   - Every code change bumps the file's `Version` header and `__version__`.
   - It also adds a `REVISION HISTORY` line (newest first) and a `CHANGELOG` entry.
   - Bundles are named `AB_Power_Meter_Monitor_<monitor>_admin_<admin>_<date>.7z`.
3. **`vszh5_writer.py` has one master line**, owned by the RF project registry (`vszh5-writer-registry.md`). Before any writer change:
   - check every copy (`vszh5_writer_version_check_2026-12-07.md`);
   - take the next free number;
   - never fork-number.
4. **Python 3.7 language level** for everything that runs on the production host: no walrus operator, no `str.removeprefix`, no positional-only parameters.
5. **GUIs:**
   - Admin uses Qt.py (preferred binding PySide6); the monitor uses qtpy.
   - Every GUI has a **light/dark** View menu entry.
   - Every control gets a tool tip and What's This text. Admin texts live in `ab_admin/gui_help.py`.
6. **Code style:**
   - House header block (title, version, author, licence, revision history).
   - NumPy-style docstrings and type hints.
   - `# %%` cells so Spyder can run sections.
   - The last cell of a module is a self test.
7. **Monitor safety:** the monitor must never be able to write to a meter.
   - Do not import `ab_admin` from the monitor.
   - Do not add frames to `ro_transport.ALLOWED_FRAMES`.
   - `tests/test_reader_readonly.py` enforces this.
8. **Admin safety:** every write goes through `MeterAdminClient.execute`.
   - No new write path may bypass the tier check, the element-base check, the backup, the lock or the audit.
   - Writes are never retried.
9. **Memory:** long runs must stay bounded. Use the RAM flush in the monitor, and keep only the newest capture in RAM in the recorder.
10. **Documentation:**
    - Markdown for Obsidian (equations in LaTeX), PDF via pandoc + **LuaLaTeX**.
    - Every reply or document lists its references in IEEE style.

---

## 4. Common tasks

### 4.1 A new meter comes online (e.g. .52)
1. It is already in `IP_LIST` (monitor) and `SITE_METERS` (admin `registry.py`). The name is defined twice, in `METER_NAMES` (monitor: tabs, `.vszh5`, exporter `ab_meter_info`, Grafana rows) and `SITE_METERS` (admin). Keep them equal: the admin test `TestNamesMatchMonitor` fails otherwise.
2. Run `probe` on it. This stores the element base.
3. Run `inventory`, which stores the MAC, ratios and firmware.
4. Ask the monitoring administrators to rebuild the Grafana dashboard (`monitoring/README_monitoring.md` section 3; the hand-off checklist is its section 0).
5. Decide its clock-sync setting: `meter-settings --clock-sync on|off`.

### 4.2 A web/CSP mismatch in the shadow log
1. Find the row in `logs/shadow_*.csv`: page, index and name.
2. Fix `ab_meter_reader/csp_web_map.json` (element, codec or type), or mark it `known_diff` with a reason.
   - `tools/build_default_map.py` keeps `known_diff` and `note` when it rebuilds the map.
3. Verify with `python -m ab_meter_reader.tools.verify_map --ips <ip> --cycles 3 --out verify`.
4. Bump `ab_meter_reader` and the monitor; add tests if the codec changed.

### 4.3 A new admin command or table field
1. Add the field to `ab_admin/schema_pm2.py` with the manual reference and its **tier**, or add a `CommandSpec` in `commands.py`.
2. Model it in `tests/ab_csp_emulator.py` and add a test.
3. Add the GUI help text to `gui_help.py`.

### 4.4 Release
1. Bump the versions, run all tests on 3.7 and the current Python, and rebuild the PDFs:
   ```
   pandoc X.md -o X.pdf --pdf-engine=lualatex -V geometry:margin=2cm -V mainfont="DejaVu Sans" -V monofont="DejaVu Sans Mono"
   ```
2. Write `BUNDLE_MANIFEST.txt` and regenerate `SHA256SUMS.txt` for every file.
3. Build the 7z, extract it to a fresh folder, and check the sums and tests there.
4. Copy the archive to the bracca folder and update the handoff and next-steps notes in `docs/plans/` and in the Claude project.

---

## 5. Key systems and how they connect

| System | Owner / location | Interface |
|---|---|---|
| Meters .50-.54 | Site electrical | CSP TCP 2222, HTTP 80 |
| Monitor host (RHEL, Python 3.7) | Software team | systemd `abmeter.service`, `ab-exporter.service` |
| Prometheus / Grafana | Monitoring host administrators | Scrapes `:9184/metrics` |
| bracca (Windows workstation) | W. W. Wallace | Admin tool, test runs, release folder |
| Claude project "AB Power Meter Software" | - | Plans, handoffs, next steps (`claude/*.md`) |

---

## 6. Who to ask

| Topic | Contact |
|---|---|
| Code, design decisions, release history | W. W. Wallace (author), NRAO/GBO |
| Meter wiring, CTs/PTs, batteries | Site electrician |
| Meter firmware, spares | Rockwell Automation TechConnect |
| Network, firewall | NRAO network administrators |
| Prometheus / Grafana hosts | Monitoring host administrators |

## References
| # | Reference (IEEE) |
|---|---|
| [1] | Rockwell Automation, *Bulletin 1403 Ethernet Communications Card Installation Instructions*, Pub. 1403-IN005A-EN-P. [Online]. Available: https://literature.rockwellautomation.com/idc/groups/literature/documents/in/1403-in005_-en-p.pdf |
| [2] | T. Preston-Werner, "Semantic Versioning 2.0.0." [Online]. Available: https://semver.org/spec/v2.0.0.html |
