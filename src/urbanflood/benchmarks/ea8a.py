"""Environment Agency 2D benchmark Test 8A: rainfall and a point source on a Glasgow street district.

Specification: Néelz & Pender (2010, 2013), Environment Agency / Heriot-Watt University; summarised here.
- Bare-earth LiDAR DTM of Cockenzie Street, Glasgow, ~0.4 x 0.96 km, run at 2 m (and 0.5 m).
- Uniform rain of 400 mm/h from minute 1 to minute 4 (20 mm), on the modelled area only.
- A point inflow (a surcharging culvert) peaking at 5 m3/s, from minute 20 to minute 51.
- Manning's n 0.02 on roads and pavements, 0.05 elsewhere. All edges closed. Dry start. 5 hours.
- Output: water level and speed at 9 points every 30 s; peak depth and level maps.

The inputs are the LISFLOOD-FP setup published by Sharifian et al. (2023, GMD 16, 2391) in Zenodo record
6907286 (4-Glasgow.zip, CC-BY-4.0), with the original test specification. There is no exact solution: the EA
compared packages with one another. This module runs the tool's own solver and LISFLOOD-FP's full shallow water
solver (FV1) on the same inputs, and the tool's solver at 0.5 m, and scores the differences.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np

from .. import lisflood
from ..raster import read_ascii
from ..storm import table
from . import fetch_zip

URL = "https://zenodo.org/api/records/6907286/files/4-Glasgow.zip/content"
MD5 = "aeca0a26a483b0787418259bec073a5d"
SOURCE = "Zenodo 10.5281/zenodo.6907286, 4-Glasgow.zip (CC-BY-4.0)"
DURATION = 5 * 3600.0
INFLOW_XY = (264894.0, 664750.0)
GAUGE_EVERY = 30.0
RESOLUTIONS = {"2m": "ea8-2m", "0.5m": "ea8-0p5m"}


def folder() -> Path:
    return fetch_zip(URL, MD5, "ea8a-glasgow") / "4-Glasgow" / "Setup"


def rain():
    """400 mm/h between minutes 1 and 4, as in the specification (the published .rain file says the same)."""
    return table([0, 1, 4, 5], [0, 400, 0, 0], 1)


def inflow() -> lisflood.Inflow:
    """The point inflow, from the published 2 m .bdy file (per unit width, minutes) back to m3/s and seconds."""
    lines = (folder() / "ea8-2m.bdy").read_text().splitlines()
    rows = [line.split() for line in lines[3:] if line.strip()]
    seconds = [float(t) * 60.0 for _, t in rows]
    discharge = [float(q) * 2.0 for q, _ in rows]
    return lisflood.Inflow(*INFLOW_XY, seconds, discharge, "culvert")


def gauges() -> list[tuple[float, float]]:
    lines = (folder() / "ea8-2m.stage").read_text().splitlines()
    return [tuple(map(float, line.split())) for line in lines[1:] if line.strip()]


def setup(resolution: str = "2m", solver: str = "acc", theta: float = 0.85, gpu: bool = False) -> lisflood.Setup:
    stem = folder() / RESOLUTIONS[resolution]
    dem = read_ascii(stem.with_suffix(".dem"))
    manning = read_ascii(stem.with_suffix(".n"))
    return lisflood.Setup(
        dem=dem, rain=rain(), duration=DURATION, manning=manning, free=(), save_every=1800.0,
        inflows=[inflow()], gauges=gauges(), gauge_every=GAUGE_EVERY, gpu=gpu, solver=solver, theta=theta,
    )


def peak(series: np.ndarray, time: np.ndarray) -> tuple[float, float]:
    k = int(np.nanargmax(series))
    return float(series[k]), float(time[k])


def compare_gauges(test: dict, reference: dict) -> list[dict]:
    """Per gauge: peak depth and its time, peak speed, and depth RMSE over the whole run, test minus reference."""
    t = reference["time"]
    rows = []
    for g in range(reference["depth"].shape[1]):
        ref = reference["depth"][:, g]
        got = np.interp(t, test["time"], test["depth"][:, g])
        p_ref, tp_ref = peak(ref, t)
        p_got, tp_got = peak(got, t)
        row = {
            "gauge": g + 1,
            "peak_depth_m": p_got, "peak_depth_ref_m": p_ref, "peak_depth_diff_m": p_got - p_ref,
            "peak_time_diff_min": (tp_got - tp_ref) / 60.0,
            "depth_rmse_m": float(np.sqrt(np.nanmean((got - ref) ** 2))),
        }
        if "speed" in test and "speed" in reference:
            s_ref = float(np.nanmax(reference["speed"][:, g]))
            s_got = float(np.nanmax(test["speed"][:, g]))
            row.update(peak_speed_ms=s_got, peak_speed_ref_ms=s_ref, peak_speed_diff_ms=s_got - s_ref)
        rows.append(row)
    return rows


def compare_maps(test: np.ndarray, reference: np.ndarray, wet: float = 0.1) -> dict:
    """Maximum depth maps on the same grid: RMSE where either is wet, and the critical success index of the
    area deeper than `wet` (hits / (hits + misses + false alarms); 1 is a perfect match)."""
    a, b = np.nan_to_num(test), np.nan_to_num(reference)
    either = (a > 0.01) | (b > 0.01)
    hits = np.sum((a > wet) & (b > wet))
    misses = np.sum((a <= wet) & (b > wet))
    false = np.sum((a > wet) & (b <= wet))
    return {
        "max_depth_rmse_m": float(np.sqrt(np.mean((a - b)[either] ** 2))),
        f"csi_over_{wet:g}m": float(hits / (hits + misses + false)) if hits + misses + false else 1.0,
        "area_ratio": float((a > wet).sum() / max((b > wet).sum(), 1)),
    }
