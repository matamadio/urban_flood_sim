import numpy as np
import pytest

from urbanflood.benchmarks import ea8a


def series(depths, t=None):
    d = np.array(depths, dtype=float)
    t = np.arange(len(d)) * 30.0 if t is None else np.asarray(t)
    return {"time": t, "depth": d[:, None], "speed": d[:, None] * 2}


def test_gauge_comparison_reports_peak_and_timing():
    ref = series([0, 0.1, 0.3, 0.2, 0.1])
    test = series([0, 0.1, 0.2, 0.35, 0.1])
    row = ea8a.compare_gauges(test, ref)[0]
    assert row["peak_depth_diff_m"] == pytest.approx(0.05)
    assert row["peak_time_diff_min"] == pytest.approx(0.5)
    assert row["peak_speed_diff_ms"] == pytest.approx(0.1)


def test_map_comparison():
    ref = np.array([[0.0, 0.2], [0.5, 0.05]])
    test = np.array([[0.15, 0.2], [0.0, 0.05]])
    m = ea8a.compare_maps(test, ref)
    assert m["csi_over_0.1m"] == pytest.approx(1 / 3)
    assert m["area_ratio"] == pytest.approx(1.0)
