@echo off
rem =============================================================================
rem  ab_exporter_continuous.bat - the exporter in CONTINUOUS mode on Windows
rem  Version : 0.0.2   Created: 2026-10-27   Modified: 2026-12-07 (AB_DATA_SOURCE)   Author: W. W. Wallace
rem  Prometheus pulls http://<this PC>:9184/metrics (job ab_power_meter in
rem  monitoring\prometheus\prometheus.yml). Stop with Ctrl+C or Ctrl+Break.
rem  Writes no files. Edit PY, APP and IPS below.
rem =============================================================================
setlocal EnableExtensions
set "PY=C:\ABMeter\env\python.exe"
set "APP=C:\ABMeter"
set "IPS=10.16.130.50,10.16.130.51,10.16.130.52,10.16.130.53,10.16.130.54"
rem Data source: web = the web pages (as 1.7.x) until the shadow review is done;
rem then csp (read-only CSP, needs TCP 2222 to the meters). Monitor 1.8+ default: csp.
set "AB_DATA_SOURCE=web"
title AB meter Prometheus exporter (Ctrl+C to stop)
"%PY%" "%APP%\ab_prometheus_exporter.py" --ips %IPS% --interval 30 --port 9184
echo  Exporter exited with code %ERRORLEVEL%.
pause
