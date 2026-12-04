"""Design rainfall from BURGER v1.0: global sub-daily IDF from rain gauges (Fathom).

Hoch et al. (2025), Water Resources Research; data: Zenodo 10.5281/zenodo.15473689. The file is not downloaded:
its licence (CC BY-NC-SA 4.0) is non-commercial, so it is read from a local copy given with --rainfall-file.

Layout of BURGER_1.0.nc (checked on the released file):
* a 0.1° WGS 84 grid, 1800 x 3600, latitude north to south (89.95 ... -89.95), longitude -179.95 ... 179.95;
* one int16 variable per duration and return period, named "{d}hr_{T}yr", mean intensity in mm/h with
  scale_factor 0.01 and _FillValue -9999, for d = 1, 3, 6, 12, 24 h and T = 2 ... 10,000 years;
* land only: sea and some coastal cells are filled.

Method (file attribute `method`): SMEV (simplified metastatistical extreme value, Marra et al. 2019) parameters
fitted at GSDR gauges and regionalised worldwide by multivariate regression. Being gauge-based and sub-daily, it
does not share ERA5's smoothing of convective peaks, which leaves PXR-4 low-biased at 1 h.

Limits:
* No duration below 1 h: the Sherman curve extrapolates into them.
* Return periods between stored ones are interpolated linearly in the Gumbel reduced variate; outside 2-10,000
  years they are refused.
* Where the cell over the area is filled (often on a coast), the nearest valid cell within MAX_CELLS cells is
  used, and its distance is recorded.
* Regionalised values carry the regression's error, largest far from gauges (much of Africa, central Asia).
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from pathlib import Path

import numpy as np

from .rainfall import fit_idf

SOURCE = "BURGER v1.0 (Hoch et al. 2025, Fathom; Zenodo 10.5281/zenodo.15473689), SMEV regionalised from GSDR gauges"
LICENCE = "CC BY-NC-SA 4.0 (non-commercial, share alike)"
DURATIONS_H = (1, 3, 6, 12, 24)
CELL_DEG = 0.1
MAX_CELLS = 3            # nearest valid cell searched within 3 cells (about 30 km)
SATURATED = 32767        # int16 ceiling: 327.67 mm/h once scaled
_NAME = re.compile(r"^(\d+)hr_(\d+)yr$")


def layers(d) -> tuple[list[int], list[int]]:
    """Durations (h) and return periods (years) stored in an open BURGER dataset."""
    found = [tuple(int(g) for g in m.groups()) for m in map(_NAME.match, d.variables) if m]
    return sorted({h for h, _ in found}), sorted({t for _, t in found})


def _gumbel(t: float) -> float:
    return -math.log(-math.log(1 - 1 / t))


def _bracket(periods: list[int], t: float) -> tuple[int, int, float]:
    """The stored return periods around `t` and the weight of the upper one."""
    if t in periods:
        return int(t), int(t), 0.0
    if not periods[0] < t < periods[-1]:
        raise ValueError(f"BURGER covers return periods {periods[0]}-{periods[-1]} years, not {t:g}")
    hi = next(p for p in periods if p > t)
    lo = periods[periods.index(hi) - 1]
    return lo, hi, (_gumbel(t) - _gumbel(lo)) / (_gumbel(hi) - _gumbel(lo))


def _raw(d, name: str, i0: int, i1: int, j0: int, j1: int) -> np.ndarray:
    """Unscaled int16 window, fill as -1 (no automatic masking or scaling)."""
    v = d[name]
    v.set_auto_maskandscale(False)
    w = np.asarray(v[i0:i1, j0:j1]).astype(np.int32)
    fill = int(getattr(v, "_FillValue", -9999))
    return np.where(w == fill, -1, w)


def cell(path: Path, lat: float, lon: float, return_period: float) -> dict:
    """T-year intensities (mm/h) for every stored duration at the valid cell nearest to (lat, lon)."""
    import netCDF4

    with netCDF4.Dataset(path) as d:
        hours, periods = layers(d)
        if not hours:
            raise RuntimeError(f"{path} has no '<d>hr_<T>yr' variables: not a BURGER file")
        lo, hi, w = _bracket(periods, return_period)
        lats, lons = np.asarray(d["lat"][:], float), np.asarray(d["lon"][:], float)
        i = int(np.abs(lats - lat).argmin())
        j = int(np.abs((lons - lon + 180) % 360 - 180).argmin())
        i0, i1 = max(0, i - MAX_CELLS), min(len(lats), i + MAX_CELLS + 1)
        j0, j1 = max(0, j - MAX_CELLS), min(len(lons), j + MAX_CELLS + 1)
        lo_w = {h: _raw(d, f"{h}hr_{lo}yr", i0, i1, j0, j1) for h in hours}
        hi_w = lo_w if hi == lo else {h: _raw(d, f"{h}hr_{hi}yr", i0, i1, j0, j1) for h in hours}
        scale = float(getattr(d[f"{hours[0]}hr_{lo}yr"], "scale_factor", 1.0))
        valid = np.all([(lo_w[h] >= 0) & (hi_w[h] >= 0) for h in hours], axis=0)
        if not valid.any():
            raise RuntimeError(f"BURGER has no data within {MAX_CELLS} cells of {lat}, {lon}")
        ii, jj = np.nonzero(valid)
        km = np.hypot((lats[i0 + ii] - lat) * 110.6,
                      ((lons[j0 + jj] - lon + 180) % 360 - 180) * 111.3 * math.cos(math.radians(lat)))
        k = int(km.argmin())
        r, c = ii[k], jj[k]
        lo_v = np.array([lo_w[h][r, c] for h in hours], float)
        hi_v = np.array([hi_w[h][r, c] for h in hours], float)
        meta = {k: d.getncattr(k) for k in ("name", "version", "license", "method", "date") if k in d.ncattrs()}
    if (lo_v >= SATURATED).any() or (hi_v >= SATURATED).any():
        raise RuntimeError(f"BURGER is saturated (int16 ceiling) at {lat}, {lon}")
    return {"hours": np.array(hours, float), "mm_h": (lo_v + w * (hi_v - lo_v)) * scale,
            "cell_lat": float(lats[i0 + r]), "cell_lon": float((lons[j0 + c] + 180) % 360 - 180),
            "distance_km": round(float(km[k]), 1), "bracket_years": [lo, hi], "file": meta}


def checksum(path: Path) -> str:
    """SHA-256 of the file, cached by path, size and modification time (the file is about 1 GB)."""
    from ..benchmarks import cache_dir

    path = Path(path).resolve()
    st = path.stat()
    key = f"{path}|{st.st_size}|{st.st_mtime_ns}"
    store = cache_dir() / "checksums.json"
    known = json.loads(store.read_text()) if store.exists() else {}
    if key not in known:
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for block in iter(lambda: f.read(1 << 24), b""):
                h.update(block)
        known[key] = h.hexdigest()
        store.write_text(json.dumps(known, indent=1))
    return known[key]


def design(lat: float, lon: float, return_period: float, path: Path) -> dict:
    """BURGER depths for 1-24 h at the valid cell nearest (lat, lon) and the Sherman curve through them,
    in the same shape as rainfall.design()."""
    path = Path(path)
    p = cell(path, lat, lon, return_period)
    hours, i = p["hours"], p["mm_h"]
    if not (np.all(np.diff(i) < 0) and np.all(np.diff(i * hours) > 0)):
        raise RuntimeError(f"BURGER intensities at {lat}, {lon} are not a valid IDF: {i}")
    idf, misfit = fit_idf(hours * 60, i)
    out = {
        "source": SOURCE, "licence": LICENCE, "return_period_years": return_period,
        "cell": {"lat": p["cell_lat"], "lon": p["cell_lon"], "size_deg": CELL_DEG, "distance_km": p["distance_km"]},
        "file": {"path": str(path), "sha256": checksum(path), **p["file"]},
        "depths_mm": {f"{h:g}h": round(float(v * h), 1) for h, v in zip(hours, i)},
        "idf": {"a": idf.a, "b": idf.b, "c": idf.c}, "idf_max_misfit": round(misfit, 3),
        "caveat": "Regionalised from gauges (SMEV); below 1 h the curve extrapolates. Non-commercial licence.",
    }
    if p["bracket_years"][0] != p["bracket_years"][1]:
        out["interpolated_between_years"] = p["bracket_years"]
    return out
