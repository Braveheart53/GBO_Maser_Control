#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Legend-style .vszh5 dataset names (monitor 1.9.1+, master vszh5_writer >= 0.0.33).

Checks
------
1. A new document names every dataset like its legend: <meter>_<param>_<unit>,
   time axes <meter>_<table>_time, generic names (Time) with the table.
2. A document written with the old names (VSZH5_LEGACY_NAMES = 1) is renamed
   in place on the next append: same values, no old name left, index updated,
   further rows appended to the renamed datasets.

Version 0.0.2 (2026-12-07): 0.0.2 checks the master writer version (>= 0.0.33).  Run: python tests/test_vszh5_legend_names.py
"""
import json
import os
import shutil
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import h5py  # noqa: E402
import numpy as np  # noqa: E402

import ab_power_meter_monitor as abm  # noqa: E402
import vszh5_writer as vw  # noqa: E402

IP = "10.16.130.51"          # named "GBT" in METER_NAMES


def test_writer_is_master_0033(_folder: str = "") -> None:
    """The bundled writer is the master line with rename() (0.0.33 or later)."""
    major = tuple(int(x) for x in vw.__version__.split("."))
    assert major >= (0, 0, 33) and hasattr(vw.VeuszAppender, "rename"), vw.__version__


def _batches(seq0: int, n: int = 3):
    """Two tables, one shared 'Time'-like generic name and units."""
    epochs = [time.time() + i for i in range(n)]
    seq = list(range(seq0, seq0 + n))
    vc = {"tname": "Voltage_Current_Table", "epoch": epochs, "seq": seq,
          "params": ["L1 Current", "L1-N Voltage", "Time"],
          "columns": {"L1 Current": [10.0 + i for i in range(n)], "L1-N Voltage": [2400.0] * n,
                      "Time": [float(i) for i in range(n)]},
          "units": {"L1 Current": "A", "L1-N Voltage": "V", "Time": ""}}
    rp = {"tname": "Real_Time_Power_Table", "epoch": epochs, "seq": seq,
          "params": ["Total Real Power", "Time"],
          "columns": {"Total Real Power": [1000.0 * (i + 1) for i in range(n)], "Time": [float(i) for i in range(n)]},
          "units": {"Total Real Power": "W", "Time": ""}}
    return {(IP, "vc"): vc, (IP, "rp"): rp}


def _names(path):
    return set(vw.dataset_names(path))


def _index(path):
    with h5py.File(path, "r") as hdf:
        return json.loads(hdf["VszAppend/abmeter_index"][()][0].decode())


def test_new_document_names(folder: str) -> None:
    cfg = abm.default_config()
    cfg["vszh5_legacy_names"] = 0
    path = os.path.join(folder, "new.vszh5")
    abm._vszh5_append_ip(vw, IP, _batches(1), folder, cfg, True, path=path)
    names = _names(path)
    for expected in ("GBT_L1_Current_A", "GBT_L1_N_Voltage_V", "GBT_Total_Real_Power_W",
                     "GBT_Voltage_Current_datetime", "GBT_Real_Time_Power_datetime",
                     "GBT_Voltage_Current_Time", "GBT_Real_Time_Power_Time"):
        assert expected in names, (expected, sorted(names))
    assert not any(n.startswith("51_") for n in names), sorted(names)
    assert _index(path).get("names") == "legend"


def test_old_document_is_renamed(folder: str) -> None:
    path = os.path.join(folder, "old.vszh5")
    cfg = abm.default_config()
    cfg["vszh5_legacy_names"] = 1
    abm._vszh5_append_ip(vw, IP, _batches(1), folder, cfg, True, path=path)
    old = _names(path)
    assert "51_Voltage_Current_Table_L1_Current" in old, sorted(old)
    with h5py.File(path, "r") as hdf:
        before = hdf["Veusz/Data/51_Voltage_Current_Table_L1_Current/data"][()].copy()
    cfg["vszh5_legacy_names"] = 0                       # the 1.9.1 default
    abm._vszh5_append_ip(vw, IP, _batches(4), folder, cfg, True, path=path)
    names = _names(path)
    assert not any(n.startswith("51_") for n in names), sorted(names)
    with h5py.File(path, "r") as hdf:
        after = hdf["Veusz/Data/GBT_L1_Current_A/data"][()]
    assert after.shape[0] == 6 and np.array_equal(after[:3], before), after
    idx = _index(path)
    assert idx["tables"]["Voltage_Current_Table"]["params"]["L1 Current"] == "GBT_L1_Current_A"
    with h5py.File(path, "r") as hdf:
        doc = hdf["Veusz/Document/document"][()]
    doc = (doc[0] if getattr(doc, "ndim", 0) else doc).decode("utf-8")
    assert "51_Voltage_Current_Table_L1_Current" not in doc and "GBT_L1_Current_A" in doc
    exe = os.environ.get("VEUSZ_EXE", "")
    if exe:                                             # optional: the renamed document still renders
        out = vw.render_pages(path, outdir=os.path.join(folder, "render"), png_pages="all",
                              veusz_exe=exe, method="program", dpi=50, timeout=300)
        assert any(str(p).endswith(".png") for p in out), out


if __name__ == "__main__":
    started = time.monotonic()
    tmp = tempfile.mkdtemp(prefix="ab_vsz_names_")
    keep = "--keep" in sys.argv
    try:
        for test in (test_writer_is_master_0033, test_new_document_names, test_old_document_is_renamed):
            test(tmp)
            print("PASS", test.__name__)
    finally:
        if keep:
            print("kept:", tmp)
        else:
            shutil.rmtree(tmp, ignore_errors=True)
    print("all tests passed in {0:.1f} s".format(time.monotonic() - started))
