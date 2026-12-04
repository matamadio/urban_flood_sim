"""Build a runnable scenario for any urban area from global open data (Tier B), with local overrides (Tier A).

    terrain     Copernicus GLO-30 DSM, ground-filtered where WorldCover says built-up or trees   (or --dem)
    buildings   Overture Maps footprints, as walls whose roofs drain to the street             (or --buildings)
    surface     ESA WorldCover classes -> Manning's n and runoff share
    rainfall    PXR-4 design IDF at the area's 0.25° cell -> Chicago storm                     (or --idf)

The output folder holds the rasters on one UTM grid, the footprints, scenario.toml for `urbanflood run`, and
sources.json with every source, version, URL, licence and parameter used, so a run can be traced and credited.
"""
from __future__ import annotations

import json
import math
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from .. import __version__, raster
from ..raster import Grid
from . import buildings as bld
from . import burger, landcover, rainfall, terrain
from .aoi import Area, transform_of

ROOF_RUNOFF = 0.95   # roofs are impervious and drained to the street (rational coefficient for roofs)


def _fill_nearest(values: np.ndarray) -> np.ndarray:
    from scipy.ndimage import distance_transform_edt

    gaps = np.isnan(values)
    if not gaps.any():
        return values
    if gaps.all():
        raise RuntimeError("the terrain has no data over the area")
    _, (r, c) = distance_transform_edt(gaps, return_indices=True)
    return values[r, c]


def _terrain(area: Area, grid: Grid, window_m: float, log) -> tuple[np.ndarray, np.ndarray, dict]:
    """Ground and raw DSM on the model grid, from GLO-30 over a padded box."""
    padded = area.padded(0.01)
    dsm, transform, urls = terrain.read_native(padded)
    log(f"GLO-30: {len(urls)} tile(s), {dsm.shape[1]} x {dsm.shape[0]} pixels")
    lat = math.radians((area.south + area.north) / 2)
    px_m = 0.5 * (abs(transform.a) * 111_320 * math.cos(lat) + abs(transform.e) * 110_574)
    window = max(3, int(round(window_m / px_m)) | 1)
    classes, wc_urls = landcover.read_to(transform, dsm.shape, "EPSG:4326", padded, resampling="mode")
    not_ground = (classes == landcover.BUILT) | (classes == landcover.TREES)
    ground = terrain.ground_filter(dsm, not_ground, window)
    meta = {
        "source": terrain.SOURCE, "licence": terrain.LICENCE, "tiles": urls, "vertical_datum": "EGM2008 geoid",
        "native_pixel_m": round(px_m, 1),
        "ground_filter": {"method": "morphological opening (Zhang et al. 2003) where WorldCover is built-up or trees",
                          "window_m": round(window * px_m), "window_px": window,
                          "filtered_share": round(float(not_ground.mean()), 3), "worldcover_tiles": wc_urls},
    }
    return (_fill_nearest(terrain.to_grid(ground, transform, grid)),
            _fill_nearest(terrain.to_grid(dsm, transform, grid)), meta)


def prepare(area: Area, out: Path, *, cell: float = 2.0, return_period: float = 100.0, duration_min: float = 60,
            step_min: float = 5.0, peak: float = 0.4, run_hours: float | None = None, idf: tuple | None = None,
            dem: Path | None = None, buildings_path: Path | None = None, window_m: float = 150.0,
            release: str | None = None, rainfall_source: str | None = None, rainfall_file: Path | None = None,
            log=print) -> Path:
    """Write the inputs and scenario.toml for `area` into `out`; returns the scenario path.

    Rainfall: `idf` wins; otherwise `rainfall_source` "burger" (needs `rainfall_file`) or "pxr4". Left as None,
    it is BURGER when a file is given and PXR-4 when not."""
    source = rainfall_source or ("burger" if rainfall_file else "pxr4")
    if source not in ("burger", "pxr4"):
        raise ValueError(f"unknown rainfall source {source!r}: burger or pxr4")
    if idf is None and source == "burger" and rainfall_file is None:
        raise ValueError("BURGER is not downloadable (non-commercial licence): give its file with --rainfall-file")
    out.mkdir(parents=True, exist_ok=True)
    grid = area.grid(cell)
    rows, cols = grid.shape
    log(f"Grid: {cols} x {rows} cells of {cell:g} m in {area.utm}")
    sources: dict = {"urbanflood": __version__, "created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                     "bbox_wgs84": [area.west, area.south, area.east, area.north], "crs": area.utm,
                     "cell_m": cell, "shape": [rows, cols]}

    # Surface
    classes, urls = landcover.read(grid, area, resampling="nearest" if cell < 10 else "mode")
    manning, runoff = landcover.parameters(classes)
    sources["landcover"] = {"source": landcover.SOURCE, "licence": landcover.LICENCE, "tiles": urls,
                            "classes": {str(k): {"name": v[0], "manning": v[1], "runoff": v[2], "share":
                                                 round(float((classes == k).mean()), 4)}
                                        for k, v in landcover.CLASSES.items() if (classes == k).any()}}
    log(f"WorldCover: {len(urls)} tile(s); built-up {float((classes == landcover.BUILT).mean()):.0%} of the area")

    # Terrain
    if dem is not None:
        from rasterio.transform import from_origin
        from rasterio.warp import Resampling, reproject

        local = raster.read(dem)
        ground = np.full(grid.shape, np.nan)
        lr, _ = local.shape
        reproject(local.values, ground, src_transform=from_origin(local.xll, local.yll + lr * local.cell, local.cell,
                  local.cell), src_crs=local.crs, dst_transform=transform_of(grid), dst_crs=grid.crs,
                  resampling=Resampling.bilinear, src_nodata=np.nan, dst_nodata=np.nan)
        if np.isnan(ground).mean() > 0.01:
            raise RuntimeError(f"{dem} leaves {np.isnan(ground).mean():.0%} of the area without data")
        ground = _fill_nearest(ground)
        sources["terrain"] = {"source": f"local DEM {dem.name}", "licence": "as supplied", "tier": "A"}
    else:
        ground, dsm, sources["terrain"] = _terrain(area, grid, window_m, log)
        sources["terrain"]["tier"] = "B"
        raster.write_geotiff(grid.like(dsm), out / "dsm.tif", "Copernicus GLO-30 surface (unfiltered), m EGM2008")
    raster.write_geotiff(grid.like(ground), out / "dem.tif", "ground elevation, m")

    # Buildings
    if buildings_path is not None:
        mask = np.nan_to_num(raster.read(buildings_path).values) != 0
        sources["buildings"] = {"source": f"local mask {buildings_path.name}", "licence": "as supplied", "tier": "A"}
    else:
        release = release or bld.latest_release()
        found = bld.query(area, release)
        mask = bld.mask(found, grid)
        bld.write_geojson(found, out / "buildings.geojson")
        sources["buildings"] = {"source": bld.SOURCE, "release": release, "licence": bld.LICENCE, "tier": "B",
                                **bld.summary(found)}
        log(f"Overture {release}: {len(found)} buildings")
    sources["buildings"]["covered_share"] = round(float(mask.mean()), 4)
    raster.write_geotiff(grid.like(mask.astype(float)), out / "buildings.tif", "1 where a building stands")
    runoff = np.where(mask, ROOF_RUNOFF, runoff)
    raster.write_geotiff(grid.like(classes.astype(float)), out / "landcover.tif", "ESA WorldCover 2021 class")
    raster.write_geotiff(grid.like((classes == landcover.WATER).astype(float)), out / "permanent_water.tif",
                         "1 where WorldCover maps permanent water (rivers, lakes, sea)")
    raster.write_geotiff(grid.like(manning), out / "manning.tif", "Manning's n, s/m^(1/3)")
    raster.write_geotiff(grid.like(runoff), out / "runoff.tif", "share of rain that runs off")
    sources["surface"] = {"roof_runoff": ROOF_RUNOFF,
                          "note": "Manning's n after Chow (1959), runoff shares after ASCE & WEF (1992); uncalibrated"}

    # Rainfall
    lat, lon = (area.south + area.north) / 2, (area.west + area.east) / 2
    if idf is not None:
        a, b, c = idf
        sources["rainfall"] = {"source": "user IDF", "tier": "A", "idf": {"a": a, "b": b, "c": c},
                               "return_period_years": return_period}
    elif source == "burger":
        design = burger.design(lat, lon, return_period, Path(rainfall_file))
        a, b, c = (design["idf"][k] for k in "abc")
        sources["rainfall"] = {**design, "tier": "B"}
        log(f"BURGER {return_period:g}-year depths: {design['depths_mm']} (cell {design['cell']['distance_km']} km "
            f"away; licence {burger.LICENCE})")
    else:
        design = rainfall.design(lat, lon, return_period)
        a, b, c = (design["idf"][k] for k in "abc")
        sources["rainfall"] = {**design, "tier": "B"}
        log(f"PXR-4 {return_period:g}-year depths: {design['depths_mm']} (ERA5-based, low-biased at short durations)")
    from ..storm import IDF, chicago

    storm = chicago(IDF(a, b, c), duration_min, step_min, peak)
    sources["rainfall"]["storm"] = {"type": "chicago", "duration_min": duration_min, "step_min": step_min,
                                    "peak": peak, "total_mm": round(storm.total, 2),
                                    "peak_mm_h": round(storm.peak_intensity, 1)}
    (out / "sources.json").write_text(json.dumps(sources, indent=2) + "\n")

    hours = run_hours or max(2.0, 2 * duration_min / 60)
    text = f'''# Prepared by `urbanflood prepare` from global open data; provenance and licences in sources.json.
# Bbox {area.west}, {area.south}, {area.east}, {area.north} (WGS 84); grid {cols} x {rows} cells of {cell:g} m, {area.utm}.
name = "{out.name}"

[domain]
dem = "dem.tif"
buildings = "buildings.tif"
permanent_water = "permanent_water.tif"   # rivers, lakes, sea: not counted as flooded in the summary
free_edges = ["N", "E", "S", "W"]   # water leaves across every edge of the box

[surface]
manning = "manning.tif"
runoff = "runoff.tif"

[storm]
type = "chicago"
idf = {{ a = {a:.6g}, b = {b:.6g}, c = {c:.6g} }}   # {sources["rainfall"]["source"]}, {return_period:g}-year
duration_min = {duration_min:g}
step_min = {step_min:g}
peak = {peak:g}

[run]
duration_h = {hours:g}
save_every_min = 10
gpu = false
'''
    path = out / "scenario.toml"
    path.write_text(text)
    return path
