"""urbanflood bench tierb: how far the global (Tier B) inputs move a result, on EA Test 8A in Glasgow.

The 8A area has a bare-earth LiDAR DTM at 2 m (the reference). The pipeline builds, on the same grid:
the Copernicus GLO-30 surface, ground-filtered, and the Overture Maps building footprints. Two measures:

1. Terrain: Tier B ground minus LiDAR, cell by cell, away from buildings (bias, RMSE, spread), and the same for
   the unfiltered GLO-30 surface, so the ground filter's gain is visible. The bias includes the datum gap
   (Ordnance Datum Newlyn vs the EGM2008 geoid) and the error of the approximate British National Grid
   transform (a few metres sideways), both small beside a 30 m pixel.
2. Flood: the 8A event (20 mm of rain in 3 minutes and a 5 m³/s culvert surge, closed edges, 8A's Manning map)
   on four inputs: LiDAR alone (the benchmark), LiDAR with Overture buildings, Tier B ground alone, Tier B ground
   with buildings. LiDAR + buildings vs Tier B + buildings isolates the terrain's effect on what a user of the
   pipeline would get; LiDAR vs LiDAR + buildings shows what the buildings do.
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import numpy as np

from .. import lisflood, raster
from ..raster import Grid, read_ascii
from ..results import Results
from . import ea8a
from .report import Variant, balance_rows, plot_gauges, run_variants, table

CRS = "EPSG:27700"


def reference() -> Grid:
    from rasterio.crs import CRS as RCRS

    dem = read_ascii(ea8a.folder() / "ea8-2m.dem")
    return Grid(dem.values, dem.xll, dem.yll, dem.cell, RCRS.from_user_input(CRS).to_wkt())


def tier_b(out: Path, rerun: bool = False) -> dict:
    """Tier B ground, surface and building mask on the 8A grid, cached as GeoTIFFs in `out`."""
    from ..pipeline import buildings as bld
    from ..pipeline.aoi import lonlat_bounds
    from ..pipeline.prepare import _terrain

    files = {k: out / f"{k}.tif" for k in ("ground", "dsm", "buildings")}
    meta_path = out / "inputs.json"
    out.mkdir(parents=True, exist_ok=True)
    if rerun or not all(p.exists() for p in files.values()) or not meta_path.exists():
        ref = reference()
        area = lonlat_bounds(ref)
        ground, dsm, meta = _terrain(area, ref, 150.0, print)
        release = bld.latest_release()
        found = bld.query(area, release)
        mask = bld.mask(found, ref)
        raster.write_geotiff(ref.like(ground), files["ground"], "Tier B ground, m EGM2008")
        raster.write_geotiff(ref.like(dsm), files["dsm"], "GLO-30 surface, m EGM2008")
        raster.write_geotiff(ref.like(mask.astype(float)), files["buildings"], "Overture buildings")
        meta = {"terrain": meta, "buildings": {"source": bld.SOURCE, "release": release, **bld.summary(found),
                                               "covered_share": round(float(mask.mean()), 4)}}
        meta_path.write_text(json.dumps(meta, indent=2) + "\n")
    grids = {k: raster.read(p) for k, p in files.items()}
    return {"ground": grids["ground"].values, "dsm": grids["dsm"].values,
            "buildings": np.nan_to_num(grids["buildings"].values) != 0, "meta": json.loads(meta_path.read_text())}


def terrain_stats(test: np.ndarray, ref: np.ndarray, where: np.ndarray) -> dict:
    d = (test - ref)[where & ~np.isnan(test) & ~np.isnan(ref)]
    return {"cells": int(d.size), "bias_m": float(d.mean()), "rmse_m": float(np.sqrt(np.mean(d ** 2))),
            "std_m": float(d.std()), "p95_abs_m": float(np.percentile(np.abs(d - d.mean()), 95)),
            "correlation": float(np.corrcoef(test[where], ref[where])[0, 1])}


def variants(inputs: dict, gpu: bool) -> list[Variant]:
    ref = reference()

    def make(ground: np.ndarray, with_buildings: bool):
        def build():
            s = ea8a.setup("2m", "acc", 0.85, gpu)
            s.dem = ref.like(ground)
            s.buildings = inputs["buildings"] if with_buildings else None
            return s
        return build

    return [
        Variant("lidar", "LiDAR DTM (the 8A benchmark)", make(ref.values, False)),
        Variant("lidar-bld", "LiDAR DTM + Overture buildings", make(ref.values, True)),
        Variant("tierb", "Tier B ground", make(inputs["ground"], False)),
        Variant("tierb-bld", "Tier B ground + Overture buildings (the pipeline)", make(inputs["ground"], True)),
    ]


def main(out: Path, gpu: bool = False, binary=None, rerun: bool = False) -> Path:
    out.mkdir(parents=True, exist_ok=True)
    inputs = tier_b(out / "inputs", rerun)
    ref = reference().values
    open_ground = ~inputs["buildings"]
    stats = {"tier_b_ground": terrain_stats(inputs["ground"], ref, open_ground),
             "glo30_surface": terrain_stats(inputs["dsm"], ref, open_ground)}
    vs = variants(inputs, gpu)
    infos = run_variants(vs, out, binary, rerun)
    ok = {n for n, i in infos.items() if i["ok"]}
    labels = {v.name: v.label for v in vs}
    results: dict = {"case": "Tier B inputs on EA Test 8A", "date": date.today().isoformat(),
                     "engine": lisflood.engine_info(binary), "inputs": inputs["meta"], "terrain": stats,
                     "runs": infos, "comparisons": {}}
    t, b = stats["tier_b_ground"], stats["glo30_surface"]
    md = ["# Tier B inputs against LiDAR: EA Test 8A, Glasgow\n",
          f"Run {results['date']} with LiDAR from {ea8a.SOURCE}; Tier B terrain from Copernicus GLO-30 "
          f"(ground filter window {inputs['meta']['terrain']['ground_filter']['window_m']} m); buildings from "
          f"Overture {inputs['meta']['buildings']['release']} ({inputs['meta']['buildings']['count']} footprints, "
          f"{inputs['meta']['buildings']['covered_share']:.1%} of the area). Method: "
          "`src/urbanflood/benchmarks/tierb.py`.\n",
          "## Terrain, away from buildings\n",
          table([{"layer": "Tier B ground (filtered)", **t}, {"layer": "GLO-30 surface (unfiltered)", **b}],
                [("layer", "Layer", ""), ("bias_m", "Bias (m)", "+.2f"), ("rmse_m", "RMSE (m)", ".2f"),
                 ("std_m", "Spread (m)", ".2f"), ("p95_abs_m", "95% of |error − bias| below (m)", ".2f"),
                 ("correlation", "Correlation", ".3f")]),
          "\nThe bias includes the gap between Ordnance Datum Newlyn and the EGM2008 geoid. Depths in a closed "
          "domain do not depend on it; the spread is the error that moves water.\n",
          "## Water balance and cost\n",
          table(balance_rows(out, infos), [("variant", "Run", ""), ("wall_s", "Wall time (s)", ".0f"),
                                          ("in_m3", "Rain + inflow (m³)", ".0f"),
                                          ("residual_pct", "Residual (%)", "+.3f")])]
    pairs = [("lidar-bld", "lidar"), ("tierb", "lidar"), ("tierb-bld", "lidar-bld"), ("tierb-bld", "lidar")]
    for test, refname in pairs:
        if test not in ok or refname not in ok:
            continue
        a = read_ascii(out / test / "out" / "res.max").values
        r = read_ascii(out / refname / "out" / "res.max").values
        m = ea8a.compare_maps(a, r)
        rows = ea8a.compare_gauges(Results(out / test).gauges(), Results(out / refname).gauges())
        results["comparisons"][f"{test} vs {refname}"] = {"max_depth_map": m, "gauges": rows}
        md.append(f"\n## {labels[test]} vs {labels[refname]}\n")
        md.append(f"Maximum depth map: RMSE {m['max_depth_rmse_m']:.3f} m over cells wet in either run; area "
                  f"deeper than 0.1 m: critical success index {m['csi_over_0.1m']:.2f}, area ratio "
                  f"{m['area_ratio']:.2f}.\n")
        md.append(table(rows, [("gauge", "Point", "d"), ("peak_depth_ref_m", "Peak depth, ref (m)", ".3f"),
                               ("peak_depth_diff_m", "Peak depth diff (m)", "+.3f"),
                               ("peak_time_diff_min", "Peak time diff (min)", "+.1f")]))
    series = {n: Results(out / n).gauges() for n in ok}
    if series:
        plot_gauges(series, labels, out / "gauges.png", "Tier B vs LiDAR on EA 8A: depth at the output points")
        md.append("\n![Depth at the output points](gauges.png)\n")
    _plot_maps(out, ok, labels)
    md.append("\n![Maximum depth](max_depth.png)\n")
    (out / "results.json").write_text(json.dumps(results, indent=2, default=float) + "\n")
    (out / "report.md").write_text("\n".join(md))
    return out / "report.md"


def _plot_maps(out: Path, ok: set[str], labels: dict[str, str]) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    names = [n for n in ("lidar", "lidar-bld", "tierb", "tierb-bld") if n in ok]
    fig, axes = plt.subplots(len(names), 1, figsize=(9, 2.4 * len(names)), constrained_layout=True)
    for ax, n in zip(np.atleast_1d(axes), names):
        d = read_ascii(out / n / "out" / "res.max").values
        im = ax.imshow(np.where(d > 0.01, d, np.nan), cmap="Blues", vmin=0, vmax=1.0)
        ax.set_title(labels[n], fontsize=9)
        ax.set_xticks([]), ax.set_yticks([])
    fig.colorbar(im, ax=axes, label="maximum depth (m)", shrink=0.8)
    fig.savefig(out / "max_depth.png", dpi=110)
    plt.close(fig)
