---
doc_title: AB Power Meters - Prometheus and Grafana set-up
version: 0.1.0
date: 2026-12-07
applies_to: monitor 1.9.2, ab_prometheus_exporter 0.3.0, ab_grafana_dashboard 0.1.0, AB Admin 0.7.0
author: William W. Wallace, NRAO/GBO
---

# AB Power Meters — Prometheus and Grafana

Live dashboards of the Allen‑Bradley site power meters: one row per meter, one
plot per unit with every parameter of that unit as a trace. The meters are read
by `ab_prometheus_exporter.py` 0.3.0, which uses the monitor
(`ab_power_meter_monitor.py` 1.9.2) as a library and **writes no files**.

**Same meters, same names as the admin tool.** The exporter polls the
monitor's `IP_LIST` and names the meters with the monitor's `METER_NAMES`.
These are the same five meters and names as the admin tool's `SITE_METERS`, and
an admin test (`TestNamesMatchMonitor`) fails if the two lists ever differ:

| IP | Name (admin tool, monitor tabs, `ab_meter_info`, Grafana rows) | Connected (2026‑12) |
|---|------|---|
| 10.16.130.50 | East Feeder and 40ft | not yet |
| 10.16.130.51 | GBT | yes |
| 10.16.130.52 | 20m and 85-1 and Interferometer | not yet |
| 10.16.130.53 | 140ft | not yet |
| 10.16.130.54 | Main Site Feeder | yes |

To rename a meter, change **both** `METER_NAMES` (monitor) and `SITE_METERS`
(`AB_Admin_Module/ab_admin/registry.py`), run the tests, restart the exporter
and rebuild the dashboard (section 3).

## 0. Hand-off: what the Prometheus / Grafana administrator must do

Whoever runs the exporter host, Prometheus and Grafana needs the bundle
(`AB_Power_Meter_Monitor_<ver>_admin_<ver>_<date>.7z`), this guide, and the
following. Everything is read only towards the meters.

| # | Requirement | Detail | How to check |
|-|----|--------------|------|
| 1 | **Exporter host** | Linux (RHEL 9 tested by script, Python 3.7 from conda‑forge) or Windows. Install the **whole bundle folder**: the exporter imports `ab_power_meter_monitor.py`, which needs `ab_meter_reader/` for the CSP source. | `python ab_prometheus_exporter.py --once --print-json --ips 10.16.130.51` prints one JSON line, exit code 0 |
| 2 | **Network: exporter host to the meters** | TCP **80** (web pages) to 10.16.130.50–.54. TCP **2222** (CSP) as well when `AB_DATA_SOURCE` is `csp` or `shadow`. Outgoing only; the meters never connect back. | `python AB_Admin_Module/ab_admin_cli.py probe --ip 10.16.130.51` (read only) lists 80 and 2222 as open |
| 3 | **Network: Prometheus to the exporter** | TCP **9184** (`--port`) on the exporter host, or TCP 9091 to a Pushgateway for single runs. RHEL: `firewall-cmd --permanent --add-port=9184/tcp`. | Prometheus *Status → Targets*: `ab_power_meter` **UP** |
| 4 | **Meter list** | All five IPs (the default of `install.sh`, `ab-exporter.service` and both Windows `.bat` files). A meter that is not connected yet costs a few seconds per poll and shows *DOWN*. | `count by (ip) (ab_meter_up)` returns 5 lines |
| 5 | **Data source** | The templates set `AB_DATA_SOURCE=web` (exactly the 1.7 behaviour). Switch to `csp` (about 3x faster, full float precision, web fallback) only after the monitor's shadow review (`docs/AB_Operator_Runbook.md` section 7), then restart the exporter. Without the variable, monitor 1.8+ uses **csp**. | `systemctl show ab-exporter -p Environment` |
| 6 | **Exporter version 0.3.0** | Adds `ab_meter_info{ip,name}`. All other metric names and labels are unchanged, so existing history and dashboards keep working. | `ab_meter_build_info` shows `version="0.3.0"` |
| 7 | **Prometheus job** | `job_name: ab_power_meter`, target `exporter-host:9184`, `scrape_interval` = the exporter's `--interval` (30 s). Copy from `monitoring/prometheus/prometheus.yml`. | `promtool check config prometheus.yml` |
| 8 | **Grafana data source** | Prometheus data source with uid `ab-prometheus` (`grafana/provisioning/datasources/ab_prometheus.yaml`), or pick another in the dashboard's *Data source* drop‑down. | dashboard *Overview* row shows data |
| 9 | **Grafana dashboard** | Build it with `ab_grafana_dashboard.py` 0.1.0 (section 3): rows are titled `Meter 10.16.130.51  GBT`, as in the admin tool. Import the JSON, provision it, or upload it with a service‑account token in `GRAFANA_TOKEN`. | one row per meter, with the name |
| 10 | **Clock** | The plots use the exporter host's clock: keep `chronyd` (Linux) or w32time (Windows) running. | `chronyc tracking` |

![Per-meter dashboard (Grafana 12.2, emulated meters)](grafana/ab_power_meters_example.png)

## How the pieces fit

```
meters --HTTP--> ab_prometheus_exporter.py --+-- /metrics  <-- pull --  Prometheus --> Grafana
 (10.16.130.x)    (Python 3.7 or 3.12)        +-- push -->  Pushgateway <-- pull --'
                                              +-- JSON line per poll on stdout (--print-json)
```

| Mode | Command | Prometheus gets the data by | Use when |
|---|---|---|---|
| **Continuous** | `python ab_prometheus_exporter.py --ips … --interval 30` | scraping the exporter's `/metrics` (job `ab_power_meter`) | the exporter host is reachable from Prometheus; normal operation |
| Continuous, push | `… --push-gateway http://pushgw:9091 --no-http` | scraping the Pushgateway | Prometheus cannot reach the exporter host (firewall) |
| **Single run** | `python ab_prometheus_exporter.py --once --push-gateway http://pushgw:9091` | scraping the Pushgateway | cron / systemd timer / Windows Task Scheduler runs it on a schedule |
| Dict only | `… --once --print-json` or `--print-json` | — | another program reads the values from the pipe |

Every poll produces the same dict, from the command line (`--print-json`) or
from Python:

```python
import ab_prometheus_exporter as exp
snap = exp.poll_once(["10.16.130.50", "10.16.130.54"])          # single run
for snap in exp.iter_updates(["10.16.130.50"], interval=30):    # continuous
    volts = snap["by_unit"]["10.16.130.50"]["V"]                # one panel's traces
exp.start_server(["10.16.130.50"], port=9184)                   # also serve /metrics
```

`snap["meters"][ip]["tables"][table]["values"][parameter] = [value, unit]` and
`snap["by_unit"][ip][unit]["<table> / <parameter>"] = value` — `by_unit` is
exactly how the dashboard groups its traces.

## 1. Python environment (Python 3.7 host, RHEL 9)

RHEL 9's own `python3` is 3.9 and there is **no Python 3.7 package** for it,
so the 3.7 interpreter comes from conda‑forge (Miniforge / mamba). The
installer does all of it — environment under the install folder, pip upgrade,
wheels only (no compiler), service account, systemd units, SELinux labels:

```
sudo ./install.sh --mamba --py37 --only-exporter --ips 10.16.130.50,10.16.130.54 --open-port
sudo ./install.sh --mamba --py37 --only-exporter --ips 10.16.130.50,10.16.130.54 \
     --once-timer --push-gateway http://localhost:9091 --once-period 60    # single runs
```

By hand (any Linux with glibc ≥ 2.28):

```
mamba create -y -p /opt/abmeter/env -c conda-forge python=3.7.12 pip=24.0
/opt/abmeter/env/bin/python -m pip install --upgrade "pip<24.1"
/opt/abmeter/env/bin/python -m pip install --only-binary=:all: -r requirements-py37.txt
```

**Upgrade pip first.** The pip bundled with Python 3.7 (20.1) cannot read the
`manylinux_2_28` wheel tags (PySide6 6.5.3) and fails or falls back to
building from source; pip 24.0 is the last release for 3.7.
`prometheus_client==0.17.1` is the last release for 3.7 (0.18.0 has no 3.7
build).

Verified 2026‑10‑27 with exactly `requirements-py37.txt` on **Python 3.7.12**
(pip 24.0): requests 2.31.0, urllib3 2.0.7, beautifulsoup4 4.15.0, lxml 5.4.0,
psutil 7.2.2, prometheus_client 0.17.1, numpy 1.21.6, astropy 4.3.1, openpyxl
3.1.3, h5py 3.8.0, PySide6 6.5.3, matplotlib 3.5.3 — monitor, exporter,
dashboard and memory‑release test suites all pass; also with conda‑forge's
own 3.7 builds, and on **Python 3.12.3** (prometheus_client 0.26.0). The
exporter and the dashboard builder need only requests, beautifulsoup4, lxml,
psutil and prometheus_client.

### RHEL 9 specifics

| Topic | What to do |
|---|---|
| Python 3.7 | conda‑forge via Miniforge (`install.sh --mamba --py37`); never the system `python3` (3.9) |
| Environment location | under the install folder (`/opt/abmeter/env`), not in root's home: the `abmeter` service account must read it, and SELinux does not let services run programs from home folders |
| SELinux (enforcing) | `install.sh` labels `env/bin`, `venv/bin` and the wrapper `bin_t` (`semanage fcontext` + `restorecon`; `chcon` if `policycoreutils-python-utils` is missing). Check denials with `ausearch -m AVC -ts recent` |
| Outgoing to the meters | TCP 80, plus TCP 2222 for `AB_DATA_SOURCE=csp` / `shadow` (firewalld allows outgoing by default; check any site ACL between the exporter host and 10.16.130.0/24) |
| firewalld | Prometheus on another host must reach port 9184: `--open-port`, or `firewall-cmd --permanent --add-port=9184/tcp && firewall-cmd --reload`; 9091 (Pushgateway), 9090 (Prometheus), 3000 (Grafana) likewise when used remotely |
| systemd 252 | units verified with `systemd-analyze verify`; `StartLimitBurst` / `StartLimitIntervalSec` now in `[Unit]` (in `[Service]` the interval was ignored) |
| Prometheus, Pushgateway | not in the RHEL repositories: official release tarballs + `monitoring/systemd/prometheus.service`, `pushgateway.service` |
| Grafana | Grafana's RPM repository; provisioning in `/etc/grafana/provisioning/`, dashboards folder e.g. `/var/lib/grafana/dashboards/ab_power_meters` (owned by `grafana`) |
| Time | the plots use the exporter host's clock for fetch times — keep `chronyd` running |

## 2. Prometheus

Copy the two jobs of `monitoring/prometheus/prometheus.yml` into your
`prometheus.yml` (or use the file as it is), set the targets, then reload
Prometheus:

* `ab_power_meter` → `host:9184` of the continuous exporter;
  `scrape_interval` = the exporter's `--interval`.
* `pushgateway` → `host:9091`, with `honor_labels: true` so pushed data keeps
  `job="ab_power_meter"` and `instance=<host>`; needed only for single runs or
  `--push-gateway`.

Check it with `promtool check config prometheus.yml`. The Pushgateway is a
separate program from the Prometheus project (default port 9091).

## 3. Grafana

**Data source.** Copy `grafana/provisioning/datasources/ab_prometheus.yaml` to
Grafana's `conf/provisioning/datasources/` (Linux packages:
`/etc/grafana/provisioning/datasources/`), set `url` to your Prometheus and
restart Grafana. An existing Prometheus data source works as well — pick it in
the dashboard's *Data source* drop‑down.

**Dashboard — three ways:**

1. *Provisioning*: copy `grafana/provisioning/dashboards/ab_power_meters.yaml`
   to `conf/provisioning/dashboards/`, set its `path`, put the JSON file there.
   Grafana picks up changed files within 60 s.
2. *Import*: Dashboards → New → Import → upload the JSON file.
3. *HTTP API*: `ab_grafana_dashboard.py --grafana-url http://grafana:3000`
   with a service‑account token (Editor) in the environment variable
   `GRAFANA_TOKEN` (never on the command line).

**The dashboard JSON contains no data and polls nothing.** Every panel is a
PromQL query against Prometheus; the only IP addresses in it are label
*filters* (`ip="10.16.130.50"`). What a panel shows is whatever the exporter
polled and Prometheus stored under that `ip` label — so the meter list that
matters is the **exporter's** `--ips`, not the JSON.

**Which JSON.** Two layouts are built by `ab_grafana_dashboard.py` 0.1.0:

| Layout | Rows | Row title | When a meter is added |
|---|---|---|---|
| `--layout per-ip` (default) | one fixed row per meter **that answered while the JSON was built** | `Meter 10.16.130.51  GBT` (name from `METER_NAMES`; `--names` overrides) | rebuild the JSON |
| `--layout repeat` | one row repeated by Grafana for every `ip` in `ab_meter_up` (variable *Meter*) | `Meter 10.16.130.51` (Grafana cannot put a second label into a repeated row title) | nothing to do |

The shipped `grafana/dashboards/ab_power_meters.json` is a **repeat** build, so
it works without a rebuild but shows IPs only. **For named rows, build a per‑ip
JSON** on a host that reaches the meters. Since 0.1.0 the names come from the
monitor automatically and `--names` is no longer needed:

```
python ab_grafana_dashboard.py --ips 10.16.130.50,10.16.130.51,10.16.130.52,10.16.130.53,10.16.130.54 --out monitoring/grafana/dashboards/ab_power_meters.json
```

The default inventory source (`--from-poll`) polls the meters **once**
(headless, no files except the dashboard JSON) and makes one panel per unit that
each meter actually reported. **A meter that does not answer during that one
poll gets no row**; the builder then prints
`WARNING: no answer from … - not in the dashboard`. Today only .51 and .54
answer, so a per‑ip build has two rows. When another meter is connected,
either

1. rebuild once it answers (check first with `python ab_check_meters.py`), or
2. use `--layout repeat` (rows follow `ab_meter_up`; a meter that is down still
   gets a row, shown *DOWN*), or
3. build from what Prometheus stored: `--from-prometheus http://prometheus:9090`
   (only meters that have reported values appear).

Other inventory sources: `--from-exporter http://host:9184/metrics`,
`--from-json line.json`. If the builder runs where the monitor cannot be
imported, rows fall back to the IP; pass `--names "10.16.130.51=GBT,..."` then.

**Names in your own panels.** `ab_meter_info{ip,name}` (constant 1) lets any
query carry the name, e.g.

```
ab_meter_value{unit="V"} * on (job, instance, ip) group_left (name) ab_meter_info
```

with the legend `{{name}} {{parameter}}`.

**The exporter must poll the same meters.** The monitor's `IP_LIST` (the
exporter's default), `install.sh`, `ab-exporter.service` and both Windows
`.bat` files list all five meters. A meter the exporter does not poll stays
*No data* in every layout.

**Data source.** The JSON selects the data source with uid `ab-prometheus`
(the provisioned one). If your Prometheus data source has another uid, pick it
in the dashboard's *Data source* drop‑down and save the dashboard.

### Checklist — is Prometheus set up correctly?

Run in Prometheus (*Query* page) or Grafana *Explore*:

| Query / page | Expected |
|---|---|
| *Status → Targets* | job `ab_power_meter` → `exporter-host:9184` is **UP** |
| `count by (job, instance, ip) (ab_meter_up)` | one line per real meter IP, `instance` = the exporter host:port, no `127.0.0.x` |
| `ab_meter_up{job="ab_power_meter"}` | 1 for every meter that answers |
| `time() - ab_meter_last_poll_timestamp_seconds` | below 3 × `--interval` |
| `count by (ip) (ab_meter_value)` | a non‑zero count for every answering meter |
| `ab_meter_info` | five lines, `name` as in the table at the top (exporter 0.3.0) |
| `ab_meter_build_info` | `version="0.3.0"`, `monitor_version="1.9.2"` |

### Dashboard shows `127.0.0.x` instead of the meter IPs

The dashboard never invents addresses: `127.0.0.2` / `127.0.0.3` are the
**emulated meters** of the test kit (`tests/ab_meter_emulator.py`,
`windows/4_gui_with_emulator.bat`, `5_headless_with_emulator.bat`), and
`127.0.0.1:9184` is the `instance` label of an exporter running on the same
host as Prometheus. Seeing them means Prometheus holds data from an exporter
(or pushes) that polled the emulator. Fix:

1. Stop every exporter / scheduled single run started with emulator IPs or
   `--url-template http://{ip}:8080/{page}`; run the exporter with the real IPs.
2. Pushed groups stay in the Pushgateway until deleted: open
   `http://pushgw:9091`, or delete a group with
   `curl -X DELETE http://pushgw:9091/metrics/job/ab_power_meter/instance/<instance>` [10].
3. Old series stay in the Prometheus TSDB until retention ends. Either wait,
   restrict the repeat layout's *Meter* variable with the regex
   `/^10\.16\.130\./`, or delete them — needs Prometheus started with
   `--web.enable-admin-api` [9]:

```
# Linux shell; the selector goes URL-encoded in the POST body
curl -X POST http://prometheus:9090/api/v1/admin/tsdb/delete_series \
     --data-urlencode 'match[]={__name__=~"ab_meter_.*",ip=~"127.0.0.[0-9]+"}'
curl -X POST http://prometheus:9090/api/v1/admin/tsdb/clean_tombstones
```

Rebuilding the dashboard JSON does **not** remove 127.0.0.x data; the
per‑ip JSON only hides it from the meter rows (the *Overview* row is filtered
by job only and still lists every `ip` of that job).

## 4. Run it

| | Continuous | Single run |
|---|---|---|
| Linux / RHEL 9 | `sudo ./install.sh --mamba --py37 --only-exporter --ips …` installs and starts `ab-exporter.service` | `… --once-timer --push-gateway http://host:9091 --once-period 60` installs `ab-exporter-once.service` + `.timer` (templates in `monitoring/systemd/`) |
| Windows | `windows\ab_exporter_continuous.bat` | edit `windows\ab_exporter_once.bat`, then `schtasks /Create /TN "AB meters single poll" /SC MINUTE /MO 1 /TR "C:\ABMeter\monitoring\windows\ab_exporter_once.bat"` |

**Data source.** `ab-exporter.service`, `ab-exporter-once.service` and both
`.bat` files set `AB_DATA_SOURCE=web`. After the shadow review, change it to
`csp` (`systemctl edit ab-exporter`, or the `set` line in the `.bat`) and restart
the exporter. The metrics, names and units are the same in both modes.

Exit codes of `--once`: 0 = at least one meter answered, 1 = none did,
2 = the push failed. Stop a continuous exporter with Ctrl+C, Ctrl+Break
(Windows), `systemctl stop` or `python ab_stop.py`.

## The dashboard

* **Overview**: *Meter answering* (UP / DOWN / STALE per IP), *Seconds since
  last poll*, *Poll duration*, *Fresh tables per meter*.
* **One row per meter**: a time‑series panel per unit — V, A, W, VAR, VA, %
  (power factor), Hz, kWh, kVARh, kVAh, s, min, ms — legend as a table with
  last / min / max / mean. Panels with more than six traces span the full width
  with the legend on the right. Values without a unit (configuration numbers,
  status words, counters) are a table at the end of the row.
* Variables: *Data source*, *Job* (`ab_power_meter` by default; a second job
  name lets pulled and pushed data be viewed separately) and, in the repeat
  layout, *Meter*.

A Pushgateway keeps the last pushed values until the next push, so after the
single runs stop the plots would continue flat. *Meter answering* therefore
shows **DOWN / STALE** when the last poll is older than
$t_\text{stale} = 3\,T$ ($T$ = poll or schedule period, `--interval`; change
with `--stale-after`), and *Seconds since last poll* turns orange after
$2.5\,T$ and red after $10\,T$.

![Single-run overview after the runs stopped](grafana/ab_power_meters_single_run_overview.png)

## No files are written

The exporter starts none of the monitor's writers (CSV, Markdown, FITS, XLSX,
`.vszh5`), no log file (log lines go to stderr, the JSON to stdout), no
pickle, and no `__pycache__` (`sys.dont_write_bytecode`). The test
`test_once_cli_json_exit_codes_no_files` compares the program and working
folders before and after a run. The only file the dashboard builder writes is
the dashboard JSON (`--out ""` with `--grafana-url` writes none).

## Verified (2026‑10‑27)

Emulated meters → exporter → Prometheus 3.5.0 + Pushgateway 1.11.1 → Grafana
12.2.0 (official release binaries, checksums verified), the exporter on
Python 3.7.12 throughout:

* continuous run: 274 polls at 5 s, one JSON line each, `/metrics` scraped
  every 5 s, no warning or error logged;
* single runs: 68 `--once --push-gateway` runs, all exit code 0, pushed group
  `job=ab_power_meter_once, instance=e2e-host`;
* the per‑meter, repeat and API‑uploaded dashboards rendered in headless
  Chromium with every panel showing data and no browser errors;
* unit tests on Python 3.7.12 (pip, `requirements-py37.txt`), 3.7.12
  (conda‑forge) and 3.12.3: `tests/test_exporter_offline.py` (9 checks),
  `tests/test_grafana_dashboard.py` (4), plus the monitor suites; all nine
  suites of `tests/run_all_tests.py --quick` on 3.12;
* `install.sh --mamba --py37 --only-exporter --once-timer` run end to end
  (micromamba standing in for mamba, `systemctl` stubbed): Python 3.7.12 env
  in the prefix, pip 24.0, every pin installed as a wheel, units rendered;
  the rendered `ExecStart` pushed to the Pushgateway; all units pass
  `systemd-analyze verify`.

**2026‑12‑07 (exporter 0.3.0, builder 0.1.0):**
- `tests/test_exporter_offline.py` (7 checks, including `ab_meter_info`) and `tests/test_grafana_dashboard.py` (4, named rows) pass on Python 3.7.12.
- The rendered `ab-exporter.service`, `abmeter.service` and `ab-exporter-once.service` pass `systemd-analyze verify`.
- The admin test `TestNamesMatchMonitor` confirms that the admin and monitor name lists are equal.

These tests use emulated meters at `127.0.0.x`; nothing was sent to the meter subnet, Prometheus or Grafana.

**Not verified here:** an actual RHEL 9 machine, and the site's Prometheus and Grafana servers. The tests ran on Ubuntu 24.04
(glibc 2.39; RHEL 9 has 2.34, above the 2.28 the wheels need), so the SELinux
and firewalld branches of `install.sh` and the systemd units under a real
systemd were not exercised. A first install on the RHEL 9 host should be
checked with `systemctl status`, `journalctl -u ab-exporter*` and
`ausearch -m AVC -ts recent`.

## Troubleshooting

| Symptom | Fix |
|---|---|
| Panels say *No data*, Overview works | wrong *Job* selected, or the dashboard was built for other IPs — rebuild or use the repeat JSON |
| A meter has no row after a rebuild | it did not answer during the builder's one poll (`WARNING: no answer from …`) — rebuild when it answers, or `--layout repeat` |
| Row exists, every panel *No data* | the exporter does not poll that IP — add it to the exporter's `--ips` / `IPS=` |
| Meter IPs shown as `127.0.0.x` | emulator data in Prometheus / the Pushgateway — see *Dashboard shows 127.0.0.x* above |
| *Datasource ab-prometheus was not found* | pick your Prometheus in the *Data source* drop‑down and save |
| Repeated rows empty (custom dashboards) | match a multi-value variable with `ip=~"$ip"`: Grafana regex-escapes it for Prometheus |
| Pushed values never change | the single runs stopped; *Meter answering* shows STALE; check the timer / task |
| Rows titled by IP only | repeat layout, or the builder could not import the monitor: build `--layout per-ip`, or pass `--names` |
| `ab_meter_info` missing | exporter older than 0.3.0: install the bundle's `ab_prometheus_exporter.py` and restart it |
| Meter DOWN, the web page opens in a browser | `AB_DATA_SOURCE=csp` but TCP 2222 is blocked: open it, or set `web` |
| Duplicate traces | pulled and pushed data under the same job — give one of them another `--push-job` |
| `400` from the Pushgateway | do not combine pushes with `--timestamps` (the exporter never does) |
| `prometheus_client` missing on Python 3.7 | `pip install prometheus_client==0.17.1` |
| pip on 3.7: *No matching distribution found for PySide6==6.5.3* | `python -m pip install --upgrade "pip<24.1"` first |
| Service fails with *Permission denied* (RHEL) | SELinux: `ausearch -m AVC -ts recent`; label the env `bin_t` (install.sh does) |
| Prometheus target *down* from another host | firewalld: open 9184/tcp (`install.sh --open-port`) |

## References

| # | Reference (IEEE) |
|---|---|
| [1] | Prometheus Authors, "Writing exporters," *Prometheus documentation*. [Online]. Available: https://prometheus.io/docs/instrumenting/writing_exporters/ |
| [2] | Prometheus Authors, "When to use the Pushgateway," *Prometheus documentation*. [Online]. Available: https://prometheus.io/docs/practices/pushing/ |
| [3] | Prometheus Authors, "Exporting to a Pushgateway," *prometheus_client documentation*. [Online]. Available: https://prometheus.github.io/client_python/exporting/pushgateway/ |
| [4] | Prometheus Authors, "Configuration — scrape_config (honor_labels)," *Prometheus documentation*. [Online]. Available: https://prometheus.io/docs/prometheus/latest/configuration/configuration/ |
| [5] | Grafana Labs, "Provision Grafana," *Grafana documentation*. [Online]. Available: https://grafana.com/docs/grafana/latest/administration/provisioning/ |
| [6] | Grafana Labs, "Dashboard HTTP API," *Grafana documentation*. [Online]. Available: https://grafana.com/docs/grafana/latest/developers/http_api/dashboard/ |
| [7] | Grafana Labs, "Variables," *Grafana documentation*. [Online]. Available: https://grafana.com/docs/grafana/latest/dashboards/variables/ |
| [8] | Grafana Labs, "JSON model," *Grafana documentation*. [Online]. Available: https://grafana.com/docs/grafana/latest/dashboards/build-dashboards/view-dashboard-json-model/ |
| [9] | Prometheus Authors, "HTTP API — TSDB Admin APIs (Delete Series, Clean Tombstones)," *Prometheus documentation*. [Online]. Available: https://prometheus.io/docs/prometheus/latest/querying/api/#tsdb-admin-apis |
| [10] | Prometheus Authors, "Prometheus Pushgateway — DELETE method," *GitHub README*. [Online]. Available: https://github.com/prometheus/pushgateway/blob/master/README.md |

## Revision history

| Version | Date | Change |
|---|---|---|
| 0.0.1 – 0.0.2 | 2026‑10‑27 | Release 1.6.4 / 1.7.0 set‑up guide (see the change log in `README.md`) |
| 0.1.0 | 2026‑12‑07 | Hand-off checklist (section 0); one name table for the admin tool, the monitor, the exporter and Grafana; exporter 0.3.0 `ab_meter_info`; builder 0.1.0 named rows by default; data source `AB_DATA_SOURCE` (web pinned in the templates, TCP 2222 for csp); shipped JSON is the repeat layout; all five meters in every template; checks and troubleshooting rows |
| 0.0.3 | 2026‑11‑28 | Dashboard JSON is now the per‑ip build (repo `e622f0f`); site meter table; builder skips non‑answering meters; exporter `--ips` must list every meter; Prometheus checklist; 127.0.0.x clean‑up; refs [9], [10] |
