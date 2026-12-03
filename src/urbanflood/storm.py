"""Design storms as hyetographs: rainfall depth in each fixed interval.

IDF curves are taken in the Sherman form i = a / (t + b)^c, with i in mm/h and the duration t in minutes,
the form most national IDF tables and the global PXR and GSDR-IDF products can be fitted to.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class IDF:
    a: float
    b: float
    c: float

    def intensity(self, minutes: float | np.ndarray) -> np.ndarray:
        """Mean intensity (mm/h) of the storm of this frequency lasting `minutes`."""
        t = np.asarray(minutes, dtype=float)
        return self.a / (t + self.b) ** self.c

    def depth(self, minutes: float | np.ndarray) -> np.ndarray:
        """Depth (mm) of the storm of this frequency lasting `minutes`; 0 for 0 minutes."""
        t = np.asarray(minutes, dtype=float)
        return self.intensity(t) * t / 60.0


@dataclass(frozen=True)
class Hyetograph:
    """`depths[k]` mm fall uniformly between k*step and (k+1)*step seconds."""

    step: float
    depths: np.ndarray

    @property
    def duration(self) -> float:
        return self.step * len(self.depths)

    @property
    def total(self) -> float:
        return float(self.depths.sum())

    @property
    def peak_intensity(self) -> float:
        """Highest interval intensity, mm/h."""
        return float(self.depths.max() * 3600.0 / self.step)

    def scaled(self, factor: float) -> "Hyetograph":
        return Hyetograph(self.step, self.depths * factor)


def _steps(duration_min: float, step_min: float) -> int:
    n = duration_min / step_min
    if n < 1 or abs(n - round(n)) > 1e-9:
        raise ValueError(f"duration {duration_min} min is not a whole number of {step_min} min steps")
    return int(round(n))


def block(intensity: float, duration_min: float, step_min: float = 5.0) -> Hyetograph:
    """Constant intensity (mm/h) for the whole duration."""
    n = _steps(duration_min, step_min)
    return Hyetograph(step_min * 60.0, np.full(n, intensity * step_min / 60.0))


def chicago(idf: IDF, duration_min: float, step_min: float = 5.0, peak: float = 0.4) -> Hyetograph:
    """Keifer & Chu (1957) storm: every window centred on the peak holds the IDF depth of its duration.

    `peak` is the share of the storm before the peak (0.3 to 0.5 is usual). Each interval gets the exact
    integral of the continuous Chicago curve, so the total equals the IDF depth of the full duration.
    """
    if not 0.0 < peak < 1.0:
        raise ValueError("peak must lie strictly between 0 and 1")
    n = _steps(duration_min, step_min)
    edges = np.arange(n + 1) * step_min
    tp = peak * duration_min

    def cumulative(t: np.ndarray) -> np.ndarray:
        # Depth fallen from the start up to t: before the peak, the share r of the window of length (tp - t)/r
        # is still to come; after it, the share (1 - r) of the window (t - tp)/(1 - r) has fallen.
        before = peak * idf.depth(tp / peak) - peak * idf.depth(np.clip(tp - t, 0, None) / peak)
        after = (1 - peak) * idf.depth(np.clip(t - tp, 0, None) / (1 - peak))
        return np.where(t <= tp, before, peak * idf.depth(tp / peak) + after)

    return Hyetograph(step_min * 60.0, np.diff(cumulative(edges)))


def table(minutes: list[float], intensities: list[float], step_min: float) -> Hyetograph:
    """Observed or prescribed intensities (mm/h), each holding from its time until the next one."""
    t = np.asarray(minutes, dtype=float)
    i = np.asarray(intensities, dtype=float)
    if len(t) != len(i) or len(t) < 2 or np.any(np.diff(t) <= 0) or t[0] != 0:
        raise ValueError("table needs increasing times from 0 and one intensity per time; the last time ends the storm")
    n = _steps(t[-1], step_min)
    edges = np.arange(n + 1) * step_min
    cumulative_at_knots = np.concatenate([[0.0], np.cumsum(i[:-1] * np.diff(t) / 60.0)])
    return Hyetograph(step_min * 60.0, np.diff(np.interp(edges, t, cumulative_at_knots)))
