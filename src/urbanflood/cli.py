"""urbanflood prepare --bbox W,S,E,N --out DIR · run <scenario.toml> · storm <scenario.toml> · bench ea4|ea8a|tierb"""
from __future__ import annotations

import argparse
import json
import platform
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

from . import __version__, lisflood
from .results import Results, balance_verdict
from .scenario import Scenario


def run_scenario(sc: Scenario | str | Path, out: Path, gpu: bool | None = None, binary: str | Path | None = None,
                 log=print) -> tuple[dict, lisflood.Run]:
    """Write the engine inputs of a scenario into `out`/engine, run LISFLOOD-FP, export `out`/results/*.tif and
    write `out`/manifest.json; returns the manifest and the engine run. Used by `urbanflood run` and by callers
    that embed the model (MasterMind)."""
    sc = sc if isinstance(sc, Scenario) else Scenario.load(sc)
    setup = sc.setup(gpu)
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    engine = out / "engine"
    par = lisflood.write(setup, engine)
    shutil.copy(sc.path, out / "scenario.toml")
    started = datetime.now(timezone.utc)
    log(f"Running {sc.name}: {setup.dem.shape[1]} x {setup.dem.shape[0]} cells of {setup.dem.cell:g} m, "
        f"{setup.rain.total:.1f} mm storm, {'GPU' if setup.gpu else 'CPU'}")
    result = lisflood.run(par, binary)
    manifest = {
        "scenario": sc.name,
        "urbanflood": __version__,
        "engine": lisflood.engine_info(binary),
        "solver": {"scheme": "local inertial (acceleration)", "theta": setup.theta, "gpu": setup.gpu},
        "inputs_sha256": sc.checksums(),
        "storm": {"total_mm": setup.rain.total, "peak_mm_h": setup.rain.peak_intensity,
                  "duration_min": setup.rain.duration / 60},
        "effective_rain_m3": float(lisflood.effective_rain(setup).sum() / 1000 * setup.dem.cell_area),
        "started_utc": started.isoformat(timespec="seconds"),
        "wall_seconds": round(result.seconds, 2),
        "returncode": result.returncode,
        "host": platform.node(),
    }
    if result.ok():
        res = Results(engine, setup.dem.crs)
        manifest["outputs"] = [p.name for p in res.export(out / "results")]
        manifest["missing_outputs"] = res.missing(setup.gpu)
        manifest["summary"] = res.summary(permanent_water=sc.permanent_water())
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return manifest, result


def cmd_storm(args: argparse.Namespace) -> int:
    h = Scenario.load(args.scenario).hyetograph()
    print(f"# {h.total:.2f} mm in {h.duration / 60:g} min, peak {h.peak_intensity:.1f} mm/h")
    print("start_min\tdepth_mm\tintensity_mm_h")
    for k, d in enumerate(h.depths):
        print(f"{k * h.step / 60:g}\t{d:.3f}\t{d * 3600 / h.step:.2f}")
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    sc = Scenario.load(args.scenario)
    gpu = True if args.gpu else False if args.cpu else None
    out = Path(args.out or Path("runs") / f"{sc.name}-{datetime.now():%Y%m%d-%H%M%S}")
    if out.exists() and any(out.iterdir()):
        print(f"{out} is not empty", file=sys.stderr)
        return 2
    manifest, result = run_scenario(sc, out, gpu, args.binary)
    print(json.dumps(manifest.get("summary", {}), indent=2))
    if "summary" in manifest:
        ok, why = balance_verdict(manifest["summary"]["water_balance"])
        print(f"Water balance: {why}" if ok else f"WARNING: {why}; do not use these results", file=sys.stderr)
    for name, why in manifest.get("missing_outputs", {}).items():
        print(f"No {name}.tif: {why}", file=sys.stderr)
    print(f"{'Done' if result.ok() else 'FAILED'} in {result.seconds:.1f} s -> {out}")
    if not result.ok():
        print(result.log[-3000:], file=sys.stderr)
    return 0 if result.ok() else 1


def cmd_prepare(args: argparse.Namespace) -> int:
    from .pipeline.aoi import Area
    from .pipeline.prepare import prepare

    idf = tuple(float(v) for v in args.idf.split(",")) if args.idf else None
    if idf is not None and len(idf) != 3:
        print("--idf takes a,b,c of i = a/(t+b)^c (mm/h, t in minutes)", file=sys.stderr)
        return 2
    path = prepare(Area.parse(args.bbox), Path(args.out), cell=args.cell, return_period=args.return_period,
                   duration_min=args.duration, idf=idf, dem=Path(args.dem) if args.dem else None,
                   buildings_path=Path(args.buildings) if args.buildings else None, release=args.overture_release,
                   rainfall_source=args.rainfall, rainfall_file=Path(args.rainfall_file) if args.rainfall_file else None)
    print(f"Scenario ready: urbanflood run {path}")
    return 0


def cmd_bench(args: argparse.Namespace) -> int:
    from .benchmarks import ea4, run_ea8a, tierb

    out = Path(args.out or f"benchmarks/{args.case}")
    if args.case == "ea4":
        report = ea4.main(out, binary=args.binary, rerun=args.rerun)
    elif args.case == "tierb":
        report = tierb.main(out, gpu=args.gpu, binary=args.binary, rerun=args.rerun)
    else:
        report = run_ea8a.main(out, gpu=args.gpu, fine=not args.coarse_only, binary=args.binary, rerun=args.rerun)
    print(report.read_text())
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="urbanflood", description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    pr = sub.add_parser("prepare", help="build a scenario for an area from global open data")
    pr.add_argument("--bbox", required=True, help="west,south,east,north in degrees (WGS 84)")
    pr.add_argument("--out", required=True)
    pr.add_argument("--cell", type=float, default=2.0, help="model cell size, m (default 2)")
    pr.add_argument("--return-period", type=float, default=100.0, help="years (default 100)")
    pr.add_argument("--duration", type=float, default=60.0, help="storm duration, min (default 60)")
    pr.add_argument("--idf", help="local IDF a,b,c of i = a/(t+b)^c, mm/h and minutes; replaces the global source")
    pr.add_argument("--rainfall", choices=["burger", "pxr4"],
                    help="global design rainfall (default: burger when --rainfall-file is given, else pxr4)")
    pr.add_argument("--rainfall-file", help="local BURGER_1.0.nc (not downloadable: CC BY-NC-SA 4.0)")
    pr.add_argument("--dem", help="local bare-earth DEM (GeoTIFF, metric CRS); replaces GLO-30")
    pr.add_argument("--buildings", help="local building mask raster; replaces Overture")
    pr.add_argument("--overture-release", help="default: the latest")
    pr.set_defaults(func=cmd_prepare)
    r = sub.add_parser("run", help="run a scenario and export GeoTIFFs, summary and manifest")
    r.add_argument("scenario")
    r.add_argument("--out")
    r.add_argument("--binary", help="LISFLOOD-FP executable (default: engine/bin/lisflood or $LISFLOOD_BIN)")
    g = r.add_mutually_exclusive_group()
    g.add_argument("--gpu", action="store_true", help="use the CUDA solver whatever the scenario says")
    g.add_argument("--cpu", action="store_true", help="use the CPU solver whatever the scenario says")
    r.set_defaults(func=cmd_run)
    s = sub.add_parser("storm", help="print the scenario's hyetograph")
    s.add_argument("scenario")
    s.set_defaults(func=cmd_storm)
    b = sub.add_parser("bench", help="run a published benchmark and write its report")
    b.add_argument("case", choices=["ea4", "ea8a", "tierb"])
    b.add_argument("--out", help="default: benchmarks/<case>")
    b.add_argument("--gpu", action="store_true")
    b.add_argument("--coarse-only", action="store_true", help="skip the 0.5 m run (1.5 M cells)")
    b.add_argument("--rerun", action="store_true", help="run again variants already in --out")
    b.add_argument("--binary")
    b.set_defaults(func=cmd_bench)
    args = p.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
