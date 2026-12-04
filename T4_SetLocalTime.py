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
    print("Sent", date_cmd.strip(), "->", t4.exchange(date_cmd))

    set_time = wait_for_next_second()
    time_cmd = f"SETTIME={set_time:%H:%M:%S};\r\n"
    print("Sent", time_cmd.strip(), "->", t4.exchange(time_cmd))
    print("Done. Check the module web page/monitoring record time stamp.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
