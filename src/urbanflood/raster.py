"""Square-celled rasters in a projected CRS, and the ESRI ASCII grids LISFLOOD-FP reads and writes."""
from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np

NODATA = -9999.0


@dataclass(frozen=True)
class Grid:
    """Values in row order from the north edge, like a GeoTIFF; NaN where there is no data."""

    values: np.ndarray
    xll: float
    yll: float
    cell: float
    crs: str | None = None

    @property
    def shape(self) -> tuple[int, int]:
        return self.values.shape

    @property
    def cell_area(self) -> float:
        return self.cell * self.cell

    def like(self, values: np.ndarray) -> "Grid":
        if values.shape != self.values.shape:
            raise ValueError(f"shape {values.shape} differs from grid {self.values.shape}")
        return replace(self, values=values)

    def centres(self) -> tuple[np.ndarray, np.ndarray]:
        """Cell-centre x (west to east) and y (north to south)."""
        rows, cols = self.shape
        x = self.xll + (np.arange(cols) + 0.5) * self.cell
        y = self.yll + (rows - np.arange(rows) - 0.5) * self.cell
        return x, y


def read(path: str | Path) -> Grid:
    """Any raster GDAL reads (GeoTIFF, ASCII grid...). Cells must be square and the CRS projected, in metres."""
    import rasterio

    with rasterio.open(path) as src:
        a, b, _, d, e, _ = tuple(src.transform)[:6]
        if b != 0 or d != 0:
            raise ValueError(f"{path}: rotated rasters are not supported")
        if not np.isclose(a, -e):
            raise ValueError(f"{path}: cells are {a} x {-e}, they must be square")
        crs = src.crs
        if crs is not None and not crs.is_projected:
            raise ValueError(f"{path}: CRS {crs} is not projected; reproject to a metric CRS (e.g. the local UTM zone)")
        if crs is not None and crs.linear_units_factor[1] != 1.0:
            raise ValueError(f"{path}: CRS units are {crs.linear_units}, not metres")
        values = src.read(1, masked=True).astype("float64").filled(np.nan)
        return Grid(values, src.bounds.left, src.bounds.bottom, a, crs.to_wkt() if crs else None)


def write_ascii(grid: Grid, path: str | Path, fmt: str = "%.4f") -> None:
    rows, cols = grid.shape
    header = (
        f"ncols {cols}\nnrows {rows}\nxllcorner {grid.xll:.6f}\nyllcorner {grid.yll:.6f}\n"
        f"cellsize {grid.cell:.6f}\nNODATA_value {NODATA:.0f}"
    )
    np.savetxt(path, np.where(np.isnan(grid.values), NODATA, grid.values), fmt=fmt, header=header, comments="")


def read_ascii(path: str | Path, crs: str | None = None) -> Grid:
    head: dict[str, float] = {}
    with open(path) as f:
        for _ in range(6):
            key, value = f.readline().split()
            head[key.lower()] = float(value)
        values = np.loadtxt(f, ndmin=2)
    values[np.isclose(values, head.get("nodata_value", NODATA))] = np.nan
    return Grid(values, head["xllcorner"], head["yllcorner"], head["cellsize"], crs)


def write_geotiff(grid: Grid, path: str | Path, description: str = "") -> None:
    """Compressed, tiled float32 GeoTIFF with NaN as no data."""
    import rasterio
    from rasterio.transform import from_origin

    rows, cols = grid.shape
    top = grid.yll + rows * grid.cell
    profile = dict(
        driver="GTiff", width=cols, height=rows, count=1, dtype="float32", nodata=np.nan,
        transform=from_origin(grid.xll, top, grid.cell, grid.cell), crs=grid.crs,
        compress="deflate", predictor=3, tiled=cols >= 256 and rows >= 256,
    )
    with rasterio.open(path, "w", **profile) as dst:
        dst.write(grid.values.astype("float32"), 1)
        if description:
            dst.set_band_description(1, description)
