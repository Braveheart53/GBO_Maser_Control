@echo off
rem ============================================================================
rem  clocksync_task.bat - AB Power Meter Admin 0.3.0 clock sync for Task Scheduler
rem  W. W. Wallace, NRAO/GBO, 2026-12-04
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
rem  Edit PY and APP below.  Output is appended to clocksync_task.log.
rem ============================================================================
set "PY=%USERPROFILE%\miniforge3\envs\ab_admin\python.exe"
set "APP=%~dp0.."
cd /d "%APP%"
"%PY%" ab_admin_cli.py --tier 1 clocksync --ips site --threshold 2 --clock local --execute --unattended >> "%~dp0clocksync_task.log" 2>&1
exit /b %ERRORLEVEL%
