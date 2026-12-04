"""A scenario file (TOML) holds everything a run needs, so a result can be traced back and repeated."""
from __future__ import annotations

import hashlib
import tomllib
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from . import raster, storm
from .lisflood import SIDES, Setup


@dataclass
class Scenario:
    name: str
    path: Path
    data: dict

    @classmethod
    def load(cls, path: str | Path) -> "Scenario":
        path = Path(path).resolve()
        with open(path, "rb") as f:
            data = tomllib.load(f)
        for section in ("domain", "storm", "run"):
            if section not in data:
                raise ValueError(f"{path}: missing [{section}]")
        return cls(data.get("name", path.stem), path, data)

    def file(self, value: str) -> Path:
        p = Path(value)
        return p if p.is_absolute() else self.path.parent / p

    def inputs(self) -> dict[str, Path]:
        """Every file the scenario reads, by role."""
        files = {"dem": self.file(self.data["domain"]["dem"])}
        for key in ("buildings", "permanent_water"):
            if key in self.data["domain"]:
                files[key] = self.file(self.data["domain"][key])
        for key in ("manning", "runoff"):
            v = self.data.get("surface", {}).get(key)
            if isinstance(v, str):
                files[key] = self.file(v)
        return files

    def permanent_water(self):
        """Boolean grid of permanent water (rivers, lakes, sea), or None when the scenario has none. It is left out
        of the flooded area: water there is not a flood."""
        path = self.data["domain"].get("permanent_water")
        return None if path is None else raster.read(self.file(path)).values > 0.5

    def checksums(self) -> dict[str, str]:
        return {role: hashlib.sha256(p.read_bytes()).hexdigest() for role, p in self.inputs().items()}

    def hyetograph(self) -> storm.Hyetograph:
        s = self.data["storm"]
        kind, step = s["type"], float(s.get("step_min", 5))
        if kind == "block":
            return storm.block(float(s["intensity_mm_h"]), float(s["duration_min"]), step)
        if kind == "chicago":
            idf = storm.IDF(**{k: float(s["idf"][k]) for k in ("a", "b", "c")})
            return storm.chicago(idf, float(s["duration_min"]), step, float(s.get("peak", 0.4)))
        if kind == "table":
            return storm.table(s["minutes"], s["intensity_mm_h"], step)
        raise ValueError(f"unknown storm type {kind!r}: use block, chicago or table")

    def setup(self, gpu: bool | None = None) -> Setup:
        domain, surface, run = self.data["domain"], self.data.get("surface", {}), self.data["run"]
        dem = raster.read(self.file(domain["dem"]))

        def surface_value(key: str, default: float):
            v = surface.get(key, default)
            if isinstance(v, str):
                g = raster.read(self.file(v))
                if g.shape != dem.shape or g.xll != dem.xll or g.yll != dem.yll or g.cell != dem.cell:
                    raise ValueError(f"{key} raster must have the DEM's grid")
                return g
            return float(v)

        buildings = None
        if "buildings" in domain:
            mask = raster.read(self.file(domain["buildings"]))
            if mask.shape != dem.shape or mask.xll != dem.xll or mask.yll != dem.yll or mask.cell != dem.cell:
                raise ValueError("buildings raster must have the DEM's grid")
            buildings = np.nan_to_num(mask.values) != 0
        free = tuple(domain.get("free_edges", SIDES))
        if any(s not in SIDES for s in free):
            raise ValueError(f"free_edges must be among {SIDES}")
        return Setup(
            dem=dem,
            rain=self.hyetograph(),
            duration=float(run["duration_h"]) * 3600.0,
            runoff=surface_value("runoff", 1.0),
            buildings=buildings,
            manning=surface_value("manning", 0.03),
            save_every=float(run.get("save_every_min", 10)) * 60.0,
            free=free,
            gpu=bool(run.get("gpu", False)) if gpu is None else gpu,
            theta=float(run.get("theta", 0.85)),
            extra={str(k): str(v) for k, v in run.get("lisflood", {}).items()},
        )
