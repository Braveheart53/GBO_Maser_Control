# -*- coding: utf-8 -*-
"""
=============================================================================
# %% Header Info
Created on 2026-12-04
@author: William W. Wallace (NRAO/GBO)

# %%% Revisions (External.Internal.Working)
# %%%% 0.0.1: Set T4 LAN-module date/time to this computer's LOCAL time
Date: 2026-12-04
    Sends SETDATE=YYYY/MM/DD; then SETTIME=HH:MM:SS; [1, Table 1 cmds 4-5,
    Sec. 1.1.3]. Local time (not UTC) by design. SETTIME is sent on a
    whole-second boundary so the error is the UDP latency (~ms) plus the
    PC clock error.

# %%%% 0.0.2: SETTIME no-answer handled; clock read-back
Date: 2026-12-04
    First field run: SETDATE answered, SETTIME timed out at 2 s.
    Now waits 5 s, prints unexpected datagrams, warns instead of
    crashing, and reads the newest monitoring record time stamp over
    FTP for comparison with the PC local time.

# %%%%% Notes
    - The clock is NOT kept through power loss; it is kept through REBOOT
      [1, Sec. 1.1.3]. Re-run after any power cycle.
    - If SRVNTP is set and reachable, the daily NTP sync may overwrite
      this setting [1, Sec. 6.3].
    - Midnight guard: if the date would roll over between the two
      commands, the script waits until after midnight.
    - Run where nothing else holds local UDP 14000 (workbench T4 tab).
    Run from Spyder or:  python T4_SetLocalTime.py [maser_address]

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
MIDNIGHT_GUARD_S = 5.0    # do not straddle local midnight


# %% Helpers
def local_now():
    """Timezone-aware local time of this computer."""
    return datetime.datetime.now().astimezone()


def wait_for_next_second():
    """Sleep to the next whole local second; return that time."""
    now = local_now()
    time.sleep(1.0 - now.microsecond / 1e6)
    return local_now().replace(microsecond=0)


def read_back_clock():
    """Compare the newest monitoring record stamp with the PC local time.

    Records are written periodically, so allow for the record interval:
    wait for a record logged after the SETTIME command before judging.
    """
    print("Waiting 20 s for a new monitoring record...")
    time.sleep(20.0)
    try:
        file_name, stamp = t4.read_module_clock()
    except Exception as err:                 # read-back is advisory only
        print(f"Read-back skipped: {err}")
        print("Check the time on the module web page instead.")
        return
    record_time = datetime.datetime.strptime(stamp, "%d/%m/%y %H:%M:%S")
    pc_time = local_now().replace(tzinfo=None, microsecond=0)
    age_s = (pc_time - record_time).total_seconds()
    print(f"Newest record ({file_name}): {stamp}")
    print(f"PC local now              : {pc_time:%d/%m/%y %H:%M:%S}")
    print(f"PC minus record = {age_s:+.0f} s "
          "(small positive = record age; hours = clock not set)")


# %% Main
def main():
    if len(sys.argv) > 1:
        t4.SERVER_ADDRESS = sys.argv[1]
    now = local_now()
    print(f"Maser LAN module : {t4.SERVER_ADDRESS}:{t4.SERVER_PORT}")
    print(f"PC local time    : {now:%Y/%m/%d %H:%M:%S} {now.tzname()} "
          f"(UTC{now:%z})  -- this LOCAL time will be written")
    if not t4.confirm("SETTIME"):
        print("Cancelled; nothing sent.")
        return 1

    # Midnight guard
    seconds_to_midnight = (24 * 3600 - (now.hour * 3600 + now.minute * 60
                                        + now.second + now.microsecond / 1e6))
    if seconds_to_midnight < MIDNIGHT_GUARD_S:
        time.sleep(seconds_to_midnight + 1.0)

    date_cmd = f"SETDATE={local_now():%Y/%m/%d};\r\n"
    t4.send_set_command(date_cmd)

    set_time = wait_for_next_second()
    time_cmd = f"SETTIME={set_time:%H:%M:%S};\r\n"
    t4.send_set_command(time_cmd)
    read_back_clock()
    return 0


if __name__ == "__main__":
    sys.exit(main())
