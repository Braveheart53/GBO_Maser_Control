#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 William W. Wallace <wwallace@nrao.edu>
# %% ===========================================================================
#    MODULE HEADER
# =============================================================================
"""Named meter commands (N13 command table, N22 log selection) and log reading.

===============================================================================
 Title          : AB Power Meter Admin - commands and logs
 Filename       : ab_admin/commands.py
 Version        : 0.4.0 (Semantic Versioning 2.0.0, MAJOR.MINOR.PATCH)
 Author         : William W. Wallace
 Company        : NRAO/GBO
 Email          : wwallace@nrao.edu   (alt: naval.antennas@gmail.com)
 Created        : 2026-12-03
 Modified       : 2026-12-07
 Language       : Python 3.7 - 3.12 (standard library only)
 Requires       : ab_admin.client, .schema_pm2, .safety
 Licence        : GPL-3.0-or-later (GNU General Public License v3.0 or later)
 Status         : Internal draft - verified against tests/ab_csp_emulator.py
===============================================================================

DESCRIPTION
-----------
The N13 Command Data Table (Tables B.5-B.7) is a write-only block: a command
is "executed" by writing the block with the right bit set in Command Word 1
or 2 plus the command's data elements and the unit password.  One command
per write keeps every action separately confirmed and audited.

    name                     word.bit   data elements          tier
    ---------------------------------------------------------------------
    clear_snapshot_log       1.b0       -                      1
    clear_minmax_log         1.b1       -                      1
    restore_factory_defaults 1.b2       -                      3  (!)
    clear_osc_hold_1 / _2    1.b3/b13   -                      1
    trigger_osc_1 / _2       1.b4/b14   -                      1
    force_self_test          1.b5       -                      2
    clear_status_counter_N   1.b6-b9    -                      2
    clear_battery_timer      1.b10      -                      2
    sync_demand              1.b12      -                      1
    harmonic_channel         2.b0       el. 3 channel 1-7      1
    oscillograph_channel     2.b1       el. 4 channel 1-17     1
    set_kwh / set_kvarh      2.b2/b3    el. 5-6 / 7-8          3  (!)
    set_time                 2.b5       el. 11-14              1
    relay_1 / relay_2        2.b6/b7    el. 15 / 16            3  (!)
    select_setpoint          2.b8       el. 17 (1-20)          1

The N22 Log Selection block (Table B.21, no password) chooses which log
record subsequent reads of N18 / N21 / F19 / F20 return; :func:`read_log`
selects and then reads the records one by one.

REVISION HISTORY
----------------
0.0.1  2026-12-03  First internal draft.
0.0.2  2026-12-03  Verified on Python 3.7.12 (header only; code unchanged).
0.4.0  2026-12-07  Min/Max selection clamped to parameter 84 (first 80 + 10 records was
                   rejected by the meter: N30 block size 9 = N22, parameter 2); read_harmonics().
0.4.1  2026-12-07  read_log reads only the records the meter was asked for (the clamped
                   count) and stops at an empty record: Min/Max 80 + 10 showed a 6th,
                   all-zero row (real meter, 2026-12-07).
===============================================================================
"""

# %% ===========================================================================
#    IMPORTS
# =============================================================================
from __future__ import annotations

import datetime
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence, Tuple

from . import safety
from .client import MeterAdminClient, TableReading
from .schema_pm2 import LOG_ID

__version__ = "0.4.1"


# %% ===========================================================================
#    COMMAND CATALOGUE
# =============================================================================
@dataclass(frozen=True)
class CommandSpec:
    """One named command.

    Attributes
    ----------
    word : int          command word (1 or 2) carrying the trigger bit
    bit : int           bit number in that word
    tier : int          safety tier
    data_field : str    N13 field key that carries the argument ('' = none)
    help : str          one-line description
    """

    word: int
    bit: int
    tier: int
    data_field: str
    help: str


COMMANDS: Dict[str, CommandSpec] = {
    "clear_snapshot_log": CommandSpec(1, 0, 1, "", "Clear the snapshot log"),
    "clear_minmax_log": CommandSpec(1, 1, 1, "", "Clear the Min/Max log (resets all minima/maxima)"),
    "restore_factory_defaults": CommandSpec(1, 2, 3, "", "RESTORE FACTORY DEFAULT CONFIGURATION "
                                            "(PT/CT, voltage mode, demand ... all lost)"),
    "clear_osc_hold_1": CommandSpec(1, 3, 1, "", "Release oscillograph capture #1 (1403-MM)"),
    "trigger_osc_1": CommandSpec(1, 4, 1, "", "Initiate oscillograph capture #1 (1403-MM)"),
    "force_self_test": CommandSpec(1, 5, 2, "", "Force a master-module self test"),
    "clear_status_counter_1": CommandSpec(1, 6, 2, "", "Clear status-input counter 1"),
    "clear_status_counter_2": CommandSpec(1, 7, 2, "", "Clear status-input counter 2"),
    "clear_status_counter_3": CommandSpec(1, 8, 2, "", "Clear status-input counter 3"),
    "clear_status_counter_4": CommandSpec(1, 9, 2, "", "Clear status-input counter 4"),
    "clear_battery_timer": CommandSpec(1, 10, 2, "", "Clear the battery-usage timer (after a battery change)"),
    "sync_demand": CommandSpec(1, 12, 1, "", "Synchronise the demand interval"),
    "clear_osc_hold_2": CommandSpec(1, 13, 1, "", "Release oscillograph capture #2 (FRN >= 3.00)"),
    "trigger_osc_2": CommandSpec(1, 14, 1, "", "Initiate oscillograph capture #2 (FRN >= 3.00)"),
    "harmonic_channel": CommandSpec(2, 0, 1, "harmonic_analysis_channel",
                                    "Select the harmonic-analysis channel read by F23-F28 (1-7)"),
    "oscillograph_channel": CommandSpec(2, 1, 1, "oscillograph_channel_request",
                                        "Select the oscillograph channel read by N29 (1-17)"),
    "set_kwh": CommandSpec(2, 2, 3, "w_hour_data_for_set_command", "SET the kWh counter (revenue data!)"),
    "set_kvarh": CommandSpec(2, 3, 3, "var_hour_data_for_set_command", "SET the kVARh counter"),
    "set_time": CommandSpec(2, 5, 1, "time_for_set_command", "Set the meter clock (default: this PC's local time)"),
    "relay_1": CommandSpec(2, 6, 3, "force_specifics_relay_1", "FORCE relay 1 (1 energize, 2 de-energize, 4 remove)"),
    "relay_2": CommandSpec(2, 7, 3, "force_specifics_relay_2", "FORCE relay 2 (1 energize, 2 de-energize, 4 remove)"),
    "select_setpoint": CommandSpec(2, 8, 1, "setpoint_number", "Select the setpoint (1-20) returned by N31 reads"),
}


def plan_command(client: MeterAdminClient, name: str, argument: Any = None) -> safety.WritePlan:
    """Plan one N13 command (dry run).

    Parameters
    ----------
    client : MeterAdminClient
    name : str          key of COMMANDS
    argument : any      the command's data (channel, kWh value, datetime, relay action ...);
                        set_time defaults to the local clock of this PC.
    """
    try:
        spec = COMMANDS[name]
    except KeyError:
        raise ValueError("unknown command '{0}'; valid: {1}".format(name, ", ".join(COMMANDS))) from None
    word_key = "command_word_1" if spec.word == 1 else "command_word_2"
    changes: Dict[str, Any] = {word_key: 1 << spec.bit}
    if spec.data_field:
        if argument is None:
            if name == "set_time":
                argument = datetime.datetime.now().replace(microsecond=0)
            else:
                raise ValueError("command '{0}' needs an argument".format(name))
        changes[spec.data_field] = argument
    plan = client.plan_block("N13", changes, spec.help)
    plan.tier = spec.tier            # the command's tier, not the bit-field's generic tier
    for change in plan.changes:
        change.tier = spec.tier
    return plan


def plan_log_selection(client: MeterAdminClient, log_id: int, max_sets: int = 1, forward: bool = True,
                       first_minmax_parameter: int = 1, snapshot_offset: int = 0) -> safety.WritePlan:
    """Plan an N22 log selection (tier 1, no password)."""
    if log_id not in LOG_ID:
        raise ValueError("log id must be one of {0}".format(LOG_ID))
    if log_id == 24:                                   # 0.4.0: Min/Max range must stay inside 1 ... 84
        from .schema_pm2 import MINMAX_PARAMETERS
        last = max(MINMAX_PARAMETERS)
        if not 1 <= int(first_minmax_parameter) <= last:
            raise ValueError("Min/Max first parameter must be 1 ... {0}".format(last))
        max_sets = min(int(max_sets), last - int(first_minmax_parameter) + 1)
    changes = {"selected_log": log_id, "maximum_number_of_data_sets": max_sets,
               "chronology_of_returned_data": 1 if forward else 0,
               "first_min_max_parameter": first_minmax_parameter}
    if snapshot_offset:
        changes["snapshot_starting_record_offset"] = snapshot_offset
    return client.plan_block("N22", changes, "select {0}".format(LOG_ID[log_id]))


#: Log id -> table whose successive reads return the records.
LOG_TABLE: Dict[int, str] = {23: "N18", 24: "N21", 54: "F19", 59: "F20"}


def read_log(client: MeterAdminClient, policy: safety.SafetyPolicy, log_id: int, count: int = 10,
             forward: bool = True, first_minmax_parameter: int = 1) -> Tuple[safety.WriteResult, List[TableReading]]:
    """Select a log with N22 (tier 1 write) and read ``count`` records.

    Each read of the log table returns the next record (manual Table B.12
    note / Rockwell sample ladder); reading stops early when the meter's
    "being returned" counter stops advancing.
    """
    plan = plan_log_selection(client, log_id, count, forward, first_minmax_parameter)
    result = client.execute(plan, policy)
    records: List[TableReading] = []
    if not result.ok:
        return result, records
    table = LOG_TABLE[log_id]
    # 0.4.1: read only as many records as the selection asked for (the plan may have
    # clamped ``count``, e.g. Min/Max 80 + 10 -> 5); one more read returns an empty record.
    # (computed, not taken from the plan: an unchanged N22 field has no plan entry)
    wanted = int(count)
    if log_id == 24:
        from .schema_pm2 import MINMAX_PARAMETERS
        wanted = min(wanted, max(MINMAX_PARAMETERS) - int(first_minmax_parameter) + 1)
    last_counter: Optional[float] = None
    for _ in range(max(1, int(wanted))):
        reading = client.read_table(table)
        counter_key = next((k for k in reading.values if "being_returned" in k), None)
        counter = reading.values[counter_key].value if counter_key else None
        if counter is not None and counter == last_counter:
            break
        if records and counter is not None and not counter:   # counter 0 = no record left
            break
        last_counter = counter
        records.append(reading)
    return result, records


def read_harmonics(client: MeterAdminClient, policy: safety.SafetyPolicy, password: Any, channel: int,
                   tables: Sequence[str] = ("F23", "F24", "F25", "F26", "F27", "F28"),
                   settle_s: float = 1.5) -> Tuple[safety.WriteResult, Dict[str, TableReading]]:
    """0.4.0: select the harmonic-analysis channel (N13, tier 1, password) and read F23-F28.

    The harmonic tables show zeros / channel 0 until a channel is selected
    (seen 2026-12-04).  ``settle_s`` gives the meter one analysis update.
    """
    import time as _time
    plan = plan_command(client, "harmonic_channel", channel)
    result = client.execute(plan, policy, password)
    out: Dict[str, TableReading] = {}
    if not result.ok:
        return result, out
    _time.sleep(settle_s)
    for key in tables:
        out[key] = client.read_table(key)
    return result, out


def command_help() -> List[Tuple[str, str, str]]:
    """(name, tier, help) rows for the CLI / GUI."""
    from .schema_pm2 import TIER_NAMES
    return [(name, TIER_NAMES[spec.tier], spec.help) for name, spec in COMMANDS.items()]


# %% ===========================================================================
#    SELF TEST (Spyder: run this cell; offline)
# =============================================================================
if __name__ == "__main__":
    for row in command_help():
        print("{0:<26} {1:<18} {2}".format(*row))
    print("commands.py", __version__, "-", len(COMMANDS), "commands")
