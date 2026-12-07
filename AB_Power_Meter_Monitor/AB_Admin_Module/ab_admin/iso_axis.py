#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 William W. Wallace <wwallace@nrao.edu>
# %% ===========================================================================
#    MODULE HEADER
# =============================================================================
"""Full ISO-8601 date-time tick labels for the waveform plots (GUI and Veusz).

===============================================================================
 Title          : AB Power Meter Admin - ISO-8601 time axis
 Filename       : ab_admin/iso_axis.py
 Version        : 0.7.0 (Semantic Versioning 2.0.0, MAJOR.MINOR.PATCH)
 Author         : William W. Wallace
 Company        : NRAO/GBO
 Created        : 2026-12-07
 Modified       : 2026-12-07
 Language       : Python 3.7 - 3.13 (pyqtgraph only for make_axis)
 Licence        : GPL-3.0-or-later
 Status         : Internal draft
===============================================================================

DESCRIPTION
-----------
pyqtgraph's DateAxisItem shortens its labels with the zoom level: a 14-cycle
capture (0.23 s) only showed "03.870" (seconds.milliseconds).  Every major
tick here carries the whole instant, e.g.

    local : 2026-12-06T20:04:03.870-05:00
    UTC   : 2026-12-07T01:04:03.870+00:00

The tick step is chosen so that the long labels do not overlap (one label
width per step); minor ticks are unlabelled.

:func:`veusz_format` gives the matching Veusz tick format for the recorded
pages (Veusz has no millisecond code, so the fraction has 6 digits there).

REVISION HISTORY
----------------
0.7.0  2026-12-07  First version (admin 0.7.0).
===============================================================================
"""

# %% ===========================================================================
#    IMPORTS
# =============================================================================
import datetime
from typing import Any, List, Optional, Sequence

__version__ = "0.7.0"

# %% ===========================================================================
#    TICK STEPS AND TEXT (no Qt needed - unit tested)
# =============================================================================
#: Allowed major steps in seconds: 1-2-5 below a second, clock-like above.
STEPS_S: List[float] = (
    [m * 10.0 ** e for e in range(-6, 0) for m in (1.0, 2.0, 5.0)]
    + [1.0, 2.0, 5.0, 10.0, 15.0, 30.0, 60.0, 120.0, 300.0, 600.0, 900.0, 1800.0,
       3600.0, 7200.0, 10800.0, 21600.0, 43200.0, 86400.0, 2 * 86400.0, 7 * 86400.0,
       30 * 86400.0, 365 * 86400.0])
#: Widest label used to size the steps (local, milliseconds, with offset).
SAMPLE_LABEL = "2026-12-06T20:04:03.870-05:00"


def nice_step(min_step_s: float) -> float:
    """Smallest allowed step >= ``min_step_s`` (seconds)."""
    for step in STEPS_S:
        if step >= min_step_s:
            return step
    return STEPS_S[-1]


def timespec_for(step_s: float) -> str:
    """isoformat() precision that shows a difference of one step."""
    if step_s >= 1.0:
        return "seconds"
    if step_s >= 1e-3:
        return "milliseconds"
    return "microseconds"


def iso_text(epoch_s: float, clock: str = "local", step_s: float = 1e-3) -> str:
    """Whole ISO-8601 instant of a Unix time on the PC's local clock or UTC.

    Parameters
    ----------
    epoch_s : float
        Unix seconds.
    clock : {"local", "utc"}
        "local" uses the PC's time zone (offset of that instant, DST-aware).
    step_s : float
        Tick step; selects seconds / milliseconds / microseconds.
    """
    spec = timespec_for(step_s)
    if clock == "utc":
        stamp = datetime.datetime.fromtimestamp(epoch_s, datetime.timezone.utc)
    else:
        stamp = datetime.datetime.fromtimestamp(epoch_s).astimezone()
    return stamp.isoformat(timespec=spec)


def major_ticks(lo: float, hi: float, step_s: float) -> List[float]:
    """Multiples of ``step_s`` inside [lo, hi] (for checks and the Veusz notes)."""
    import math
    first = math.ceil(lo / step_s) * step_s
    out = []
    k = 0
    while first + k * step_s <= hi + 1e-12 and k < 10000:
        out.append(round(first + k * step_s, 9))
        k += 1
    return out


def veusz_format(clock: str, offset_text: str = "") -> str:
    """Veusz tick format of a whole ISO-8601 instant on a datetime axis.

    Veusz date values are wall-clock seconds; the offset cannot be computed by
    Veusz, so it is written as literal text (``offset_text`` e.g. "-05:00";
    "+00:00" for UTC).  ``%VDf`` gives microseconds (Veusz has no ms code).
    """
    tail = "+00:00" if clock == "utc" else (offset_text or "")
    return "%VDY-%VDm-%VDdT%VDH:%VDM:%VDS.%VDf" + tail


# %% ===========================================================================
#    PYQTGRAPH AXIS
# =============================================================================
def make_axis(pg: Any, clock: str = "local", orientation: str = "bottom") -> Any:
    """A pyqtgraph AxisItem whose major ticks show the whole ISO-8601 instant.

    ``pg`` is the imported pyqtgraph module (kept optional for the CLI).
    """

    class IsoTimeAxis(pg.AxisItem):                      # type: ignore[misc,valid-type]
        """Bottom axis in Unix seconds, labelled with full ISO-8601 instants."""

        def __init__(self) -> None:
            super().__init__(orientation=orientation)
            self.clock = clock
            self._major = 1.0
            try:
                self.enableAutoSIPrefix(False)           # no "(x0.001)" on the label
            except AttributeError:
                pass

        def _label_px(self) -> float:
            """Width of one label plus a gap, in pixels."""
            try:
                font = self.style.get("tickFont") or pg.QtGui.QFont()
                metrics = pg.QtGui.QFontMetrics(font)
                width = (metrics.horizontalAdvance(SAMPLE_LABEL)
                         if hasattr(metrics, "horizontalAdvance") else metrics.width(SAMPLE_LABEL))
            except Exception:                            # noqa: BLE001 - no font info: estimate
                width = 7 * len(SAMPLE_LABEL)
            return float(width) + 24.0

        def tickSpacing(self, minVal: float, maxVal: float, size: float) -> Any:  # noqa: N802,N803
            span = float(maxVal) - float(minVal)
            if span <= 0 or size <= 0:
                return super().tickSpacing(minVal, maxVal, size)
            labels = max(1, int(size // self._label_px()))
            self._major = nice_step(span / labels)
            import math
            mantissa = round(self._major / 10.0 ** math.floor(math.log10(self._major)))
            minor = self._major / (2.0 if mantissa == 2 else 5.0)
            return [(self._major, 0.0), (minor, 0.0)]

        def tickStrings(self, values: Sequence[float], scale: float,  # noqa: N802
                        spacing: float) -> List[str]:
            if spacing < self._major * 0.999:            # minor ticks: no text
                return [""] * len(values)
            return [iso_text(v, self.clock, spacing) for v in values]

    return IsoTimeAxis()


def label_for(clock: str, t0: Optional[float] = None) -> str:
    """Axis title: 'Local time (UTC-05:00)' / 'UTC'."""
    if clock == "utc":
        return "UTC (ISO 8601)"
    off = iso_text(t0 if t0 is not None else datetime.datetime.now().timestamp(), "local", 1.0)[-6:]
    return "Local time, UTC{0} (ISO 8601)".format(off)
