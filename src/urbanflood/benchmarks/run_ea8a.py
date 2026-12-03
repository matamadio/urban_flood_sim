"""urbanflood bench ea8a: run EA Test 8A variants and write the report."""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import numpy as np

from .. import lisflood
from ..raster import read_ascii
from ..results import Results
from . import ea8a
from .report import Variant, balance_rows, plot_gauges, run_variants, table

GAUGE_COLUMNS = [
    ("gauge", "Point", "d"), ("peak_depth_ref_m", "Peak depth, ref (m)", ".3f"),
    ("peak_depth_diff_m", "Peak depth diff (m)", "+.3f"), ("peak_time_diff_min", "Peak time diff (min)", "+.1f"),
    ("depth_rmse_m", "Depth RMSE (m)", ".3f"), ("peak_speed_ref_ms", "Peak speed, ref (m/s)", ".2f"),
    ("peak_speed_diff_ms", "Peak speed diff (m/s)", "+.2f"),
]


def variants(gpu: bool, fine: bool) -> list[Variant]:
    out = [
        Variant("acc-2m", "local inertial θ 0.85, 2 m (the tool's default)", lambda: ea8a.setup("2m", "acc", 0.85, gpu)),
        Variant("fv1-2m", "FV1 full shallow water, 2 m (reference)", lambda: ea8a.setup("2m", "fv1", gpu=gpu)),
        Variant("acc-2m-theta1", "local inertial θ 1 (LISFLOOD-FP default), 2 m",
                lambda: ea8a.setup("2m", "acc", 1.0, gpu)),
    ]
    if fine:
        out.append(Variant("acc-0.5m", "local inertial θ 0.85, 0.5 m", lambda: ea8a.setup("0.5m", "acc", 0.85, gpu)))
    return out


def main(out: Path, gpu: bool = False, fine: bool = True, binary=None, rerun: bool = False) -> Path:
    out.mkdir(parents=True, exist_ok=True)
    vs = variants(gpu, fine)
    infos = run_variants(vs, out, binary, rerun)
    ok = {n: i for n, i in infos.items() if i["ok"]}
    labels = {v.name: v.label for v in vs}
    series = {n: Results(out / n).gauges() for n in ok}
    results: dict = {"case": "EA Test 8A", "inputs": ea8a.SOURCE, "date": date.today().isoformat(),
                     "engine": lisflood.engine_info(binary), "runs": infos, "comparisons": {}}
    md = [f"# EA Test 8A: rainfall and point source in Glasgow\n",
          f"Run {results['date']} with LISFLOOD-FP {results['engine'].get('version', '?')} "
          f"({results['engine'].get('build', '?')} build). Inputs: {ea8a.SOURCE}.\n",
          "There is no exact solution. The local inertial scheme the tool uses is compared with LISFLOOD-FP's "
          "full shallow water solver (FV1) on the same 2 m grid"
          + (", and with itself at 0.5 m" if "acc-0.5m" in ok else " (the 0.5 m run was not made; see --coarse-only)")
          + ". Differences are test minus reference.\n",
          "## Water balance and cost\n",
          table(balance_rows(out, infos), [("variant", "Run", ""), ("cells", "Cells", "d"), ("wall_s", "Wall time (s)", ".0f"),
                                          ("in_m3", "Rain + inflow (m³)", ".0f"), ("stored_m3", "Stored at 5 h (m³)", ".0f"),
                                          ("residual_pct", "Residual (%)", "+.3f")])]
    pairs = [("acc-2m", "fv1-2m"), ("acc-2m-theta1", "fv1-2m"), ("acc-2m", "acc-0.5m")]
    for test, ref in pairs:
        if test not in ok or ref not in ok:
            continue
        rows = ea8a.compare_gauges(series[test], series[ref])
        comp = {"gauges": rows}
        a = read_ascii(out / test / "out" / "res.max").values
        b = read_ascii(out / ref / "out" / "res.max").values
        if a.shape == b.shape:
            comp["max_depth_map"] = ea8a.compare_maps(a, b)
        results["comparisons"][f"{test} vs {ref}"] = comp
        md.append(f"\n## {labels[test]} vs {labels[ref]}\n")
        md.append(table(rows, GAUGE_COLUMNS))
        if "max_depth_map" in comp:
            m = comp["max_depth_map"]
            md.append(f"\nMaximum depth map: RMSE {m['max_depth_rmse_m']:.3f} m over cells wet in either run; "
                      f"area deeper than 0.1 m matches with a critical success index of {m['csi_over_0.1m']:.3f} "
                      f"(area ratio {m['area_ratio']:.3f}).\n")
    if series:
        plot_gauges(series, labels, out / "gauges.png", "EA Test 8A: depth at the output points")
        md.append("\n![Depth at the output points](gauges.png)\n")
    (out / "results.json").write_text(json.dumps(results, indent=2, default=float) + "\n")
    (out / "report.md").write_text("\n".join(md))
    return out / "report.md"
