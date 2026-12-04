"""Write a LISFLOOD-FP run, start it and read what it wrote.

Rainfall goes in as a gridded NetCDF of *effective* rainfall (rain x runoff share of each cell), so losses can
vary in space, which LISFLOOD-FP's own uniform infiltration cannot do. The solver is the local inertial one
(`acceleration`, Bates et al. 2010, de Almeida et al. 2012), on the GPU with `cuda` when asked.

Buildings are holes in the grid (no-data cells, which LISFLOOD-FP treats as walls), and the rain that falls on
each roof is added to the nearest open cell, as roofs drain to the street. Raising buildings as tall blocks
instead makes the scheme create or lose water at the walls; see docs/METHOD.md.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from . import raster
from .raster import Grid
from .storm import Hyetograph

SIDES = ("N", "E", "S", "W")


DOCKER = "docker:"


def find_binary() -> Path | str:
    """$LISFLOOD_BIN, then $LISFLOOD_DOCKER (an image name, returned as "docker:<image>"), then engine/bin/lisflood
    of this checkout, then `lisflood` on the PATH. $LISFLOOD_BIN may itself be "docker:<image>"."""
    env = os.environ.get("LISFLOOD_BIN")
    if env and env.startswith(DOCKER):
        return env
    if os.environ.get("LISFLOOD_DOCKER") and not env:
        return DOCKER + os.environ["LISFLOOD_DOCKER"]
    candidates = [env, Path(__file__).resolve().parents[2] / "engine/bin/lisflood", shutil.which("lisflood")]
    for c in candidates:
        if c and Path(c).is_file() and os.access(c, os.X_OK):
            return Path(c)
    raise FileNotFoundError("LISFLOOD-FP not found: run engine/build-lisflood.sh, or build engine/Dockerfile and set "
                            "LISFLOOD_DOCKER, or set LISFLOOD_BIN")


def command(args: list[str], folder: str | Path, binary: str | Path | None = None) -> list[str]:
    """The command line that runs LISFLOOD-FP with `args` in `folder`: the binary itself, or, for "docker:<image>",
    a container with `folder` mounted as its working directory and the host GPU passed through
    ($LISFLOOD_DOCKER_GPUS, default "all"; empty for none)."""
    exe = str(binary) if binary else str(find_binary())
    if not exe.startswith(DOCKER):
        return [exe, *args]
    gpus = os.environ.get("LISFLOOD_DOCKER_GPUS", "all")
    return ["docker", "run", "--rm", *(["--gpus", gpus] if gpus else []), "-v", f"{Path(folder).resolve()}:/work",
            "-w", "/work", exe[len(DOCKER):], *args]


@dataclass
class Inflow:
    """Water entering at a point, e.g. a surcharging culvert: discharge (m3/s) at times (s), linear in between."""

    x: float
    y: float
    seconds: list[float]
    discharge: list[float]
    name: str = "inflow"


@dataclass
class Setup:
    dem: Grid
    """Ground elevation, without buildings."""
    rain: Hyetograph
    duration: float
    """Simulated seconds; usually the storm plus time for the water to settle."""
    runoff: float | Grid = 1.0
    """Share of the rain that becomes surface water, per cell (1 = impervious)."""
    buildings: np.ndarray | None = None
    """True where a building stands: a wall to the water, whose roof drains to the nearest open cell."""
    manning: float | Grid = 0.03
    save_every: float = 600.0
    free: tuple[str, ...] = SIDES
    """Domain edges where water leaves at normal depth on the local slope; the others are walls."""
    inflows: list[Inflow] = field(default_factory=list)
    gauges: list[tuple[float, float]] = field(default_factory=list)
    """Points where depth and speed are written every `gauge_every` seconds."""
    gauge_every: float = 60.0
    gpu: bool = False
    solver: str = "acc"
    """"acc", the local inertial scheme the tool uses, or "fv1", LISFLOOD-FP's first-order Godunov finite-volume
    solver of the full shallow water equations, kept as a reference for benchmarks."""
    theta: float = 0.85
    """Weighting of the local inertial scheme (de Almeida et al. 2012). LISFLOOD-FP's default, 1, creates water on
    the EA Test 8A street terrain (6 % of the inflow); 0.7 leaves perched water at pond edges; 0.85 passes both
    and agrees best with the full shallow water solver (docs/METHOD.md, docs/BENCHMARKS.md)."""
    initial_step: float = 1.0
    extra: dict[str, str] = field(default_factory=dict)
    """Further .par keys, written as given (e.g. {"theta": "0.7", "max_Froude": "1"})."""


@dataclass
class Run:
    folder: Path
    returncode: int
    seconds: float
    log: str

    def ok(self) -> bool:
        return self.returncode == 0


def solver_dem(setup: Setup) -> Grid:
    """The DEM the solver sees: ground, with no data where buildings stand."""
    if setup.buildings is None:
        return setup.dem
    if setup.buildings.shape != setup.dem.shape:
        raise ValueError("buildings mask must match the DEM")
    return setup.dem.like(np.where(setup.buildings, np.nan, setup.dem.values))


def runoff_weights(setup: Setup) -> np.ndarray:
    """Share of the rain that each cell receives as surface water, roofs drained included (sums can exceed 1)."""
    dem = solver_dem(setup)
    runoff = setup.runoff.values if isinstance(setup.runoff, Grid) else np.full(dem.shape, float(setup.runoff))
    if runoff.shape != dem.shape:
        raise ValueError("runoff grid must match the DEM")
    if np.nanmin(runoff) < 0 or np.nanmax(runoff) > 1:
        raise ValueError("runoff shares must lie in [0, 1]")
    runoff = np.nan_to_num(runoff, nan=1.0)
    open_cells = ~np.isnan(dem.values)
    weights = np.where(open_cells, runoff, 0.0)
    if setup.buildings is not None and setup.buildings.any():
        if not open_cells.any():
            raise ValueError("every cell is a building")
        from scipy.ndimage import distance_transform_edt

        # Index of the nearest open cell for every cell; roofs are impervious, so their whole rain moves there.
        _, (ri, ci) = distance_transform_edt(~open_cells, return_indices=True)
        roofs = setup.buildings & ~np.isnan(setup.dem.values)
        np.add.at(weights, (ri[roofs], ci[roofs]), 1.0)
    return weights


def effective_rain(setup: Setup) -> np.ndarray:
    """Effective rainfall depth (mm) per interval and cell, shape (intervals + 1, rows, cols); the last is dry."""
    depths = np.concatenate([setup.rain.depths, [0.0]])
    return depths[:, None, None] * runoff_weights(setup)[None, :, :]


def _write_rain(setup: Setup, path: Path) -> None:
    import netCDF4

    grid = setup.dem
    rain = effective_rain(setup)
    x, y = grid.centres()
    with netCDF4.Dataset(path, "w") as nc:
        # LISFLOOD-FP looks variables up by the ids of their dimensions, so time, x and y must be created in this
        # order as both dimensions and variables, like its own test file.
        nc.createDimension("time", rain.shape[0])
        nc.createDimension("x", len(x))
        nc.createDimension("y", len(y))
        t = nc.createVariable("time", "f8", ("time",))
        t.units, t.axis = "hour", "T"
        t[:] = np.arange(rain.shape[0]) * setup.rain.step / 3600.0
        for name, values, axis in (("x", x, "X"), ("y", y, "Y")):
            v = nc.createVariable(name, "f8", (name,))
            v.units, v.axis = "m", axis
            v[:] = values
        r = nc.createVariable("rainfall_depth", "f4", ("time", "y", "x"), zlib=True)
        r.units = "mm"
        r[:] = rain.astype("float32")


def _bdy(setup: Setup) -> str:
    """Point inflows as LISFLOOD-FP expects them: per unit width (m2/s), which it multiplies by the cell size."""
    lines = ["# point inflows, m2/s (discharge / cell size)"]
    for k, f in enumerate(setup.inflows):
        if len(f.seconds) != len(f.discharge) or len(f.seconds) < 2 or any(b <= a for a, b in zip(f.seconds, f.seconds[1:])):
            raise ValueError(f"inflow {f.name}: needs increasing times and one discharge each")
        lines.append(f"in{k}")
        lines.append(f"{len(f.seconds)}\tseconds")
        lines += [f"{q / setup.dem.cell:.8g}\t{t:g}" for t, q in zip(f.seconds, f.discharge)]
    return "\n".join(lines) + "\n"


def inflow_volume(f: Inflow) -> float:
    """Volume (m3) of a point inflow, its discharge interpolated linearly as LISFLOOD-FP does."""
    return float(np.trapezoid(f.discharge, f.seconds))


def _inside(grid: Grid, x: float, y: float) -> bool:
    rows, cols = grid.shape
    return grid.xll <= x < grid.xll + cols * grid.cell and grid.yll <= y < grid.yll + rows * grid.cell


def _bci(grid: Grid, free: tuple[str, ...]) -> str:
    rows, cols = grid.shape
    x0, x1 = grid.xll, grid.xll + cols * grid.cell
    y0, y1 = grid.yll, grid.yll + rows * grid.cell
    span = {"N": (x0, x1), "S": (x0, x1), "E": (y0, y1), "W": (y0, y1)}
    lines = []
    for side in free:
        if side not in SIDES:
            raise ValueError(f"unknown side {side!r}; use N, E, S or W")
        a, b = span[side]
        lines.append(f"{side}\t{a:.3f}\t{b:.3f}\tFREE\t-1")
    return "\n".join(lines) + "\n"


def write(setup: Setup, folder: str | Path) -> Path:
    """Write every input and the .par file into `folder`; returns the .par path."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    if setup.duration < setup.rain.duration:
        raise ValueError("the run must last at least as long as the storm")
    raster.write_ascii(solver_dem(setup), folder / "dem.asc")
    _write_rain(setup, folder / "rain.nc")
    par = {
        "DEMfile": "dem.asc",
        "dynamicrainfile": "rain.nc",
        "resroot": "res",
        "dirroot": "out",
        "sim_time": f"{setup.duration:g}",
        "initial_tstep": f"{setup.initial_step:g}",
        "saveint": f"{setup.save_every:g}",
        "massint": f"{min(setup.save_every, 60.0):g}",
    }
    if setup.solver == "acc":
        par["theta"] = f"{setup.theta:g}"
    elif setup.solver != "fv1":
        raise ValueError(f"unknown solver {setup.solver!r}: use acc or fv1")
    if isinstance(setup.manning, Grid):
        raster.write_ascii(setup.manning, folder / "manning.asc", fmt="%.5f")
        par["manningfile"] = "manning.asc"
    else:
        par["fpfric"] = f"{float(setup.manning):g}"
    bci = _bci(setup.dem, tuple(setup.free)) if setup.free else ""
    for k, f in enumerate(setup.inflows):
        if not _inside(setup.dem, f.x, f.y):
            raise ValueError(f"inflow {f.name} at ({f.x}, {f.y}) is outside the grid")
        bci += f"P\t{f.x:.3f}\t{f.y:.3f}\tQVAR\tin{k}\n"
    if bci:
        (folder / "edges.bci").write_text(bci)
        par["bcifile"] = "edges.bci"
    if setup.inflows:
        (folder / "inflows.bdy").write_text(_bdy(setup))
        par["bdyfile"] = "inflows.bdy"
    if setup.gauges:
        for x, y in setup.gauges:
            if not _inside(setup.dem, x, y):
                raise ValueError(f"gauge ({x}, {y}) is outside the grid")
        (folder / "gauges.stage").write_text(f"{len(setup.gauges)}\n" + "".join(f"{x:.3f}\t{y:.3f}\n" for x, y in setup.gauges))
        par["stagefile"] = "gauges.stage"
        par["massint"] = f"{setup.gauge_every:g}"
    par.update(setup.extra)
    flags = [{"acc": "acceleration", "fv1": "fv1"}[setup.solver], "elevoff", "hazard", "voutput"]
    flags += ["cuda"] if setup.gpu else []
    (folder / "inputs.json").write_text(json.dumps({
        "rain_m3": float(effective_rain(setup).sum() / 1000 * setup.dem.cell_area),
        "inflow_m3": sum(inflow_volume(f) for f in setup.inflows),
        "solver": setup.solver, "theta": setup.theta if setup.solver == "acc" else None,
        "cell_m": setup.dem.cell, "cells": int(np.isfinite(solver_dem(setup).values).sum()),
    }, indent=2) + "\n")
    text = "".join(f"{k}\t{v}\n" for k, v in par.items()) + "".join(f"{f}\n" for f in flags)
    (folder / "run.par").write_text(text)
    return folder / "run.par"


def run(par: str | Path, binary: str | Path | None = None, timeout: float | None = None) -> Run:
    par = Path(par)
    started = time.perf_counter()
    proc = subprocess.run(command(["-v", par.name], par.parent, binary), cwd=par.parent, capture_output=True,
                          text=True, timeout=timeout)
    seconds = time.perf_counter() - started
    (par.parent / "lisflood.log").write_text(proc.stdout + proc.stderr)
    return Run(par.parent, proc.returncode, seconds, proc.stdout + proc.stderr)


def engine_info(binary: str | Path | None = None) -> dict:
    exe = str(binary) if binary else str(find_binary())
    if exe.startswith(DOCKER):
        image = exe[len(DOCKER):]
        ident = subprocess.run(["docker", "image", "inspect", image, "--format", "{{.Id}}"], capture_output=True,
                               text=True, check=True).stdout.strip()
        meta = subprocess.run(["docker", "run", "--rm", "--entrypoint", "cat", image, "/opt/lisflood/lisflood.json"],
                              capture_output=True, text=True)
        info = json.loads(meta.stdout) if meta.returncode == 0 else {"engine": "LISFLOOD-FP"}
        return {**info, "container": image, "image_id": ident}
    exe = Path(exe)
    info_file = exe.with_name("lisflood.json")
    info = json.loads(info_file.read_text()) if info_file.exists() else {"engine": "LISFLOOD-FP"}
    info["sha256"] = hashlib.sha256(exe.read_bytes()).hexdigest()
    return info
