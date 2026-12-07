@echo off
rem ============================================================================
rem  clocksync_task.bat - AB Power Meter Admin clock sync for Task Scheduler
rem  Version 0.6.1 (2026-12-07; first 0.3.0 2026-12-04), W. W. Wallace, NRAO/GBO
rem
rem  Sets the clocks of the site meters that are more than 2 s off from THIS PC.
rem  This PC must itself follow NTP:   w32tm /query /status
rem
rem  The unit password is NOT in this file.  Run the task as a dedicated account
rem  and give that account (only) the variable, once, logged in as it:
rem        setx AB_ADMIN_PASSWORD ****
rem  Create the task (daily 03:17, as that account):
rem        schtasks /Create /TN "AB meter clock sync" /SC DAILY /ST 03:17 ^
rem                 /TR "\"C:\path\to\AB_Admin_Module\scheduling\clocksync_task.bat\"" ^
rem                 /RU <account> /RP *
rem  Edit PY, APP and IPS below.  Output is appended to clocksync_task.log.
rem
rem  0.6.1: IPS lists the meters to sync EXPLICITLY (2026-12-06 decision: .54 not
rem  yet).  Per-meter settings (clock_sync off, clock_trim_s) live in the state
rem  folder of the account that runs the task; AB_ADMIN_HOME below points that
rem  account at the same folder you use interactively, so a trim stored with
rem  "meter-settings" applies here too.
rem ============================================================================
set "PY=%USERPROFILE%\miniforge3\envs\ab_admin\python.exe"
set "APP=%~dp0.."
set "IPS=10.16.130.51"
rem  Shared state folder (meters.json with element base, clock trim, clock_sync):
if not defined AB_ADMIN_HOME set "AB_ADMIN_HOME=C:\Users\wwallace\.ab_admin"
cd /d "%APP%"
"%PY%" ab_admin_cli.py --tier 1 clocksync --ips %IPS% --threshold 2 --clock local --execute --unattended >> "%~dp0clocksync_task.log" 2>&1
exit /b %ERRORLEVEL%
