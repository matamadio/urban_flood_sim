"""Design rainfall from PXR-4 (Parametrized eXtreme Rain): global IDF parameters from ERA5, 1979-2018.

Courty, Wilby, Hillier & Slater (2019), Intensity-duration-frequency curves at the global scale, Environ. Res.
Lett. 14 084045; data: Zenodo 10.5281/zenodo.3351812 (v2.1.0, ODbL-1.0). On a 0.25° grid, the GEV fitted to
annual maxima of intensity (mm/h) for durations d of 1 to 360 hours has
    location mu(d) = a * d^alpha,   scale sigma(d) = b * d^beta,   shape fixed (SHAPE below),
so the T-year intensity for any duration in that range follows from four numbers per cell.

Limits, stated in every pipeline run:
* ERA5 is a ~31 km reanalysis: it smooths convective cells, so short-duration extremes are underestimated,
  often by a factor of 2-3 at 1 hour against gauges. PXR-4 is a screening fallback; a local IDF (national
  tables, gauge analysis) should replace it, which `urbanflood prepare --idf` allows.
* Durations below 1 hour are outside the record: the Sherman curve fitted here extrapolates into them.
* The fixed shape is taken as 0.114 in Coles' convention (heavy upper tail), the global mean found for daily
  rainfall by Papalexiou & Koutsoyiannis (2013), which PXR v2 adopted. It is not stored in the file; check it
  against the paper before relying on long return periods.

GSDR-IDF (Zenodo 10.5281/zenodo.18152624) was the first choice, being gauge-based, but its only release is
defective: all 4,284 regional station files are byte-identical, and so are all 2,050 single-gauge files.
"""
from __future__ import annotations

import math

import numpy as np

from ..storm import IDF
from .remote import download

SOURCE = "PXR-4 v2.1.0 (Courty et al. 2019, Zenodo 10.5281/zenodo.3351812), from ERA5 1979-2018"
LICENCE = "ODbL-1.0; generated using Copernicus Climate Change Service information"
URL = "https://zenodo.org/api/records/3351812/files/pxr4-2.1.0.nc/content"
MD5 = "ab064e9a03be2035550a1bb3ad4c4717"
SHAPE = 0.114
DURATIONS_H = (1, 2, 3, 6, 12, 24)


def gev_quantile(location: float, scale: float, return_period: float, shape: float = SHAPE) -> float:
    """The value exceeded on average once in `return_period` years (Coles' convention: shape > 0 heavy tail)."""
    y = -math.log(1 - 1 / return_period)
    if abs(shape) < 1e-9:
        return location - scale * math.log(y)
    return location + scale / shape * (y ** -shape - 1)


def cell(lat: float, lon: float) -> dict:
    """The four PXR-4 parameters of the grid cell nearest to (lat, lon), with their fit quality."""
    import netCDF4

    path = download(URL, "pxr/pxr4-2.1.0.nc", MD5)
    with netCDF4.Dataset(path) as d:
        lats, lons = np.asarray(d["latitude"][:]), np.asarray(d["longitude"][:])
        i = int(np.abs(lats - lat).argmin())
        j = int(np.abs((lons - lon + 180) % 360 - 180).argmin())
        p = {k: float(d[k][i, j]) for k in ("a", "alpha", "b", "beta", "location_r2", "scale_r2")}
    if any(math.isnan(v) for v in p.values()):
        raise RuntimeError(f"PXR-4 has no parameters at {lat}, {lon}")
    p["cell_lat"], p["cell_lon"] = float(lats[i]), float((lons[j] + 180) % 360 - 180)
    return p


def intensity(p: dict, hours, return_period: float) -> np.ndarray:
    """T-year mean intensity (mm/h) over each duration in `hours`."""
    h = np.atleast_1d(np.asarray(hours, dtype=float))
    return np.array([gev_quantile(p["a"] * d ** p["alpha"], p["b"] * d ** p["beta"], return_period) for d in h])


def fit_idf(durations_min: np.ndarray, intensities: np.ndarray) -> tuple[IDF, float]:
    """Least squares in log space for i = a/(t+b)^c, with b in [0, 60] min; returns the curve and its largest
    relative misfit at the given durations."""
    from scipy.optimize import curve_fit

    def log_i(t, log_a, b, c):
        return log_a - c * np.log(t + b)

    (log_a, b, c), _ = curve_fit(log_i, durations_min, np.log(intensities), p0=(np.log(intensities[0] * 60), 10, 0.7),
                                 bounds=([-10, 0, 0.1], [20, 60, 1.5]))
    idf = IDF(float(np.exp(log_a)), float(b), float(c))
    misfit = float(np.max(np.abs(idf.intensity(durations_min) / intensities - 1)))
    return idf, misfit


def design(lat: float, lon: float, return_period: float) -> dict:
    """PXR-4 depths for 1-24 h at the cell over (lat, lon) and the Sherman curve through them."""
    p = cell(lat, lon)
    hours = np.array(DURATIONS_H, dtype=float)
    i = intensity(p, hours, return_period)
    idf, misfit = fit_idf(hours * 60, i)
    return {
        "source": SOURCE, "licence": LICENCE, "return_period_years": return_period,
        "cell": {"lat": p["cell_lat"], "lon": p["cell_lon"], "size_deg": 0.25},
        "pxr4": {k: round(p[k], 5) for k in ("a", "alpha", "b", "beta", "location_r2", "scale_r2")},
        "shape": SHAPE,
        "depths_mm": {f"{h:g}h": round(float(v * h), 1) for h, v in zip(hours, i)},
        "idf": {"a": idf.a, "b": idf.b, "c": idf.c}, "idf_max_misfit": round(misfit, 3),
        "caveat": "ERA5 reanalysis (31 km): sub-daily extremes are low-biased; replace with a local IDF.",
    }
