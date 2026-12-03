"""Environment Agency 2D benchmark Test 4: a flood wave spreading over a flat floodplain (Néelz & Pender 2013).

Used here as a reproduction check of the engine build: the same LISFLOOD-FP inputs at 5 m as published with
LISFLOOD-FP 8.0 (Shaw et al. 2021, GMD 14, 3577; Zenodo 10.5281/zenodo.4661888, ea4.zip, CC-BY-4.0), run with
our build, against the published outputs of the same solvers at the six output points.
"""
from __future__ import annotations

import gzip
import shutil
import subprocess
from pathlib import Path

import numpy as np

from ..lisflood import find_binary
from ..results import Results
from . import fetch_zip

URL = "https://zenodo.org/records/4661888/files/ea4.zip"
MD5 = "8459ff8b657d9f59cb125b2424bac889"
SOURCE = "Zenodo 10.5281/zenodo.4661888, ea4.zip (CC-BY-4.0)"
SOLVERS = {"acc": "acceleration", "fv1": "fv1"}


def published(resolution: str, solver: str) -> dict[str, np.ndarray]:
    """Depth and speed at the output points from the published LISFLOOD-FP 8.0 run."""
    root = fetch_zip(URL, MD5, "ea4") / "ea4" / f"ea4-{resolution}" / solver
    return _read_points(root / "ea4.stage", root / "ea4.velocity")


def _read_points(stage: Path, velocity: Path) -> dict[str, np.ndarray]:
    out = {}
    for key, path in (("depth", stage), ("speed", velocity)):
        lines = path.read_text().splitlines()
        # Our build writes a header ending in "Time; ..."; the published post-processed files are bare numbers.
        start = next((k + 1 for k, line in enumerate(lines) if line.startswith("Time;")), 0)
        rows = [[float(v) for v in line.split()] for line in lines[start:] if line.strip()]
        data = np.array(rows)
        out["time"], out[key] = data[:, 0], data[:, 1:]
    return out


def run(folder: Path, solver: str, resolution: str = "5m", binary=None) -> dict[str, np.ndarray]:
    """Run the published inputs as published, with only the solver keyword added."""
    src = fetch_zip(URL, MD5, "ea4") / "ea4"
    folder.mkdir(parents=True, exist_ok=True)
    for name in ("ea4.bci", "ea4.bdy", "ea4.stage"):
        shutil.copy(src / name, folder / name)
    with gzip.open(src / f"ea4-{resolution}.dem.gz") as f:
        (folder / "ea4.dem").write_bytes(f.read())
    par = (src / "ea4.par").read_text().rstrip() + f"\n{SOLVERS[solver]}\n"
    (folder / "run.par").write_text(par)
    exe = Path(binary) if binary else find_binary()
    proc = subprocess.run([str(exe), "-v", "-dirroot", "out", "run.par"], cwd=folder, capture_output=True, text=True)
    (folder / "lisflood.log").write_text(proc.stdout + proc.stderr)
    if proc.returncode:
        raise RuntimeError(f"LISFLOOD-FP failed in {folder}")
    return _read_points(folder / "out" / "ea4.stage", folder / "out" / "ea4.velocity")


def compare(test: dict, reference: dict) -> dict:
    """Largest depth and speed differences over all points and times (test resampled on the reference times)."""
    t = reference["time"]
    out = {}
    for key in ("depth", "speed"):
        diffs = [np.interp(t, test["time"], test[key][:, g]) - reference[key][:, g] for g in range(reference[key].shape[1])]
        d = np.abs(np.array(diffs))
        out[f"max_abs_{key}_diff"] = float(d.max())
        out[f"rmse_{key}"] = float(np.sqrt(np.mean(d ** 2)))
    return out


def main(out: Path, binary=None, rerun: bool = False) -> Path:
    """Run our build on the published 5 m inputs with ACC and FV1 and compare with the published outputs."""
    import json
    from datetime import date

    from ..lisflood import engine_info

    out.mkdir(parents=True, exist_ok=True)
    pub = {s: published("5m", s) for s in ("acc", "fv1", "dg2")}
    ours = {}
    for s in SOLVERS:
        folder = out / f"{s}-5m"
        stage = folder / "out" / "ea4.stage"
        ours[s] = (_read_points(stage, stage.with_suffix(".velocity")) if stage.exists() and not rerun
                   else run(folder, s, "5m", binary))
    pairs = [("ours acc", ours["acc"], "published acc", pub["acc"]),
             ("ours fv1", ours["fv1"], "published fv1", pub["fv1"]),
             ("ours acc", ours["acc"], "published dg2", pub["dg2"]),
             ("published acc", pub["acc"], "published dg2", pub["dg2"]),
             ("published fv1", pub["fv1"], "published dg2", pub["dg2"])]
    rows = [{"test": a, "reference": b, **compare(ta, tb)} for a, ta, b, tb in pairs]
    results = {"case": "EA Test 4", "inputs": SOURCE, "date": date.today().isoformat(),
               "engine": engine_info(binary), "comparisons": rows}
    (out / "results.json").write_text(json.dumps(results, indent=2) + "\n")
    md = ["# EA Test 4: flood wave over a flat floodplain, 5 m\n",
          f"Run {results['date']} with LISFLOOD-FP {results['engine'].get('version', '?')} "
          f"({results['engine'].get('build', '?')} build) on the published inputs. References: outputs published "
          f"with LISFLOOD-FP 8.0, {SOURCE}. Depth and speed at the six output points over 5 h.\n",
          "| Test | Reference | Max depth diff (m) | Depth RMSE (m) | Max speed diff (m/s) | Speed RMSE (m/s) |",
          "|---|---|---|---|---|---|"]
    md += [f"| {r['test']} | {r['reference']} | {r['max_abs_depth_diff']:.4f} | {r['rmse_depth']:.4f} | "
           f"{r['max_abs_speed_diff']:.3f} | {r['rmse_speed']:.4f} |" for r in rows]
    (out / "report.md").write_text("\n".join(md) + "\n")
    return out / "report.md"
