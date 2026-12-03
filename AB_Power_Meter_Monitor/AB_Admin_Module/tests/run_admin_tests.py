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
 Version        : 0.0.2 (Semantic Versioning 2.0.0, MAJOR.MINOR.PATCH)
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
===============================================================================
"""

# %% ===========================================================================
#    IMPORTS
# =============================================================================
from __future__ import annotations

import datetime
import json
import os
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

os.environ["AB_ADMIN_HOME"] = tempfile.mkdtemp(prefix="ab_admin_tests_")
os.environ.pop("AB_ADMIN_ALLOW_CRITICAL", None)
os.environ.pop("AB_ADMIN_PASSWORD", None)

from ab_admin import codec, commands, compare, diag, pccc, safety  # noqa: E402
from ab_admin.client import MeterAdminClient, read_meters  # noqa: E402
from ab_admin.schema_pm2 import TABLES, validate_schema  # noqa: E402
from ab_admin.transport_csp import CspTransport  # noqa: E402
import ab_csp_emulator as emu  # noqa: E402

__version__ = "0.0.2"


# %% ===========================================================================
#    FIXTURE
# =============================================================================
class EmulatorCase(unittest.TestCase):
    """Starts one emulator per test class; each test gets a fresh client."""

    element_base = 1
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
        result = compare.detect_element_base(self.client())
        self.assertEqual(result["best"], 1)

    def test_parallel_two_meters(self) -> None:
        out = read_meters(["127.0.0.1", "127.0.0.1"], ["F14", "N30"],
                          factory=lambda ip: MeterAdminClient(ip, self.port, min_interval_s=0))
        self.assertTrue(all(not isinstance(v, Exception) for per in out.values() for v in per.values()))


class TestElementBaseZero(EmulatorCase):
    element_base = 0

    def test_detects_zero(self) -> None:
        meter = self.client()
        result = compare.detect_element_base(meter)
        self.assertEqual(result["best"], 0)
        meter.element_base = 0
        self.assertEqual(meter.read_table("F14").values["phase_rotation"].text, "ABC")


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
        page = diag.http_get(self._url().format(ip="127.0.0.1", page=0))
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
        self.assertTrue(res["f40_reply_sizes"]["376"].startswith("refused"))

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
