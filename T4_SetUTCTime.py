# -*- coding: utf-8 -*-
"""
=============================================================================
# %% Header Info
Created on 2026-12-04
@author: William W. Wallace (NRAO/GBO)

# %%% Revisions (External.Internal.Working)
# %%%% 0.0.1: Set T4 LAN-module date/time to UTC from this computer's clock
Date: 2026-12-04
    Sends SETDATE=YYYY/MM/DD; then SETTIME=HH:MM:SS; [1, Table 1 cmds 4-5,
    Sec. 1.1.3] using UTC, so the module matches what an NTP sync would
    write [1, Sec. 6.3] and what the workbench assumes (UTC records).
    SETTIME is sent on a whole UTC second; the error is the UDP latency
    (~ms) plus the PC clock error.

# %%%% 0.0.2: SETTIME no-answer handled; clock read-back
Date: 2026-12-04
    First field run: SETDATE answered, SETTIME timed out at 2 s.
    Now waits 5 s, prints unexpected datagrams, warns instead of
    crashing, and reads the newest monitoring record time stamp over
    FTP for comparison with the PC UTC time.

# %%%% 0.0.3: Read-back wait 65 s (module records every 60 s, per its
    web page "MONITORING RECORD ON 60 sec"). Date: 2026-12-04

# %%%% 0.0.4: Sends HTML=1; after SETTIME so the module web page resumes
    updating and shows the new time [1, Table 1 cmd 1, Sec. 1.1.3].
    Date: 2026-12-04

# %%%%% Notes
    - Accuracy depends on the PC clock. Before running, check it is
      synchronised, e.g. Windows:  w32tm /query /status
      or Linux:  timedatectl / chronyc tracking
      MAX_PC_OFFSET_S lets you abort if you measured a large offset.
    - Clock is lost on power loss, kept through REBOOT [1, Sec. 1.1.3].
    - A working SRVNTP sync will later overwrite this with the same UTC
      time, so the two do not conflict.
    - Midnight guard is applied at UTC midnight (00:00 Z = 19:00 EST).
    - Run where nothing else holds local UDP 14000 (workbench T4 tab).
    Run from Spyder or:  python T4_SetUTCTime.py [maser_address]

    [1] T4Science SA, T4S-Monitoring Network Software User Manual,
        T4S-MAN-0015, ver. 1.17, Jul. 19, 2022.
=============================================================================
"""
# %% Imports
import datetime
import sys
import time

import T4_common as t4

# %% Settings
MIDNIGHT_GUARD_S = 5.0    # do not straddle UTC midnight


# %% Helpers
def utc_now():
    """Timezone-aware UTC time from this computer's clock."""
    return datetime.datetime.now(datetime.timezone.utc)


def wait_for_next_utc_second():
    """Sleep to the next whole UTC second; return that time."""
    now = utc_now()
    time.sleep(1.0 - now.microsecond / 1e6)
    return utc_now().replace(microsecond=0)


def seconds_to_utc_midnight(now):
    next_midnight = (now + datetime.timedelta(days=1)).replace(
        hour=0, minute=0, second=0, microsecond=0)
    return (next_midnight - now).total_seconds()


def read_back_clock():
    """Compare the newest monitoring record stamp with the PC UTC time.

    Records are written periodically, so allow for the record interval:
    wait for a record logged after the SETTIME command before judging.
    """
    print("Waiting 65 s for a new monitoring record (records every 60 s)...")
    time.sleep(65.0)
    try:
        file_name, stamp = t4.read_module_clock()
    except Exception as err:                 # read-back is advisory only
        print(f"Read-back skipped: {err}")
        print("Check the time on the module web page instead.")
        return
    record_time = datetime.datetime.strptime(stamp, "%d/%m/%y %H:%M:%S")
    pc_time = utc_now().replace(tzinfo=None, microsecond=0)
    age_s = (pc_time - record_time).total_seconds()
    print(f"Newest record ({file_name}): {stamp}")
    print(f"PC UTC now              : {pc_time:%d/%m/%y %H:%M:%S}")
    print(f"PC minus record = {age_s:+.0f} s "
          "(small positive = record age; hours = clock not set)")


# %% Main
def main():
    if len(sys.argv) > 1:
        t4.SERVER_ADDRESS = sys.argv[1]
    now_utc = utc_now()
    now_local = now_utc.astimezone()
    print(f"Maser LAN module : {t4.SERVER_ADDRESS}:{t4.SERVER_PORT}")
    print(f"PC local time    : {now_local:%Y/%m/%d %H:%M:%S} "
          f"{now_local.tzname()} (UTC{now_local:%z})")
    print(f"PC UTC time      : {now_utc:%Y/%m/%d %H:%M:%S} Z  "
          f"-- this UTC time will be written")
    if not t4.confirm("SETUTC"):
        print("Cancelled; nothing sent.")
        return 1

    remaining_s = seconds_to_utc_midnight(utc_now())
    if remaining_s < MIDNIGHT_GUARD_S:
        time.sleep(remaining_s + 1.0)

    date_cmd = f"SETDATE={utc_now():%Y/%m/%d};\r\n"
    t4.send_set_command(date_cmd)

    set_time = wait_for_next_utc_second()
    time_cmd = f"SETTIME={set_time:%H:%M:%S};\r\n"
    t4.send_set_command(time_cmd)
    t4.send_set_command("HTML=1;\r\n")    # resume web-page updates
    read_back_clock()
    return 0


if __name__ == "__main__":
    sys.exit(main())
