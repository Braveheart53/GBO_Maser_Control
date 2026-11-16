#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""Release 0.3.1: clock table, three-cornered-hat check, channel difference.

# %% Header Info
 Title    : Workbench 0.3.1 tests
 Filename : tests/test_release_031.py
 Version  : 0.0.1
 Author   : William W. Wallace (NRAO/GBO)
 Created  : 2026-11-16

# %% Revisions
# %%%% 0.0.1: First version.
#              * channel_clocks(): FITS "A -> B", Franks "Site1Hz vs X",
#                MSM-GPS and the CNS_GPS alias; CNS_GPS repeats CNS_GPS1 and
#                MSM-GPS = CNS_GPS1 - MicroSem in the shipped Franks files;
#              * hat_clock_check(): the 0.3.0 example is MicroSem, Site1Hz,
#                CNS_GPS1; two GPS receivers warn; channels that do not
#                form a hat and wrong common-mode signs warn;
#              * run_three_cornered_hat(): names from the channels;
#              * channel_difference(): the common clock and the common GPS
#                time cancel exactly; the stability of the difference is
#                that of the receivers' own noise; only common time stamps;
#                difference_sign() for every orientation;
#              * export, GUI tab and batch flag; base suggestion unchanged.

Run:  python -m pytest tests/test_release_031.py
"""
# %% Imports
import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import maser_eval as ev                                          # noqa: E402
from maser_core import fit_phase, suggested_settings             # noqa: E402
from maser_io import TimingCollection, TimingSeries, Telemetry, load_franks  # noqa: E402
from maser_export import ExportContent, export_bundle            # noqa: E402
from vszh5_writer import dataset_names, page_names               # noqa: E402

FRANKS = sorted((ROOT / "examples" / "franks_2026_01_07").glob("*.t00new"))
EXAMPLE = ROOT / "examples" / "historical_20251015_20251113"


@pytest.fixture(scope="module")
def franks():
    return load_franks(FRANKS)


def _common(series, a, b):
    """Values of two channels on their common time stamps."""
    ka = np.rint(series[a].mjd * 1e7).astype(np.int64)
    kb = np.rint(series[b].mjd * 1e7).astype(np.int64)
    _, ia, ib = np.intersect1d(ka, kb, return_indices=True)
    return series[a].phase_s[ia], series[b].phase_s[ib]


# %% 1. Clock table
def test_channel_clocks_and_the_franks_columns(franks):
    assert ev.channel_clocks("MicroSem -> CNS_GPS1") == ("MicroSem", "CNS_GPS1")
    assert ev.channel_clocks("CNS2018") == ("Site1Hz", "CNS2018")
    assert ev.channel_clocks("CNS_GPS") == ("Site1Hz", "CNS_GPS1")            # alias
    assert ev.channel_clocks("MSM-GPS") == ("MicroSem", "CNS_GPS1")
    assert ev.channel_clocks("Site1Hz") is None and ev.channel_clocks("unknown column") is None
    assert ev.clock_role("Site1Hz")[0] == "maser" and "Sigma Tau" in ev.clock_role("Site1Hz")[1]
    assert ev.clock_role("CNS2018")[0] == ev.clock_role("CNS_GPS")[0] == "gps_receiver"
    series = franks.series
    cns, cns1 = _common(series, "CNS_GPS", "CNS_GPS1")
    assert np.array_equal(cns, cns1)                                       # CNS_GPS repeats CNS_GPS1
    ka = [np.rint(series[n].mjd * 1e7).astype(np.int64) for n in ("MSM-GPS", "CNS_GPS1", "MicroSem")]
    common = np.intersect1d(np.intersect1d(ka[0], ka[1]), ka[2])
    msm, gps1, micro = (series[n].phase_s[np.searchsorted(k, common)] for n, k in
                        zip(("MSM-GPS", "CNS_GPS1", "MicroSem"), ka))
    assert np.max(np.abs(msm - (gps1 - micro))) <= 2.0e-9 + 1e-15             # hourly medians, 1 ns steps


# %% 2. Three-cornered-hat check
def test_hat_check_names_the_0_3_0_example_and_warns_about_receivers():
    check = ev.hat_clock_check(["MSM-GPS", "CNS_GPS"], "common")
    assert check["clocks"] == ["MicroSem", "Site1Hz", "CNS_GPS1"]             # "CNS" in 0.3.0 was Site1Hz
    assert check["expected_signs"] == [1, 1] and check["warnings"] == []
    receivers = ev.hat_clock_check(["CNS_GPS1", "CNS2018"], "common")
    assert receivers["clocks"] == ["CNS_GPS1", "CNS2018", "Site1Hz"]
    assert any("GPS receivers" in w and "Site1Hz" in w for w in receivers["warnings"])
    assert ev.hat_clock_check(["MicroSem", "MSM-GPS", "CNS_GPS1"], "three")["clocks"] == \
        ["Site1Hz", "MicroSem", "CNS_GPS1"]
    assert ev.hat_clock_check(["MicroSem", "CNS2018", "CNS_GPS1"], "three")["warnings"]   # not a hat
    assert ev.hat_clock_check(["CNS_GPS", "CNS_GPS1"], "common")["warnings"]              # same pair
    assert ev.hat_clock_check(["X", "Y"], "common")["warnings"]                           # unknown


def test_hat_takes_names_from_the_channels(franks):
    result = ev.run_three_cornered_hat(franks.series, ["MicroSem", "MSM-GPS", "CNS_GPS1"])
    assert result["names"] == ["Site1Hz", "MicroSem", "CNS_GPS1"]
    assert result["clock_check"]["roles"]["MicroSem"] == "maser"
    named = ev.run_three_cornered_hat(franks.series, ["MSM-GPS", "CNS_GPS"], ("MSM", "CNS", "GPS"), "common")
    assert any("the names given are MSM, CNS, GPS" in w for w in named["notes"])
    flipped = ev.run_three_cornered_hat(franks.series, ["MSM-GPS", "CNS_GPS"], None, "common", (1, -1, 1))
    assert any("do not match the channel orientation" in w for w in flipped["notes"])
    receivers = ev.run_three_cornered_hat(franks.series, ["CNS_GPS1", "CNS2018"], None, "common")
    assert receivers["clock_check"]["expected_signs"] == [-1, -1]          # same relative sign as (1, 1)
    assert not any("orientation" in w for w in receivers["notes"])
    assert any("GPS receivers" in w for w in receivers["notes"])


# %% 3. Channel difference
def test_difference_sign_for_every_orientation():
    assert ev.difference_sign("CNS_GPS1", "CNS2018") == (1, "Site1Hz", ("CNS_GPS1", "CNS2018"))
    assert ev.difference_sign("MicroSem -> CNS_GPS1", "Site1Hz -> CNS_GPS1") == (1, "CNS_GPS1",
                                                                              ("MicroSem", "Site1Hz"))
    assert ev.difference_sign("MicroSem -> CNS_GPS1", "CNS_GPS1 -> CNS2018") == (-1, "CNS_GPS1",
                                                                              ("MicroSem", "CNS2018"))
    assert ev.difference_sign("CNS_GPS1 -> MicroSem", "Site1Hz -> CNS_GPS1") == (-1, "CNS_GPS1",
                                                                              ("Site1Hz", "MicroSem"))
    assert ev.difference_sign("A", "B") == (1, None, None)


def test_difference_cancels_the_common_clock_and_gps_time():
    rng = np.random.default_rng(7)
    n, tau0 = 6000, 3600.0
    mjd = 61000.0 + np.arange(n) * tau0 / 86400.0
    maser = np.cumsum(rng.normal(0, 1e-14, n)) * tau0                       # reference clock (cancels)
    gps_time = np.cumsum(rng.normal(0, 5e-13, n)) * tau0                    # common to both receivers
    own = [rng.normal(0, s, n) for s in (1e-9, 2e-9)]                       # receivers' own white PM
    x1 = maser - (gps_time + own[0])
    x2 = maser - (gps_time + own[1])
    drop = rng.choice(n, 400, replace=False)                                # gaps in channel 2 only
    keep = np.setdiff1d(np.arange(n), drop)
    result = ev.channel_difference((mjd, x1), (mjd[keep], x2[keep]), 1, -1)
    assert result["statistics"]["samples"] == keep.size                     # common stamps only
    assert np.allclose(result["difference_s"], own[1][keep] - own[0][keep], rtol=0, atol=1e-21)
    oadev = result["stability"]["estimators"]["OADEV"]
    expected = np.sqrt(3.0 * (1e-9 ** 2 + 2e-9 ** 2)) / np.asarray(oadev["tau_s"])   # white PM: sqrt(3) sx / tau
    assert abs(oadev["deviation"][0] / expected[0] - 1) < 0.1


def test_run_difference_on_the_cns_receivers(franks):
    result = ev.run_channel_difference(franks.series, "CNS_GPS1", "CNS2018")
    first, second = _common(franks.series, "CNS_GPS1", "CNS2018")
    assert np.array_equal(result["difference_s"], first - second)
    assert result["cancelled_clock"] == "Site1Hz" and result["compared_clocks"] == ["CNS_GPS1", "CNS2018"]
    assert any("Receiver difference" in n for n in result["notes"])
    assert result["statistics"]["samples"] == 4335
    with pytest.raises(ValueError):
        ev.run_channel_difference(franks.series, "CNS_GPS1", "CNS_GPS1")
    plus = ev.run_channel_difference(franks.series, "CNS_GPS1", "CNS2018", "plus")
    assert plus["sign"] == -1 and any("does NOT cancel" in n for n in plus["notes"])


# %% 4. Export, GUI, batch
def test_export_writes_the_difference_only_when_ticked(tmp_path, franks):
    table = pd.read_csv(EXAMPLE / "phase_and_fit.csv")
    series = TimingSeries(table.mjd_utc.to_numpy(), table.phase_s.to_numpy(), "MicroSem -> CNS_GPS1", "FITS")
    used = table.used_in_fit.to_numpy(bool)
    fit = fit_phase(series, float(table.mjd_utc[used].min()), float(table.mjd_utc[used].max()), order=2,
                    maser="MHM2010")
    epoch = float(series.mjd[fit.used][-1])
    suggestion = suggested_settings(fit, "MHM2010", epoch, 1)
    evaluation = {"channel_difference": ev.run_channel_difference(franks.series, "CNS_GPS1", "CNS2018")}
    folders = {}
    for name, content in (("on", ExportContent(channel_difference=True)), ("off", ExportContent())):
        folders[name] = tmp_path / name
        export_bundle(folders[name], series, fit, None, None, None, {}, False, 0.02,
                      TimingCollection({series.label: series}, []), "MHM2010", None, None, (), (), suggestion,
                      content, evaluation)
    pages_on, pages_off = page_names(folders["on"] / "analysis.vszh5"), page_names(folders["off"] / "analysis.vszh5")
    assert "Diff_CNS_GPS1_minus_CNS2018_stability" in pages_on and not any(p.startswith("Diff_") for p in pages_off)
    assert "Diff_CNS_GPS1_minus_CNS2018_OADEV_deviation" in dataset_names(folders["on"] / "analysis.vszh5")
    for csv in ("evaluation_channel_difference.csv", "evaluation_channel_difference_stability.csv"):
        assert (folders["on"] / csv).is_file() and not (folders["off"] / csv).exists()
    frame = pd.read_csv(folders["on"] / "evaluation_channel_difference.csv", dtype=str)
    assert all(repr(float(v)) == v for v in frame.difference_s)            # exact numbers
    payload = json.loads((folders["on"] / "analysis.json").read_text())
    assert payload["evaluation"]["channel_difference"]["cancelled_clock"] == "Site1Hz"
    assert payload["suggested_settings"] == json.loads((folders["off"] / "analysis.json").read_text())[
        "suggested_settings"]
    assert "### Channel difference: CNS_GPS1 - CNS2018" in (folders["on"] / "review.md").read_text(encoding="utf-8")


def test_gui_difference_tab_and_hat_names(franks):
    from MHM2010_Correction_App import MainWindow, QtWidgets
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    window = MainWindow()
    try:
        window.accept_timing(franks)
        titles = [window.tabs.tabText(i) for i in range(window.tabs.count())]
        assert titles.index("Eval: three-cornered hat") < titles.index("Eval: channel difference") \
            < titles.index("Audit && guidance")
        difference = window.evaluation.difference
        assert [c.currentText() for c in difference.channels] == ["CNS_GPS1", "CNS2018"]
        before = json.dumps(window.suggestion, sort_keys=True, default=str)
        assert difference.calculate(), difference.result_error
        assert "Site1Hz cancels" in difference.text.toPlainText()
        hat = window.evaluation.tch
        hat.mode.setCurrentIndex(1)
        hat.channels[0].setCurrentText("CNS_GPS1")
        hat.channels[1].setCurrentText("CNS2018")
        assert hat.calculate(), hat.result_error
        assert hat.result["names"] == ["CNS_GPS1", "CNS2018", "Site1Hz"]
        assert hat.text.toPlainText().startswith("WARNING:")
        assert json.dumps(window.suggestion, sort_keys=True, default=str) == before
        assert "channel_difference" in window.content_checks
        assert not window.content_checks["channel_difference"].isChecked()
        assert window.settings()["evaluation_options"]["channel_difference"]["channels"] == ["CNS_GPS1", "CNS2018"]
    finally:
        window.close()
        del app


def test_batch_difference_flag(tmp_path):
    folder = tmp_path / "franks"
    folder.mkdir()
    for path in FRANKS:
        (folder / path.name).write_bytes(path.read_bytes())
    base = [sys.executable, str(ROOT / "analyze_maser.py"), "--timing-directory", str(folder), "--channel",
            "MSM-GPS", "--bridge-gaps", "--last-days", "30"]
    environment = {**os.environ, "QT_QPA_PLATFORM": "offscreen"}
    runs = {}
    for name, extra in (("plain", []), ("eval", ["--difference", "CNS_GPS1", "CNS2018", "--tch", "MicroSem",
                                                 "MSM-GPS", "CNS_GPS1"])):
        run = subprocess.run(base + extra + ["--output", str(tmp_path / name)], capture_output=True, text=True,
                             cwd=ROOT, timeout=600, env=environment)
        assert run.returncode == 0, run.stderr[-2000:]
        runs[name] = json.loads(run.stdout[run.stdout.index("{"):])
    assert runs["eval"]["suggested_settings"] == runs["plain"]["suggested_settings"]
    assert runs["eval"]["evaluation_files"] == ["evaluation_channel_difference.csv",
                                                "evaluation_channel_difference_stability.csv",
                                                "evaluation_three_cornered_hat.csv"]
    payload = json.loads((tmp_path / "eval" / "analysis.json").read_text())
    assert payload["evaluation"]["three_cornered_hat"]["names"] == ["Site1Hz", "MicroSem", "CNS_GPS1"]
    bad = subprocess.run(base + ["--difference", "CNS_GPS1", "NOPE", "--output", str(tmp_path / "bad")],
                         capture_output=True, text=True, cwd=ROOT, timeout=600, env=environment)
    assert bad.returncode != 0 and "--difference" in bad.stderr
