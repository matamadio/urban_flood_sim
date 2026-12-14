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
    "depth_at_max_speed": (".maxVcd", "depth at the time of maximum speed (m)"),
    "max_hazard": (".maxHaz", "maximum of depth x (speed + 1.5), LISFLOOD-FP hazard (m2/s)"),
    "time_of_max": (".maxtm", "time of maximum depth (h)"),
    "first_wet": (".inittm", "time the cell first got wet (h)"),
}
# Fields the released CUDA solver of LISFLOOD-FP 8.3 does not write; engine/patches/gpu-max-speed-hazard.patch adds
# them. Velocity snapshots are no substitute: on the Glasgow case their maximum is a median 30 % of the true peak.
NOT_ON_GPU = ("max_speed", "depth_at_max_speed", "max_hazard")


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

    def missing(self, gpu: bool = False) -> dict[str, str]:
        """Output fields the run did not write, with the reason."""
        reason = "not written by this GPU engine (built without engine/patches); run on the CPU for it"
        why = dict.fromkeys(NOT_ON_GPU, reason) if gpu else {}
        return {name: why.get(name, "not written by LISFLOOD-FP") for name, (suffix, _) in FIELDS.items()
                if not (self.out / f"res{suffix}").exists()}

    def summary(self, thresholds: tuple[float, ...] = (0.1, 0.3, 0.5, 1.0), permanent_water=None) -> dict:
        """Deepest water and flooded area by depth. Cells in `permanent_water` (a boolean grid, e.g.
        Scenario.permanent_water()) are left out: a river or the sea is not a flood."""
        depth = self.field("max_depth")
        d = np.nan_to_num(depth.values)
        if permanent_water is not None:
            if permanent_water.shape != d.shape:
                raise ValueError(f"permanent water grid {permanent_water.shape} is not the depth grid {d.shape}")
            d = np.where(permanent_water, 0.0, d)
        out = {
            "max_depth_m": float(d.max()),
            "flooded_area_m2": {f">{t:g}m": float((d > t).sum() * depth.cell_area) for t in thresholds},
        }
        if permanent_water is not None:
            out["permanent_water_m2"] = float(permanent_water.sum() * depth.cell_area)
        out["water_balance"] = self.balance()
        return out

    def balance(self) -> dict:
        """Rain in = water stored + water out, from the .mass file. Outflow is integrated from the rates sampled
        every `massint` seconds, so the residual includes that sampling as well as any solver mass error.

        LISFLOOD-FP 8.3's GPU solver leaves the rain and outflow columns at zero. Then the rain is taken from the
        inputs, outflow and residual are None ("complete": False), and only `excess_share` can be checked: water
        stored beyond what fell, as a share of it (above 0 means the solver created water).

        `peak_excess_share` is the same for the most water stored at any time in the run. A solver that creates
        water and later loses it across the edges can end with a plausible volume; its peak gives it away."""
        m = self.mass()
        t, q = m["Time"], m["Qout"]
        info = self.folder / "inputs.json"
        inputs = json.loads(info.read_text()) if info.exists() else {}
        # LISFLOOD-FP leaves point sources out of its own Qin column; take their volume from the inputs.
        inflow = inputs.get("inflow_m3", 0.0)
        stored = float(m["Vol"][-1])
        peak = float(m["Vol"].max())
        rain = float(m["Rain-(Inf+Evap)"][-1])
        complete = not (rain == 0 and not q.any() and inputs.get("rain_m3", 0) > 0)
        if not complete:
            rain = float(inputs["rain_m3"])
        total = rain + inflow
        out = {"rain_m3": rain, "inflow_m3": inflow, "stored_m3": stored, "complete": complete,
               "excess_share": (stored - total) / total if total else 0.0,
               "peak_stored_m3": peak, "peak_excess_share": (peak - total) / total if total else 0.0}
        if complete:
            outflow = float(np.sum(q[1:] * np.diff(t)) + q[0] * t[0])
            residual = total - stored - outflow
            out.update(outflow_m3=outflow, residual_m3=residual, residual_share=residual / total if total else 0.0)
        else:
            out.update(outflow_m3=None, residual_m3=None, residual_share=None,
                       note="the GPU solver does not report rain or outflow; only water creation is checked")
        return out

    def usable(self, tolerance: float = 0.01) -> tuple[bool, str]:
        """Whether the run's water balance is good enough to use its results, and why not."""
        return balance_verdict(self.balance(), tolerance)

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


def balance_verdict(b: dict, tolerance: float = 0.01) -> tuple[bool, str]:
    """(usable, message) for a water balance from Results.balance()."""
    if b.get("residual_share") is not None:
        if abs(b["residual_share"]) > tolerance:
            return False, f"the water balance is off by {b['residual_share']:.1%}"
        ok = f"water balance closes within {abs(b['residual_share']):.2%}"
    elif b["excess_share"] > tolerance:
        return False, f"the solver stored {b['excess_share']:.1%} more water than fell"
    else:
        ok = "no water created (outflow not reported by the GPU solver, so the full balance is not checked)"
    if b.get("peak_excess_share", 0.0) > tolerance:
        return False, (f"the solver created water: at its peak the model held {b['peak_excess_share'] + 1:.1f} times "
                       "all the water that went in")
    return True, ok
