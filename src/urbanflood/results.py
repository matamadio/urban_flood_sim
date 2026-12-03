"""Read a finished LISFLOOD-FP run: maximum fields, snapshots, the mass balance, and a summary."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from . import raster
from .raster import Grid

# Output name -> (LISFLOOD-FP suffix, description). Times are in hours as LISFLOOD-FP writes them.
FIELDS = {
    "max_depth": (".max", "maximum water depth (m)"),
    "max_speed": (".maxVc", "maximum flow speed (m/s)"),
    "max_unit_discharge": (".maxVcd", "maximum depth x speed (m2/s)"),
    "max_hazard": (".maxHaz", "maximum of depth x (speed + 1.5), LISFLOOD-FP hazard (m2/s)"),
    "time_of_max": (".maxtm", "time of maximum depth (h)"),
    "first_wet": (".inittm", "time the cell first got wet (h)"),
}


@dataclass
class Results:
    folder: Path
    crs: str | None = None

    def __post_init__(self) -> None:
        self.folder = Path(self.folder)

    @property
    def out(self) -> Path:
        return self.folder / "out"

    def field(self, name: str) -> Grid:
        suffix, _ = FIELDS[name]
        return raster.read_ascii(self.out / f"res{suffix}", self.crs)

    def snapshots(self) -> list[Path]:
        return sorted(self.out.glob("res-*.wd"))

    def depth_at(self, index: int) -> Grid:
        return raster.read_ascii(self.out / f"res-{index:04d}.wd", self.crs)

    def mass(self) -> dict[str, np.ndarray]:
        """Columns of the .mass file, one row every `massint` seconds: Time (s), Tstep (s), Area (m2 wet), Vol (m3
        stored), Qout (m3/s leaving the domain), Verror (m3), and Rain-(Inf+Evap) (m3 of rain added so far)..."""
        path = self.out / "res.mass"
        with open(path) as f:
            names = f.readline().split()
        data = np.loadtxt(path, skiprows=1, ndmin=2)
        return {n: data[:, i] for i, n in enumerate(names)}

    def export(self, folder: str | Path, names: tuple[str, ...] = tuple(FIELDS)) -> list[Path]:
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        written = []
        for name in names:
            if (self.out / f"res{FIELDS[name][0]}").exists():
                path = folder / f"{name}.tif"
                raster.write_geotiff(self.field(name), path, FIELDS[name][1])
                written.append(path)
        return written

    def summary(self, thresholds: tuple[float, ...] = (0.1, 0.3, 0.5, 1.0)) -> dict:
        depth = self.field("max_depth")
        d = np.nan_to_num(depth.values)
        out = {
            "max_depth_m": float(d.max()),
            "flooded_area_m2": {f">{t:g}m": float((d > t).sum() * depth.cell_area) for t in thresholds},
        }
        out["water_balance"] = self.balance()
        return out

    def balance(self) -> dict:
        """Rain in = water stored + water out, from the .mass file. Outflow is integrated from the rates sampled
        every `massint` seconds, so the residual includes that sampling as well as any solver mass error."""
        m = self.mass()
        t, q = m["Time"], m["Qout"]
        outflow = float(np.sum(q[1:] * np.diff(t)) + q[0] * t[0])
        rain = float(m["Rain-(Inf+Evap)"][-1])
        # LISFLOOD-FP leaves point sources out of its own Qin column; take their volume from the inputs.
        inputs = self.folder / "inputs.json"
        inflow = json.loads(inputs.read_text()).get("inflow_m3", 0.0) if inputs.exists() else 0.0
        stored = float(m["Vol"][-1])
        residual = rain + inflow - stored - outflow
        total = rain + inflow
        return {"rain_m3": rain, "inflow_m3": inflow, "stored_m3": stored, "outflow_m3": outflow,
                "residual_m3": residual, "residual_share": residual / total if total else 0.0}

    def gauges(self) -> dict[str, np.ndarray]:
        """Depth (m) and, when written, speed (m/s) at the gauges: arrays of shape (times, gauges)."""
        out = {}
        for key, suffix in (("depth", ".stage"), ("speed", ".velocity")):
            path = self.out / f"res{suffix}"
            if not path.exists():
                continue
            rows = []
            started = False
            for line in path.read_text().splitlines():
                if line.startswith("Time;"):
                    started = True
                    continue
                if started and line.strip():
                    rows.append([float(v) if v not in ("-",) else np.nan for v in line.split()])
            data = np.array(rows)
            out["time"] = data[:, 0]
            out[key] = data[:, 1:]
        return out
