#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 William W. Wallace <wwallace@nrao.edu>
# %% ===========================================================================
#    MODULE HEADER
# =============================================================================
"""Pop-up help texts of the admin GUI (tool tips + What's This).

===============================================================================
 Title          : AB Power Meter Admin - GUI help texts
 Filename       : ab_admin/gui_help.py
 Version        : 0.7.0 (Semantic Versioning 2.0.0, MAJOR.MINOR.PATCH)
 Author         : William W. Wallace
 Company        : NRAO/GBO
 Created        : 2026-12-07
 Modified       : 2026-12-07
 Language       : Python 3.7 - 3.13 (no Qt import; the GUI applies the texts)
 Licence        : GPL-3.0-or-later
 Status         : Internal draft
===============================================================================

DESCRIPTION
-----------
Every text says WHAT the control is, what it is FOR and HOW to use it.
ab_admin_gui.py applies them with setToolTip() and setWhatsThis(); the same
texts appear in Help > What's This (Shift+F1).  Keeping them here keeps the
GUI code short and lets the texts be reviewed in one place.

REVISION HISTORY
----------------
0.6.0  2026-12-07  First version (user request: pop-up descriptions everywhere).
0.7.0  2026-12-07  'Read settings' text: it now sets the channel tick boxes.
===============================================================================
"""
from __future__ import annotations

from typing import Dict

__version__ = "0.7.0"

#: Help of the widgets that are attributes of AdminWindow.
WIDGETS: Dict[str, str] = {
    # --- left panel -----------------------------------------------------------------
    "ip_combo": "Meter IP: the meter used by the Tables, Commands, Logs and Diagnostics tabs and by the "
                "Probe. Pick a site meter ('IP  name') or type any address (e.g. an emulator). The Meters "
                "and Waveform tabs have their own meter lists.",
    "port_spin": "CSP port: TCP port of the data-table protocol (CSPv4, 'AB Ethernet'). 2222 on every "
                 "1403-NENET card; change only for a test emulator or a port forward.",
    "base_combo": "Element base: how the card numbers data-table elements.\n"
                  "auto (recommended) = the value measured for this meter by the Probe (saved in "
                  "meters.json), else 0. The site cards count offsets from 1 = element base 0.\n"
                  "Every write measures it again first, so a wrong choice here can never shift a write.",
    "bytes_spin": "Max bytes / reply: largest read reply requested (8 ... 236 bytes). 236 reads every "
                  "monitored table in one request (fastest). Lower it only to test a card.",
    "timeout_spin": "Timeout: seconds to wait for a meter reply before the request counts as failed.",
    "tier_combo": "Access level for THIS session (hover the entries):\n"
                  "read only - nothing can be written;\n"
                  "T1 operational - clock, logs, min/max clear, waveform and harmonic commands;\n"
                  "T2 configuration - demand, snapshot, setpoints without relays;\n"
                  "T3 CRITICAL - PT/CT, wiring mode, IP address, relays, resets (needs "
                  "AB_ADMIN_ALLOW_CRITICAL=1).\nEvery change is logged to the audit log.",
    "tier_label": "What the chosen access level allows.",
    "pw_per_meter": "Different password per meter.\nOff (default): one unit password for every meter of an "
                    "operation (from AB_ADMIN_PASSWORD or asked once).\nOn: asked once per meter (or taken "
                    "from AB_ADMIN_PASSWORD_10_16_130_51 style variables). Passwords are never stored.",
    "btn_probe": "Probe meter (read only): opens the TCP ports, checks the CSP session (echo), MEASURES the "
                 "element base (2-element read at N30 offset 5) and saves it, and shows firmware, card type, "
                 "device ID and the last block-write error. Run it once per meter.",
    "btn_disconnect": "Disconnect: close the CSP session of the meter on the left (it reopens by itself on "
                      "the next read).",
    "tabs": "Meters: inventory and clocks of many meters.  Waveform: oscillograph captures.  Tables: read "
            "and edit one data table.  Commands: N13 commands.  Logs: event / min-max / snapshot logs.  "
            "Diagnostics: probe output.  Audit: every action of this tool.",
    "console": "Console: what the tool did (blue), warnings (orange) and errors (red) of this session. The "
               "permanent record is the audit log (Audit tab).",
    # --- Tables tab -------------------------------------------------------------------
    "table_list": "Data tables of the meter (Pub. 1403-IN005A App. B). N = integer file, F = floating-point "
                  "file. 'write only' tables are commands - use the Commands / Logs tabs. Select one, then "
                  "press Read. Hover an entry for its manual reference.",
    "btn_read": "Read: read the selected table from the meter on the left (read only) and show every "
                "parameter with its value, unit and write tier.",
    "auto_check": "Auto-refresh: read the selected table again every N seconds (read only). Useful for "
                  "watching live values; turn it off before editing new values.",
    "auto_spin": "Auto-refresh period in seconds (2 ... 3600).",
    "harm_combo": "Harmonic channel: the voltage or current whose harmonics F23-F28 report (L1 voltage, L1 "
                  "current, ... L4 current).",
    "harm_btn": "Select channel + read F23-F28 (T1): sends the N13 'harmonic channel' command (unit "
                "password), waits one analysis update and reads the six harmonic tables. Without it the "
                "harmonic tables read zeros and channel 'unknown (0)'.",
    "btn_backup": "Backup table: save the selected configuration table (N11, N12, N31) to a JSON file in "
                  "the state folder; every write also makes one automatically.",
    "btn_plan": "Plan changes: build a write plan from the 'New value' column (nothing is sent). A dialog "
                "then shows old -> new values and the tier; type the IP (and password) to execute.",
    "table_widget": "Parameters of the selected table. Columns: Param (manual number), Name, Value (as "
                    "decoded), Unit, Write tier (access needed to change it), New value (type here to "
                    "plan a change - editable only when your access level allows it). Drag the column "
                    "borders to resize.",
    "table_note": "Manual reference, file number and element count of the selected table, and its notes.",
    # --- Commands tab -----------------------------------------------------------------
    "cmd_table": "N13 commands (write only). Select a row, enter the argument if one is needed and press "
                 "'Plan + execute'. Colour = tier (blue T1, orange T2, red T3).",
    "cmd_arg": "Argument of the selected command: e.g. 'L2 Voltage' for harmonic_channel, an ISO time "
               "'2026-12-07 14:30:00' for set_time (empty = this PC's clock), 1-20 for select_setpoint.",
    "btn_cmd": "Plan + execute command: shows the command plan; type the IP and the password to send it.",
    # --- Logs tab -----------------------------------------------------------------------
    "log_kind": "Log to read: Event log (power-up, setpoint and configuration events), Min/Max log "
                "(minimum / maximum of 84 parameters with time stamps), Snapshot V/I and power logs.",
    "log_count": "Records: how many records to return (Min/Max: limited to parameter 84, e.g. first 80 -> "
                 "at most 5).",
    "log_param": "Min/Max first parameter: first of the Min/Max parameters to return (1 = L1 current ... "
                 "84 = L4 current K-factor). Used only for the Min/Max log.",
    "log_reverse": "Newest first: return the records in reverse order (newest first). Off = oldest first.",
    "btn_logs": "Read log (tier 1): writes the N22 log selection (no password), then reads the records "
                "one by one. Needs access level T1.",
    "log_table": "Records of the log, one row per record; hover a column header for its meaning. Drag the "
                 "column borders to resize.",
    # --- Diagnostics / audit -------------------------------------------------------------
    "diag_text": "Output of the Probe: ports, CSP session, element base measurement, firmware and the "
                 "N30 diagnostic words (block write error: size id = the table that was refused).",
    "audit_text": "Audit log (state folder audit.jsonl): one JSON line per action - probes, plans, writes "
                  "(accepted, rejected, failed), tier changes, clock syncs, waveforms. Passwords are never "
                  "logged.",
    # --- Meters tab ------------------------------------------------------------------------
    "meters_edit": "Meters: the IPs used by 'Read inventory' and the clock buttons, comma-separated. Meters "
                   "not yet connected are listed as 'not connected'.",
    "sync_threshold": "Clock sync threshold: meters whose clock is within +- this many seconds of this PC "
                      "are left alone (no write). Default 2 s.",
    "sync_clock": "Time written by 'Sync clocks now': local (this PC's local time, default) or utc.",
    "meters_table": "Inventory of the listed meters (read only). Hover a column header for its meaning "
                    "and a 'Status' cell for why a meter is 'partial'. Saved to meters.json.",
    # --- Waveform tab ------------------------------------------------------------------------
    "wave_this_box": "IP on the left: also capture the meter typed in the left panel (e.g. a test emulator "
                     "that is not one of the site meters).",
    "wave_capture_combo": "Capture #: oscillograph capture buffer 1 or 2 (2 exists only with the "
                          "2-capture oscillograph types 2, 4, 6). Type 0 (site meters) uses #1.",
    "wave_now_btn": "Capture now: one capture of every ticked meter (in parallel) and channel. Sends N13 "
                    "commands (T1, password): trigger, one channel select per channel, release. Plots live "
                    "and appends to the recording file.",
    "wave_every": "Schedule interval in minutes between captures.",
    "wave_count": "Number of scheduled captures.",
    "wave_sched_btn": "Start schedule: 'count' captures, one every 'every' minutes, first one now. Stop / "
                      "Abort ends it.",
    "wave_stop_btn": "Stop / Abort: stops the schedule; a capture in progress releases the meter's hold "
                     "at once.",
    "wave_out": "Record to: the .vszh5 recording file (Veusz HDF5). New captures are APPENDED (c001, c002 "
                "...); open it in Veusz. Each capture stores V/A data, raw counts and three time axes.",
    "wave_status": "Status of the waveform recorder: settings read, block progress, result.",
}

#: Help of anonymous labels and buttons, matched by their text.
TEXTS: Dict[str, str] = {
    "Argument:": WIDGETS["cmd_arg"],
    "records:": WIDGETS["log_count"],
    "Min/Max first parameter:": WIDGETS["log_param"],
    "Meters:": "Meters to use (tick or type the addresses).",
    "Channels:": "Channels to record: V1 I1 V2 I2 V3 I3 I4. Type 0 meters (site) record only the two "
                 "quantities set in N11 for Ch-A / Ch-B (V1 and I1); the others need oscillograph type >= 1.",
    "Capture #": WIDGETS["wave_capture_combo"],
    "every": WIDGETS["wave_every"],
    "count": WIDGETS["wave_count"],
    "Record to:": WIDGETS["wave_out"],
    "Clock sync: threshold": WIDGETS["sync_threshold"],
    "Read inventory (read only)": "Read inventory (read only): for every listed meter - MAC, PT/CT ratios, "
                                  "oscillograph type, firmware, device ID, meter clock and skew, wiring "
                                  "check. Saved to meters.json (registry).",
    "Check clocks (read only)": "Check clocks: measure every listed meter's clock against this PC "
                                "(network delay cancelled); nothing is written.",
    "Sync clocks now (T1)": "Sync clocks now (T1): set the meters whose clock is off by more than the "
                            "threshold to this PC's time (needs T1 and the password). Meters switched off "
                            "with 'meter-settings --clock-sync off' (e.g. .54) are never written; the "
                            "result shows a suggested clock trim.",
    "Read settings (read only)": "Read settings: oscillograph type, recorded channels and sample rate "
                                 "of the ticked meters (read only). The channel tick boxes are then set "
                                 "to exactly what those meters record (e.g. Ch-A = V3, Ch-B = I3 ticks "
                                 "V3 and I3). To record other quantities, change N11 parameters 1.28 / "
                                 "1.29 first (Tables tab, tier 2). Optional - every capture reads them again.",
    "Browse ...": "Browse: choose the file.",
    "Refresh audit log": "Refresh: show the newest 500 audit records.",
    "Probe meter (read only)": WIDGETS["btn_probe"],
    "IP:": WIDGETS["ip_combo"],
    "CSP port:": WIDGETS["port_spin"],
    "Element base:": WIDGETS["base_combo"],
    "Max bytes/reply:": WIDGETS["bytes_spin"],
    "Timeout [s]:": WIDGETS["timeout_spin"],
}
TEXTS_STARTING: Dict[str, str] = {
    "MAC from the meter's web index page": "Where the inventory values come from: MAC from the web index "
                                           "page (or the registry), PT/CT ratios from the exact page-0 "
                                           "floats, wiring verdict per 1403-IN001A Fig. 4.3.",
}

#: Column help of the Tables tab.
TABLE_COLUMNS: Dict[str, str] = {
    "Param": "Param: parameter number of the manual table (e.g. 4.3 = table 4, parameter 3).",
    "Name": "Name: parameter name from Pub. 1403-IN005A App. B; hover a name for its elements and notes.",
    "Value": "Value: as read and decoded (floats, mantissa x 10^exponent, energy counters, enumerations "
             "and bit names, time stamps).",
    "Unit": "Unit: engineering unit of the value (primary side for V, A, W ...).",
    "Write tier": "Write tier: access level needed to change this parameter (empty = read only).",
    "New value": "New value: type a new value to plan a change (enum fields accept the text or the "
                 "number); only fields your access level allows are editable. Then press 'Plan changes'.",
}

#: Column help of the Meters tab.
METER_COLUMNS: Dict[str, str] = {
    "IP": "IP: address and name of the meter.",
    "Status": "Status: ok = every source answered; partial = the data tables were read but a web source "
              "failed (usually the slow index page with the MAC); not connected = no answer at all.",
    "MAC": "MAC: Ethernet address from the meter's web index page (or the last one known in meters.json). "
           "A changed MAC is flagged - a swapped card or address.",
    "PT ratio": "PT ratio: voltage transformer primary / secondary (from the exact page-0 floats, e.g. "
                "2400 / 120 = 20).",
    "CT ratio": "CT ratio: current transformer primary / secondary (e.g. 200 / 5 = 40).",
    "Oscillograph type": "Oscillograph type (N11): 0 = V2.10 compatible, two 12-cycle oscillograms Ch-A / "
                         "Ch-B; 1-6 = 7 channels at 10.8 / 5.4 / 2.7 kHz, one or two captures.",
    "FRN": "FRN: master-module firmware revision (304 = V3.04).",
    "Device ID": "Device ID: the meter's network device number (N30).",
    "Meter clock": "Meter clock: the meter's own date and time at the read (F14 time stamp).",
    "Clock skew": "Clock skew: meter clock minus this PC's clock (d h min); use 'Check clocks' for the "
                  "exact value in seconds.",
    "Wiring": "Wiring: plausibility of the CT / PT connections from F14 / F15 (quadrants, unbalance, "
              "single-CT inversion test). 'CHECK WIRING' = see the .51 wiring guide.",
}

#: Column help of the Commands tab.
COMMAND_COLUMNS: Dict[str, str] = {
    "Command": "Command: name used by the CLI ('cmd <name>') and here.",
    "Tier": "Tier: access level needed (T1 operational, T2 configuration, T3 CRITICAL).",
    "Description": "Description: what the command does on the meter.",
}

#: Access levels (tier combo entries).
TIERS: Dict[int, str] = {
    0: "Read only: nothing can be written (default).",
    1: "T1 operational: set clock, clear min/max, log selection, waveform and harmonic commands.",
    2: "T2 configuration: demand, snapshot and setpoints without relay actions.",
    3: "T3 CRITICAL: PT/CT ratios, wiring mode, IP settings, relays, resets. Needs the environment "
       "variable AB_ADMIN_ALLOW_CRITICAL=1.",
}

#: Element base entries.
BASES: Dict[str, str] = {
    "auto": "auto: the base measured for this meter by the Probe (meters.json), else 0 - recommended.",
    "0": "0: offset p = manual element p (site 1403-NENET cards, FRN 202).",
    "1": "1: offset 0 = manual element 1 (standard SLC numbering).",
}

#: Waveform channel tick boxes.
CHANNELS: Dict[str, str] = {
    "V1": "V1: phase 1 (L1-N) voltage, primary volts.", "I1": "I1: phase 1 current, primary amps.",
    "V2": "V2: phase 2 voltage (oscillograph type >= 1).", "I2": "I2: phase 2 current (type >= 1).",
    "V3": "V3: phase 3 voltage (type >= 1).", "I3": "I3: phase 3 current (type >= 1).",
    "I4": "I4: neutral current (type >= 1).",
}

#: Menu entries.
MENU: Dict[str, str] = {
    "Export table to &JSON ...": "Save the last table read (all values, units, raw words) as JSON.",
    "Export table to &CSV ...": "Save the last table read as CSV (param, name, value, unit, tier).",
    "Open &state folder (backups, audit)": "Open the state folder: meters.json, backups, audit.jsonl, "
                                           "clocksync.jsonl, write sessions.",
    "&Quit": "Close the tool (any running capture releases its hold first).",
    "&Safety tiers": "What each access level allows.",
    "&About": "Version, licence and references.",
}
