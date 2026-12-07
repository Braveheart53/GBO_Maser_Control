#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 William W. Wallace <wwallace@nrao.edu>
# %% ===========================================================================
#    MODULE HEADER
# =============================================================================
"""Offline test suite of the AB Power Meter Admin module (no real meter needed).

===============================================================================
 Title          : AB Power Meter Admin - offline tests
 Filename       : tests/run_admin_tests.py
 Version        : 0.3.1 (Semantic Versioning 2.0.0, MAJOR.MINOR.PATCH)
 Author         : William W. Wallace
 Company        : NRAO/GBO
 Email          : wwallace@nrao.edu   (alt: naval.antennas@gmail.com)
 Created        : 2026-12-03
 Modified       : 2026-12-03
 Language       : Python 3.7 - 3.12 (unittest, standard library only;
                  the web-compare test also needs requests, beautifulsoup4,
                  lxml and ../AB_Power_Meter_Monitor_1.7.0 - skipped if absent;
                  the GUI test needs PySide6 + Qt.py - skipped if absent)
 Licence        : GPL-3.0-or-later (GNU General Public License v3.0 or later)
 Status         : Internal draft
===============================================================================

USAGE
-----
    python tests/run_admin_tests.py            # all tests, verbose
    python tests/run_admin_tests.py -k write   # only tests whose name has "write"

Every test runs against tests/ab_csp_emulator.py on a free localhost port;
backups / audit / locks go to a temporary AB_ADMIN_HOME, never ~/.ab_admin.

REVISION HISTORY
----------------
0.0.1  2026-12-03  First version.
0.0.2  2026-12-03  Phase 0 tests: inventory, offsets (honoured and ignored), base tie,
                   bench, websnap; 37 tests pass on Python 3.7.12 and 3.13.
0.0.3  2026-12-03  Index-page MAC, 240-byte refusal on the emulator.
0.1.0  2026-12-04  Sessions (set_time utc/local, set + undo, unreachable blocked), wiring.
0.2.0  2026-12-04  Waveform: type-0 12-cycle and type-1 captures, scaling, release, vszh5.
0.3.0  2026-12-04  Clock sync: in-sync not written, dry run, set + verify, UTC, unreachable, policy.
0.3.1  2026-12-04  Waveform capture lock (second recorder refused), tier checked first.
===============================================================================
"""

# %% ===========================================================================
#    IMPORTS
# =============================================================================
from __future__ import annotations

import datetime
import json
import math
import os
import sys
import tempfile
import time
import unittest

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

os.environ["AB_ADMIN_HOME"] = tempfile.mkdtemp(prefix="ab_admin_tests_")
os.environ.pop("AB_ADMIN_ALLOW_CRITICAL", None)
os.environ.pop("AB_ADMIN_PASSWORD", None)

from ab_admin import batch, clocksync, codec, commands, compare, diag, pccc, safety, waveform  # noqa: E402
from ab_admin.client import MeterAdminClient, read_meters  # noqa: E402
from ab_admin.schema_pm2 import TABLES, validate_schema  # noqa: E402
from ab_admin.transport_csp import CspTransport  # noqa: E402
import ab_csp_emulator as emu  # noqa: E402

__version__ = "0.3.1"


# %% ===========================================================================
#    FIXTURE
# =============================================================================
class EmulatorCase(unittest.TestCase):
    """Starts one emulator per test class; each test gets a fresh client."""

    element_base = 0          # 0.4.0: real site card (offsets from 1, offset 0 clamped)
    emu_max_bytes = 236

    @classmethod
    def setUpClass(cls) -> None:
        cls.model = emu.MeterModel("127.0.0.1", password=1234)
        cls.server, cls.web = emu.start_emulator(port=0, http_port=0, element_base=cls.element_base,
                                                 max_bytes=cls.emu_max_bytes, model=cls.model)
        cls.port = cls.server.server_address[1]

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()
        if cls.web:
            cls.web.shutdown()
            cls.web.server_close()

    def client(self, **kwargs: object) -> MeterAdminClient:
        kwargs.setdefault("min_interval_s", 0.0)
        kwargs.setdefault("timeout", 3.0)
        kwargs.setdefault("element_base", self.element_base)
        meter = MeterAdminClient("127.0.0.1", self.port, **kwargs)
        self.addCleanup(meter.close)
        return meter


# %% ===========================================================================
#    OFFLINE UNIT TESTS
# =============================================================================
class TestOffline(unittest.TestCase):
    def test_schema_consistent(self) -> None:
        self.assertEqual(validate_schema(), [])
        self.assertEqual(len(TABLES), 23)

    def test_codec_roundtrips(self) -> None:
        self.assertEqual(codec.encode_me(13800), (1380, 1))
        with self.assertRaises(ValueError):
            codec.encode_me(120.5)
        for value in (0, 999, 1000, 1_234_567_890, -42_000):
            self.assertEqual(codec.decode_energy5(codec.encode_energy5(value)), value)
        stamp = datetime.datetime(2031, 2, 28, 23, 59, 58, 990000)
        self.assertEqual(codec.decode_timestamp(codec.encode_timestamp(stamp))["iso"], "2031-02-28 23:59:58.990")

    def test_pccc_frames(self) -> None:
        req = pccc.parse_request(pccc.build_slc_read(7, 300, "N", 260, 4))
        self.assertEqual((req["file_no"], req["element"], req["n_bytes"]), (300, 260, 4))
        reply = pccc.parse_reply(pccc.build_reply(req, sts=0xF0, ext_sts=0x06))
        with self.assertRaises(pccc.PcccError):
            reply.raise_for_status()

    def test_policy(self) -> None:
        with self.assertRaises(safety.SafetyError):
            safety.SafetyPolicy(0).check(1)
        with self.assertRaises(safety.SafetyError):
            safety.SafetyPolicy(3).check(3)          # env var not set
        safety.SafetyPolicy(2).check(2)


# %% ===========================================================================
#    READS
# =============================================================================
class TestReads(EmulatorCase):
    def test_register_and_echo(self) -> None:
        with CspTransport("127.0.0.1", self.port, min_interval_s=0) as link:
            self.assertTrue(link.conn_id)
            self.assertEqual(pccc.parse_reply(link.transact(pccc.build_echo(link.next_tns(), b"hello"))).data, b"hello")

    def test_read_f14_decoded(self) -> None:
        reading = self.client().read_table("F14")
        self.assertAlmostEqual(reading.values["last_cycle_frequency"].value, 60.0, delta=0.1)
        self.assertEqual(reading.values["phase_rotation"].text, "ABC")
        self.assertEqual(reading.values["time_stamp"].value["year"], datetime.datetime.now().year)

    def test_pf_sign_note_and_negative_pf(self) -> None:
        reading = self.client().read_table("F15")
        self.assertLess(reading.values["total_true_pf"].value, 0)        # lagging load
        self.assertIn("lag (-)", reading.values["total_true_pf"].field.note)

    def test_chunked_f40(self) -> None:
        meter = self.client(max_bytes=40)                 # 10 floats per reply
        before = self.server.requests_seen
        reading = meter.read_table("F40")
        self.assertGreaterEqual(self.server.requests_seen - before, 10)
        self.assertAlmostEqual(reading.values["total_true_pf"].value, -99.0, delta=1.0)

    def test_energy_and_config(self) -> None:
        meter = self.client()
        energy = meter.read_table("N16").values
        self.assertGreater(energy["kw_hours_forward"].value, 1_000_000)
        self.assertLess(energy["kw_hours_reverse"].value, 0)
        config = meter.read_table("N11").values
        self.assertEqual(config["voltage_mode"].text, "4-Wire Wye")
        self.assertEqual(config["ct_primary"].value, 400.0)

    def test_all_readable_tables(self) -> None:
        results = self.client().read_tables([k for k, t in TABLES.items() if t.readable])
        errors = {k: v for k, v in results.items() if isinstance(v, Exception)}
        self.assertEqual(errors, {})

    def test_write_only_table_refused(self) -> None:
        with self.assertRaises(ValueError):
            self.client().read_table("N13")

    def test_element_base_detection(self) -> None:
        # 0.4.0: the single-element test tells the real card apart; F14 scoring ties
        self.assertEqual(self.client().detect_element_base(save=False), self.element_base)

    def test_parallel_two_meters(self) -> None:
        out = read_meters(["127.0.0.1", "127.0.0.1"], ["F14", "N30"],
                          factory=lambda ip: MeterAdminClient(ip, self.port, min_interval_s=0, element_base=self.element_base))
        self.assertTrue(all(not isinstance(v, Exception) for per in out.values() for v in per.values()))


class TestElementBaseOne(EmulatorCase):
    """A standard SLC card (offset 0 = element 1)."""
    element_base = 1

    def test_detects_one(self) -> None:
        meter = self.client(element_base=0)
        self.assertEqual(meter.detect_element_base(save=False), 1)
        meter.element_base = 1
        self.assertEqual(meter.read_table("F14").values["phase_rotation"].text, "ABC")

    def test_write_corrects_wrong_base(self) -> None:
        """A write with the wrong configured base is re-based, not sent shifted."""
        meter = self.client(element_base=0)
        res = meter.execute(commands.plan_command(meter, "clear_minmax_log"), safety.SafetyPolicy(1), 1234)
        self.assertTrue(res.ok, res.message)
        self.assertEqual(meter.element_base, 1)


class TestLogsAndHarmonics(EmulatorCase):
    """0.4.0: Min/Max range clamp; harmonic channel select + read."""

    def test_minmax_count_clamped(self) -> None:
        plan = commands.plan_log_selection(self.client(), 24, 10, True, 80)
        changed = {c.key: c.new for c in plan.changes}
        self.assertEqual(changed["maximum_number_of_data_sets"], "5")

    def test_minmax_reads_only_clamped_records(self) -> None:
        """0.4.1: 80 + 10 reads 5 records (the real meter showed a 6th, empty row)."""
        res, recs = commands.read_log(self.client(), safety.SafetyPolicy(1), 24, 10, True, 80)
        self.assertTrue(res.ok, res.message)
        self.assertLessEqual(len(recs), 5)

    def test_harmonics_select_and_read(self) -> None:
        res, readings = commands.read_harmonics(self.client(), safety.SafetyPolicy(1), 1234, 3, settle_s=0.0)
        self.assertTrue(res.ok, res.message)
        self.assertEqual(sorted(readings), ["F23", "F24", "F25", "F26", "F27", "F28"])
        self.assertIn("harmonic_channel_3", self.model.events_applied)


class TestNamesMatchMonitor(unittest.TestCase):
    """0.7.0: the admin tool, the monitor (GUI tabs, .vszh5), the exporter
    (ab_meter_info) and Grafana use ONE set of meter names: registry.SITE_METERS
    must equal the monitor's METER_NAMES (read as text; no monitor import)."""

    def test_site_meters_equal_monitor_names(self) -> None:
        import ast
        import re
        path = os.path.join(os.path.dirname(ROOT), "ab_power_meter_monitor.py")
        if not os.path.isfile(path):
            self.skipTest("monitor not next to AB_Admin_Module")
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        block = re.search(r"^METER_NAMES[^=]*=\s*(\{.*?\n\})", text, re.S | re.M)
        self.assertIsNotNone(block, "METER_NAMES not found in the monitor")
        monitor = ast.literal_eval(block.group(1))
        from ab_admin import registry
        self.assertEqual(dict(registry.SITE_METERS), monitor)


class TestIsoAxis(unittest.TestCase):
    """0.7.0: whole ISO-8601 instants on the waveform time axes."""

    def test_steps_and_text(self) -> None:
        from ab_admin import iso_axis
        self.assertEqual(iso_axis.nice_step(0.04), 0.05)
        self.assertEqual(iso_axis.nice_step(40.0), 60.0)
        self.assertEqual(iso_axis.iso_text(0.0, "utc", 0.05), "1970-01-01T00:00:00.000+00:00")
        self.assertEqual(iso_axis.iso_text(0.0, "utc", 10.0), "1970-01-01T00:00:00+00:00")
        self.assertRegex(iso_axis.iso_text(1.7e9, "local", 0.01), r"T\d\d:\d\d:\d\d\.\d{3}[+-]\d\d:\d\d$")
        self.assertEqual(iso_axis.veusz_format("local", "-05:00"), "%VDY-%VDm-%VDdT%VDH:%VDM:%VDS.%VDf-05:00")
        self.assertEqual(iso_axis.major_ticks(0.0, 0.25, 0.05), [0.0, 0.05, 0.1, 0.15, 0.2, 0.25])


class TestRealCardStatus(EmulatorCase):
    """2026-12-04: with base 1 the N30 status read returned GP status bits (2)
    -> false 'wrong password'.  The base check before a write prevents it."""

    def test_base1_client_write_ok_on_real_card(self) -> None:
        meter = self.client(element_base=1)
        res = meter.execute(commands.plan_command(meter, "clear_minmax_log"), safety.SafetyPolicy(1), 1234)
        self.assertTrue(res.ok, res.message)
        self.assertEqual(meter.element_base, 0)

    def test_per_meter_password_book(self) -> None:
        meter = self.client()
        book = safety.PasswordBook({"127.0.0.1": 1234}, default=1)
        res = meter.execute(commands.plan_command(meter, "clear_minmax_log"), safety.SafetyPolicy(1), book)
        self.assertTrue(res.ok, res.message)
        bad = safety.PasswordBook({"10.0.0.9": 1234}, default=1)
        res = meter.execute(commands.plan_command(meter, "clear_minmax_log"), safety.SafetyPolicy(1), bad)
        self.assertFalse(res.ok)
        self.assertIn("N13", res.message)
        self.assertNotIn("1234", repr(book))


class TestSmallBuffer(EmulatorCase):
    emu_max_bytes = 64

    def test_too_large_read_reports_status(self) -> None:
        with self.assertRaises(pccc.PcccError):
            self.client(max_bytes=120).read_table("F14")
        self.assertIn("phase_rotation", self.client(max_bytes=64).read_table("F14").values)


# %% ===========================================================================
#    WRITES
# =============================================================================
class TestWrites(EmulatorCase):
    def setUp(self) -> None:
        os.environ.pop("AB_ADMIN_ALLOW_CRITICAL", None)

    def test_plan_is_dry_run(self) -> None:
        writes = self.model.writes
        plan = self.client().plan_table_write("N11", {"demand_period_length": 30})
        self.assertEqual(plan.tier, 2)
        self.assertIn("Demand Period Length", plan.summary())
        self.assertEqual(self.model.writes, writes)
        self.assertEqual(plan.words_after[2], -1)          # New Password forced to "keep"

    def test_policy_refuses_before_sending(self) -> None:
        meter = self.client()
        plan = meter.plan_table_write("N11", {"demand_period_length": 30})
        writes = self.model.writes
        with self.assertRaises(safety.SafetyError):
            meter.execute(plan, safety.SafetyPolicy(1), 1234)
        self.assertEqual(self.model.writes, writes)

    def test_write_ok_verified_backup_audit(self) -> None:
        meter = self.client()
        plan = meter.plan_table_write("N11", {"demand_period_length": 5, "enable_min_max_log": "No"})
        result = meter.execute(plan, safety.SafetyPolicy(2), 1234)
        self.assertTrue(result.ok, result.message)
        self.assertTrue(result.verified)
        self.assertEqual(result.write_status, [0, 0])
        self.assertTrue(os.path.isfile(result.backup_path))
        self.assertEqual(meter.read_table("N11").values["demand_period_length"].value, 5)
        last = safety.read_audit()[-1]
        self.assertEqual(last["event"], "write-ok")
        self.assertNotIn("1234", json.dumps(last))
        with open(result.backup_path, encoding="utf-8") as handle:
            self.assertNotIn("1234", handle.read())

    def test_wrong_password_rejected(self) -> None:
        meter = self.client()
        plan = meter.plan_table_write("N11", {"number_of_demand_periods": 3})
        result = meter.execute(plan, safety.SafetyPolicy(2), 1111)
        self.assertFalse(result.ok)
        self.assertNotEqual(result.write_status, [0, 0])
        self.assertNotEqual(meter.read_table("N11").values["number_of_demand_periods"].value, 3)

    def test_out_of_range_refused_locally(self) -> None:
        with self.assertRaises(ValueError):
            self.client().plan_table_write("N11", {"number_of_demand_periods": 16})
        with self.assertRaises(ValueError):
            self.client().plan_table_write("N11", {"output_pulse_width": 20})
        with self.assertRaises(ValueError):
            self.client().plan_table_write("N11", {"pt_primary": 480.5})

    def test_critical_needs_env_and_tier(self) -> None:
        meter = self.client()
        plan = meter.plan_table_write("N11", {"ct_primary": 600})
        self.assertEqual(plan.tier, 3)
        with self.assertRaises(safety.SafetyError):
            meter.execute(plan, safety.SafetyPolicy(3), 1234)
        os.environ["AB_ADMIN_ALLOW_CRITICAL"] = "1"
        try:
            result = meter.execute(plan, safety.SafetyPolicy(3), 1234)
            self.assertTrue(result.ok, result.message)
            self.assertEqual(meter.read_table("N11").values["ct_primary"].value, 600.0)
            back = meter.plan_restore(safety.read_backup(result.backup_path))
            self.assertTrue(meter.execute(back, safety.SafetyPolicy(3), 1234).ok)
            self.assertEqual(meter.read_table("N11").values["ct_primary"].value, 400.0)
        finally:
            os.environ.pop("AB_ADMIN_ALLOW_CRITICAL", None)

    def test_stale_plan_refused(self) -> None:
        meter = self.client()
        first = meter.plan_table_write("N11", {"snapshot_interval_minutes": 10})
        second = meter.plan_table_write("N11", {"snapshot_interval_hours": 2})
        self.assertTrue(meter.execute(second, safety.SafetyPolicy(2), 1234).ok)
        result = meter.execute(first, safety.SafetyPolicy(2), 1234)
        self.assertFalse(result.ok)
        self.assertIn("changed since the plan", result.message)

    def test_setpoint_relay_action_is_critical(self) -> None:
        meter = self.client()
        plan = meter.plan_table_write("N31", {"setpoint_number": 4, "setpoint_type": "Frequency",
                                              "setpoint_high_limit": 61, "setpoint_action_type": 1})
        self.assertEqual(plan.tier, 3)
        plan2 = meter.plan_table_write("N31", {"setpoint_number": 4, "setpoint_type": "Frequency",
                                               "setpoint_high_limit": 61, "setpoint_action_type": 18})
        self.assertEqual(plan2.tier, 2)
        self.assertTrue(meter.execute(plan2, safety.SafetyPolicy(2), 1234).ok)


# %% ===========================================================================
#    COMMANDS AND LOGS
# =============================================================================
class TestCommands(EmulatorCase):
    def test_set_time(self) -> None:
        meter = self.client()
        target = datetime.datetime(2030, 1, 2, 3, 4, 5)
        plan = commands.plan_command(meter, "set_time", target)
        self.assertEqual(plan.tier, 1)
        result = meter.execute(plan, safety.SafetyPolicy(1), 1234)
        self.assertTrue(result.ok, result.message)
        self.assertIn("set_time", self.model.events_applied)
        stamp = meter.read_table("F14").values["time_stamp"].value
        self.assertEqual((stamp["year"], stamp["month"], stamp["day"]), (2030, 1, 2))

    def test_harmonic_channel_and_tables(self) -> None:
        meter = self.client()
        self.assertTrue(meter.execute(commands.plan_command(meter, "harmonic_channel", "L2 Voltage"),
                                      safety.SafetyPolicy(1), 1234).ok)
        odd = meter.read_table("F24").values
        self.assertEqual(odd["channel_number"].text, "L2 Voltage")
        self.assertAlmostEqual(odd["distortion_h3"].value, 100.0 / 9, places=3)

    def test_factory_reset_is_critical(self) -> None:
        meter = self.client()
        plan = commands.plan_command(meter, "restore_factory_defaults")
        self.assertEqual(plan.tier, 3)
        with self.assertRaises(safety.SafetyError):
            meter.execute(plan, safety.SafetyPolicy(2), 1234)

    def test_relay_force_is_critical(self) -> None:
        plan = commands.plan_command(self.client(), "relay_1", "Energize")
        self.assertEqual(plan.tier, 3)

    def test_event_log(self) -> None:
        meter = self.client()
        result, records = commands.read_log(meter, safety.SafetyPolicy(1), 23, count=5)
        self.assertTrue(result.ok, result.message)
        self.assertEqual(len(records), 5)
        self.assertEqual([r.values["number_of_event_log_being_returned"].value for r in records], [1, 2, 3, 4, 5])

    def test_minmax_log(self) -> None:
        meter = self.client()
        result, records = commands.read_log(meter, safety.SafetyPolicy(1), 24, count=3, first_minmax_parameter=21)
        self.assertTrue(result.ok)
        self.assertEqual(records[0].values["min_value"].value, 101.0)    # 80 + parameter 21


# %% ===========================================================================
#    WEB COMPARE (needs the monitor + requests/bs4/lxml)
# =============================================================================
class TestWebCompare(EmulatorCase):
    def test_compare_f14_with_web(self) -> None:
        monitor_dir = os.path.join(os.path.dirname(ROOT), "AB_Power_Meter_Monitor_1.7.0")
        try:
            abm = compare.load_monitor(monitor_dir)
        except Exception as exc:                      # noqa: BLE001
            self.skipTest("monitor not importable here: {0}".format(exc))
        abm.METER_URL_TEMPLATE = "http://{ip}:" + str(self.web.server_address[1]) + "/{page}"
        out = compare.compare_with_web(self.client(), pages=[2, 3], monitor_dir=monitor_dir)
        rows = out[2]["rows"]
        self.assertGreaterEqual(len(rows), 15, out[2])
        self.assertTrue(all(r["verdict"] == "match" for r in rows if r["rel_diff"] is not None), rows)


# %% ===========================================================================
#    0.0.2 PHASE 0 READ-ONLY DIAGNOSTICS
# =============================================================================
class TestDiagnostics(EmulatorCase):
    def _url(self) -> str:
        return "http://{ip}:" + str(self.web.server_address[1]) + "/{page}"

    def test_web_header_mac(self) -> None:
        page = diag.http_get(self._url().format(ip="127.0.0.1", page=""))
        head = diag.parse_web_header(page)
        self.assertEqual(head["mac"], "00:00:BC:08:06:FF")
        self.assertEqual(head["gateway"], "10.16.130.1")
        self.assertEqual(diag.format_mac("0000BC0806DB"), "00:00:BC:08:06:DB")
        self.assertEqual(diag.find_oui(b"\x00\x00\x00\xbc\x08\x06\xda"), ["00:00:BC:08:06:DA"])

    def test_inventory_registry_and_no_writes(self) -> None:
        writes = self.server.writes_seen
        reg = os.path.join(os.environ["AB_ADMIN_HOME"], "meters_test.json")
        rows = diag.inventory(["127.0.0.1", "127.0.0.9"], factory=lambda ip: self.client() if ip == "127.0.0.1"
                              else MeterAdminClient(ip, 1, timeout=0.5, connect_timeout=0.5),
                              registry=reg, url_template=self._url(), timeout=1.0)
        ok, dead = rows
        self.assertEqual(ok["status"], "ok", ok)
        self.assertEqual(ok["mac"], "00:00:BC:08:06:FF")
        self.assertIn("pt_ratio", ok)
        self.assertIn("clock_skew_text", ok)
        self.assertIn("oscillograph_type", ok["n11"])
        self.assertIsNotNone(ok["clock_skew_s"])
        self.assertEqual(dead["status"], "not connected")
        with open(reg) as fh:
            self.assertIn("127.0.0.9", json.load(fh)["meters"])
        self.assertEqual(self.server.writes_seen, writes, "inventory must not write")

    def test_offsets_honoured(self) -> None:
        res = diag.offset_test(self.client(max_bytes=236))
        self.assertTrue(res["offset_honoured"], res)
        self.assertTrue(res["f40_reply_sizes"]["236"].startswith("ok"))
        self.assertTrue(res["f40_reply_sizes"]["240"].startswith("refused"))   # emulator limit 236

    def test_bench_and_websnap(self) -> None:
        out = os.path.join(os.environ["AB_ADMIN_HOME"], "bench")
        res = diag.bench(["127.0.0.1"], factory=lambda ip: self.client(), cycles=2, pause_s=0.0,
                         url_template=self._url(), timeout=2.0, out_dir=out)
        r = res["meters"]["127.0.0.1"]
        self.assertEqual(r["csp_errors"], 0, r)
        self.assertEqual(r["web_errors"], 0, r)
        self.assertIn(r["verdict"], ("CSP faster", "web faster"))
        self.assertTrue(all(os.path.isfile(f) for f in res["files"]))
        snap = diag.websnap(["127.0.0.1"], out, url_template=self._url(), timeout=2.0)
        self.assertEqual(snap["meters"]["127.0.0.1"]["pages_ok"], 11)


class TestOffsetIgnored(EmulatorCase):
    """A card that ignores the element offset (as 10.16.130.51 may)."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.model = emu.MeterModel("127.0.0.1", password=1234)
        cls.server, cls.web = emu.start_emulator(port=0, http_port=None, model=cls.model, ignore_offset=True)
        cls.port = cls.server.server_address[1]

    def test_offset_ignored_detected(self) -> None:
        res = diag.offset_test(self.client(max_bytes=236))
        self.assertFalse(res["offset_honoured"], res)

    def test_base_tie_flagged(self) -> None:
        res = compare.detect_element_base(self.client(max_bytes=236))
        self.assertTrue(res["ambiguous"], res)


# %% ===========================================================================
#    0.1.0 SESSIONS, SNAPSHOT / RESTORE, WIRING
# =============================================================================
class TestSessions(EmulatorCase):
    def factory(self, ip):
        return MeterAdminClient(ip, self.port, min_interval_s=0.0, timeout=3.0, element_base=self.element_base)

    def test_set_time_session_utc(self):
        planner = batch.planner_command("set_time", clock="utc")
        prep = batch.prepare(["127.0.0.1"], self.factory, planner, "set_time", web_compare=False)
        self.assertNotIn("blocked", prep["entries"][0], prep)
        self.assertTrue(os.path.isfile(prep["entries"][0]["snapshot"]))
        man = batch.execute(prep, self.factory, safety.SafetyPolicy(1), 1234, planner, parallel=True)
        self.assertTrue(man["results"]["127.0.0.1"]["ok"], man)
        utc_offset = (datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None) -
                      datetime.datetime.now()).total_seconds()
        self.assertAlmostEqual(self.model.clock_offset, utc_offset, delta=5)
        self.assertEqual(batch.confirmation_phrase(prep), "WRITE 1 METER")
        # back to local time for the other tests
        local = batch.planner_command("set_time", clock="local")
        prep2 = batch.prepare(["127.0.0.1"], self.factory, local, "set_time", web_compare=False)
        batch.execute(prep2, self.factory, safety.SafetyPolicy(1), 1234, local)
        self.assertAlmostEqual(self.model.clock_offset, 0.0, delta=5)

    def test_set_then_undo(self):
        before = self.client().read_table("N11").values["demand_period_length"].value
        planner = batch.planner_set("N11", {"demand_period_length": before + 5})
        prep = batch.prepare(["127.0.0.1"], self.factory, planner, "set_N11", web_compare=False)
        man = batch.execute(prep, self.factory, safety.SafetyPolicy(2), 1234, planner)
        self.assertTrue(man["results"]["127.0.0.1"]["ok"], man)
        self.assertEqual(self.client().read_table("N11").values["demand_period_length"].value, before + 5)
        self.assertEqual(batch.last_session_with_writes(), prep["session"])
        meter = self.client()
        plans = batch.plan_session_restore(meter, prep["session"], ["N11"])
        self.assertEqual(len(plans), 1)
        res = meter.execute(plans[0], safety.SafetyPolicy(2), 1234)
        self.assertTrue(res.ok, res.message)
        self.assertEqual(self.client().read_table("N11").values["demand_period_length"].value, before)

    def test_unreachable_meter_is_blocked_not_written(self):
        planner = batch.planner_command("set_time")
        dead = lambda ip: MeterAdminClient(ip, 1, timeout=0.5, connect_timeout=0.5)  # noqa: E731
        prep = batch.prepare(["127.0.0.9"], dead, planner, "set_time", web_compare=False)
        self.assertIn("blocked", prep["entries"][0])
        self.assertEqual(batch.confirmation_phrase(prep), "WRITE 0 METERS")

    def test_wiring_check_on_emulator(self):
        res = diag.wiring_one("127.0.0.1", self.factory)
        self.assertIn("verdict", res)
        self.assertEqual(len(res["phases"]), 3)


class TestWiringRealData(unittest.TestCase):
    """Real values of 2026-12-03 (websnap): .51 has the L3 CT reversed, .54 is correct."""

    def test_051_l3_reversed_054_ok(self):
        f14 = {"l1_current": 53.012157, "l2_current": 51.994579, "l3_current": 42.137554,
               "percent_current_unbalance": 167.375885, "percent_voltage_unbalance": 0.762463, "phase_rotation": 2}
        f15 = {"l1_real_power": 27983.49, "l2_real_power": 52585.57, "l3_real_power": -31118.20,
               "l1_reactive_power": 130730.34, "l2_reactive_power": 120483.15, "l3_reactive_power": -101550.77}
        res = diag.wiring_check(f14, f15)
        self.assertIn("L3 CT reversed", res["verdict"])
        f14b = dict(f14, l1_current=45.47, l2_current=51.09, l3_current=44.37, percent_current_unbalance=9.48)
        f15b = {"l1_real_power": 94252.8, "l2_real_power": 111556.8, "l3_real_power": 100194.2,
                "l1_reactive_power": 62407.8, "l2_reactive_power": 60047.5, "l3_reactive_power": 44321.6}
        self.assertEqual(diag.wiring_check(f14b, f15b)["verdict"], "ok")


# %% ===========================================================================
#    0.2.0 WAVEFORM RECORDER
# =============================================================================
class TestWaveform(EmulatorCase):
    def test_type0_12_cycle_capture_and_release(self):
        meter = self.client()
        st = waveform.osc_settings(meter)
        self.assertEqual(st["oscillograph_type"], 0)
        self.assertEqual(sorted(st["channels"]), [8, 9])
        seen = []
        cap = waveform.capture(meter, safety.SafetyPolicy(1), 1234, [8, 9], st,
                               on_block=lambda ch, pts, b, n: seen.append((ch, len(pts), b, n)))
        self.assertEqual(len(cap.channels["ChA"]["counts"]), 2592)     # 0.4.0: as on the real meters
        self.assertEqual(cap.channels["ChA"]["quantity"], "V1")
        self.assertEqual(cap.channels["ChB"]["quantity"], "I1")
        self.assertEqual(seen[-1][2], 54)                         # 54 blocks of 48 points
        self.assertAlmostEqual(cap.samples_per_cycle, 184.92, delta=0.3)   # fs measured, not assumed
        self.assertAlmostEqual(cap.settings["fs_hz"] / cap.line_hz, 184.92, delta=0.3)
        self.assertIsNotNone(cap.channels["ChA"]["rms_ratio"])     # F14 cross-check present
        self.assertFalse(self.model.osc["ready"], "hold must be released")
        self.assertIn("clear_osc_hold_1", self.model.events_applied)

    def test_type1_scaling_and_vszh5(self):
        import numpy as np
        self.model.t["N11"][25] = 1                               # 10.8 kHz, 1 capture
        try:
            meter = self.client()
            st = waveform.osc_settings(meter)
            self.assertEqual(st["fs_hz"], 10800.0)
            cap = waveform.capture(meter, safety.SafetyPolicy(1), 1234, [1, 2], st)
            v = cap.channels["V1"]
            self.assertEqual(len(v["counts"]), 3036)
            expected = 3561 * math.sqrt(2) * 138.0 / 4095.0 * st["ratios"]["pt_primary"] / st["ratios"]["pt_secondary"]
            self.assertAlmostEqual(float(np.max(v["scaled"])), expected, delta=0.01 * expected)
            path = os.path.join(os.environ["AB_ADMIN_HOME"], "wave.vszh5")
            waveform.append_vszh5(path, cap, 1)
            waveform.append_vszh5(path, cap, 2)
            sys.path.insert(0, ROOT)
            import vszh5_writer as vw
            names = vw.dataset_names(path)
            self.assertIn("c001_m1_V1_V", names)               # 0.4.0 legend-style names
            self.assertIn("c002_m1_I1_counts", names)
            self.assertIn("c001_m1_t_s", names)
            self.assertIn("c001_m1_t_local", names)            # 0.5.0 time axes
            self.assertIn("c001_m1_t_utc", names)
            waveform.set_time_axis(path, "local")
            with vw.VeuszAppender(path) as app:
                self.assertEqual(app.get_meta("time_axis"), "local")
            import h5py                                         # 0.7.0: ISO tick format on the pages
            with h5py.File(path, "r") as h5:
                raw = h5["Veusz"]["Document"]["document"][()]
            text = raw.decode() if isinstance(raw, bytes) else (raw[0].decode() if hasattr(raw[0], "decode") else str(raw))
            # one line, or the writer's two-line form (date, then "T" + time) when the
            # labels are rotated to fit; the offset follows the fraction
            self.assertIn("T%VDH:%VDM:%VDS.%VDf", text)
            self.assertRegex(text, r"%VDS\.%VDf[+-]\d\d:\d\d")
            self.assertIsNotNone(cap.t0_epoch)
            self.assertLess(abs(cap.t0_epoch - time.time()), 30.0)
            self.assertRegex(waveform.iso_time(cap.t0_epoch, "local"), r"^\d{4}-\d\d-\d\dT.*[+-]\d\d:\d\d$")
            self.assertEqual(len(vw.page_names(path)), 2)
        finally:
            self.model.t["N11"][25] = 0

    def test_unavailable_channel_refused_before_any_write(self):
        meter = self.client()
        before = list(self.model.events_applied)
        with self.assertRaises(ValueError):
            waveform.capture(meter, safety.SafetyPolicy(1), 1234, [3])     # V2 needs type >= 1
        self.assertEqual(self.model.events_applied, before)

    def test_policy_blocks_capture(self):
        before = list(self.model.events_applied)
        with self.assertRaises(safety.SafetyError):
            waveform.capture(self.client(), safety.SafetyPolicy(0), 1234, [8])
        self.assertEqual(self.model.events_applied, before)          # nothing sent

    def test_second_recorder_on_same_meter_refused(self):
        with safety.meter_lock("127.0.0.1_osc"):                     # another recorder is busy
            with self.assertRaises(safety.SafetyError):
                waveform.capture(self.client(), safety.SafetyPolicy(1), 1234, [8])
        self.assertFalse(self.model.osc["ready"])


# %% ===========================================================================
#    0.3.0 CLOCK SYNC
# =============================================================================
class TestClockSync(EmulatorCase):
    def factory(self, ip):
        return MeterAdminClient(ip, self.port, min_interval_s=0.0, timeout=3.0, element_base=self.element_base)

    def tearDown(self):
        self.model.clock_offset = 0.0

    def test_in_sync_meter_is_not_written(self):
        before = list(self.model.events_applied)
        res = clocksync.run(["127.0.0.1"], self.factory, safety.SafetyPolicy(1), 1234, execute=True)
        self.assertEqual(res[0]["action"], "ok (within threshold)", res)
        self.assertLess(abs(res[0]["before"]["skew_s"]), 2.0)
        self.assertEqual(self.model.events_applied, before)

    def test_dry_run_then_set(self):
        self.model.clock_offset = -3600.0 * 9.5                    # like .54 on 2026-12-03
        dry = clocksync.run(["127.0.0.1"], self.factory, None, None)
        self.assertEqual(dry[0]["action"], "would set (dry run)")
        self.assertAlmostEqual(dry[0]["before"]["skew_s"], -34200.0, delta=2.0)
        self.assertEqual(clocksync.skew_text(dry[0]["before"]["skew_s"])[:6], "-9 h 3")
        res = clocksync.run(["127.0.0.1"], self.factory, safety.SafetyPolicy(1), 1234, execute=True)
        self.assertEqual(res[0]["action"], "set", res)
        self.assertLess(abs(res[0]["after"]["skew_s"]), 2.0)
        self.assertEqual(clocksync.exit_code(res), 0)

    def test_utc_and_unreachable(self):
        utc_off = (datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None) -
                   datetime.datetime.now()).total_seconds()
        dead = lambda ip: MeterAdminClient(ip, 1, timeout=0.5, connect_timeout=0.5) if ip != "127.0.0.1" \
            else self.factory(ip)  # noqa: E731
        res = clocksync.run(["127.0.0.1", "127.0.0.9"], dead, safety.SafetyPolicy(1), 1234, clock="utc",
                            execute=True)
        by = {r["ip"]: r for r in res}
        self.assertEqual(by["127.0.0.9"]["action"], "not reachable")
        if abs(utc_off) > 2:                                       # host not on UTC: a set is needed
            self.assertEqual(by["127.0.0.1"]["action"], "set", by["127.0.0.1"])
            self.assertAlmostEqual(self.model.clock_offset, utc_off, delta=2.0)

    def test_policy_refuses_write(self):
        self.model.clock_offset = 100.0
        with self.assertRaises(safety.SafetyError):
            with self.factory("127.0.0.1") as meter:
                clocksync.sync_meter(meter, safety.SafetyPolicy(0), 1234, execute=True)


# %% ===========================================================================
#    GUI SMOKE TEST (offscreen; needs PySide6 + Qt.py)
# =============================================================================
class TestGui(EmulatorCase):
    def test_gui_builds_and_reads(self) -> None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        try:
            import ab_admin_gui
        except ImportError as exc:
            self.skipTest("GUI dependencies missing: {0}".format(exc))
        window = ab_admin_gui.launch(run_event_loop=False, ip="127.0.0.1", port=self.port)
        try:
            window.read_table_blocking("F14")
            self.assertGreater(window.table_widget.rowCount(), 20)
            rows = diag.inventory(["127.0.0.1"], factory=lambda ip: MeterAdminClient(ip, self.port, timeout=3.0, element_base=self.element_base),
                                  registry=os.path.join(os.environ["AB_ADMIN_HOME"], "gui_meters.json"),
                                  url_template="http://{ip}:" + str(self.web.server_address[1]) + "/{page}")
            window._fill_meters(rows)                            # 0.1.0 Meters tab
            self.assertEqual(window.meters_table.rowCount(), 1)
            # 0.6.0: every control and every table cell carries pop-up help
            from Qt import QtWidgets as _W
            bare = [type(w).__name__ + ":" + (w.text() if hasattr(w, "text") else "")
                    for w in window.findChildren(_W.QWidget)
                    if isinstance(w, (_W.QPushButton, _W.QCheckBox, _W.QComboBox, _W.QAbstractSpinBox))
                    and not w.toolTip()]
            self.assertEqual(bare, [])
            self.assertTrue(window.table_widget.item(0, 2).toolTip())
            self.assertTrue(window.meters_table.item(0, 1).toolTip())
            self.assertEqual(window.meters_table.item(0, 2).text(), "00:00:BC:08:06:FF")
            # 0.3.0 clock check (read only) from the Meters tab
            from Qt import QtWidgets as _W0
            import time as _t0
            got = []
            saved_info = _W0.QMessageBox.information
            _W0.QMessageBox.information = staticmethod(lambda *a, **k: got.append(a[2]))
            try:
                window.meters_edit.setText("127.0.0.1")
                window._clock_sync(execute=False)
                deadline = _t0.time() + 15
                while not got and _t0.time() < deadline:
                    _W0.QApplication.processEvents()
                    _t0.sleep(0.05)
            finally:
                _W0.QMessageBox.information = saved_info
            self.assertTrue(got and "ok (within threshold)" in got[0], got)
            # 0.2.0 Waveform tab: settings, capture now, live curves, recording
            from Qt import QtWidgets as _W
            import time as _t
            os.environ["AB_ADMIN_PASSWORD"] = "1234"
            window.tier_combo.setCurrentIndex(window.tier_combo.findData(1))
            for box in window.wave_meter_boxes.values():
                box.setChecked(False)
            window.wave_this_box.setChecked(True)
            window.wave_out.setText(os.path.join(os.environ["AB_ADMIN_HOME"], "gui_wave.vszh5"))
            for box in window.wave_chan_boxes.values():          # 0.7.0: settings set the ticks
                box.setChecked(True)
            window._wave_settings()
            deadline = _t.time() + 20
            while not window._wave_info and _t.time() < deadline:
                _W.QApplication.processEvents()
                _t.sleep(0.05)
            self.assertIn("127.0.0.1", window._wave_info, window._wave_info)
            recorded = {str(q).split("#")[0]
                        for q in window._wave_info["127.0.0.1"]["settings"]["channels"].values()}
            ticked = {n for n, b in window.wave_chan_boxes.items() if b.isChecked()}
            self.assertEqual(ticked, recorded)
            saved_q = _W.QMessageBox.question
            _W.QMessageBox.question = staticmethod(lambda *a, **k: _W.QMessageBox.StandardButton.Yes)
            try:
                window._wave_start(scheduled=False)
                deadline = _t.time() + 30
                while not window.wave_now_btn.isEnabled() and _t.time() < deadline:
                    _W.QApplication.processEvents()
                    _t.sleep(0.05)
            finally:
                _W.QApplication.question = saved_q
                _W.QMessageBox.question = saved_q
                os.environ.pop("AB_ADMIN_PASSWORD", None)
            self.assertTrue(window.wave_now_btn.isEnabled(), "capture did not finish")
            if window._pg is not None:
                self.assertTrue(window._wave_curves)
            self.assertTrue(os.path.isfile(window.wave_out.text()))
            self.assertFalse(self.model.osc["ready"])
            if window._pg is not None:                           # 0.7.0: ISO-8601 tick labels
                window.time_axis = "local"
                window._apply_plot_axis()
                axis = window.wave_pv.getAxis("bottom")
                axis.tickSpacing(1.7e9, 1.7e9 + 0.25, 1400)
                text = axis.tickStrings([1.7e9 + 0.1], 1.0, axis._major)[0]
                self.assertRegex(text, r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}[+-]\d\d:\d\d$")
                window.time_axis = "capture"
                window._apply_plot_axis()
            window.apply_theme(True)
            window.apply_theme(False)
            shot = os.path.join(os.environ["AB_ADMIN_HOME"], "gui_smoke.png")
            window.grab().save(shot)
            self.assertTrue(os.path.getsize(shot) > 1000)
        finally:
            window.close()


# %% ===========================================================================
#    RUN (Spyder: run this cell)
# =============================================================================
if __name__ == "__main__":
    unittest.main(verbosity=2)
