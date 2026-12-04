"""Area of interest: a lon/lat box, the UTM zone it falls in, and the model grid."""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from ..raster import Grid


@dataclass(frozen=True)
class Area:
    west: float
    south: float
    east: float
    north: float

    def __post_init__(self) -> None:
        if not (-180 <= self.west < self.east <= 180 and -80 <= self.south < self.north <= 84):
            raise ValueError("bbox must be west,south,east,north in degrees, within -80..84 latitude")

    @classmethod
    def parse(cls, text: str) -> "Area":
        w, s, e, n = (float(v) for v in text.split(","))
        return cls(w, s, e, n)

    @property
    def utm(self) -> str:
        """EPSG code of the UTM zone of the box centre (WGS 84)."""
        lon = (self.west + self.east) / 2
        lat = (self.south + self.north) / 2
        zone = int(math.floor((lon + 180) / 6)) + 1
        return f"EPSG:{(32600 if lat >= 0 else 32700) + zone}"

    def grid(self, cell: float, crs: str | None = None) -> Grid:
        """An empty grid covering the box in `crs` (default: its UTM zone), edges snapped to whole cells."""
        from rasterio.warp import transform_bounds

        crs = crs or self.utm
        x0, y0, x1, y1 = transform_bounds("EPSG:4326", crs, self.west, self.south, self.east, self.north)
        x0, y0 = math.floor(x0 / cell) * cell, math.floor(y0 / cell) * cell
        x1, y1 = math.ceil(x1 / cell) * cell, math.ceil(y1 / cell) * cell
        cols, rows = int(round((x1 - x0) / cell)), int(round((y1 - y0) / cell))
        if rows * cols > 50_000_000:
            raise ValueError(f"{rows} x {cols} cells is too many; use a larger cell or a smaller area")
        from rasterio.crs import CRS

        return Grid(np.full((rows, cols), np.nan), x0, y0, cell, CRS.from_user_input(crs).to_wkt())

    def padded(self, degrees: float) -> "Area":
        return Area(self.west - degrees, self.south - degrees, self.east + degrees, self.north + degrees)


def transform_of(grid: Grid):
    from rasterio.transform import from_origin

    rows, _ = grid.shape
    return from_origin(grid.xll, grid.yll + rows * grid.cell, grid.cell, grid.cell)


def lonlat_bounds(grid: Grid) -> Area:
    from rasterio.warp import transform_bounds

    rows, cols = grid.shape
    b = transform_bounds(grid.crs, "EPSG:4326", grid.xll, grid.yll, grid.xll + cols * grid.cell,
                         grid.yll + rows * grid.cell)
    return Area(*b)
