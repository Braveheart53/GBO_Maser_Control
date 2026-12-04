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
    print("Sent", date_cmd.strip(), "->", t4.exchange(date_cmd))

    set_time = wait_for_next_utc_second()
    time_cmd = f"SETTIME={set_time:%H:%M:%S};\r\n"
    print("Sent", time_cmd.strip(), "->", t4.exchange(time_cmd))
    print("Done. Check the module web page: it should read UTC.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
