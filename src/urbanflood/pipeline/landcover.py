"""ESA WorldCover 10 m (v200, 2021): land cover, and from it Manning's n and the runoff share.

The class values are defaults from standard tables, not calibrated: Manning's n after Chow (1959), runoff
shares after the rational-method coefficients for intense storms (ASCE & WEF 1992). Every run records them;
replace them where local values exist.
"""
from __future__ import annotations

import math

import numpy as np

from ..raster import Grid
from .aoi import Area, transform_of
from .remote import exists, gdal_env

SOURCE = "ESA WorldCover 10 m 2021 v200"
LICENCE = "CC-BY-4.0; © ESA WorldCover project 2021 / Contains modified Copernicus Sentinel data (2021) processed by ESA WorldCover consortium"
URL = "https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/ESA_WorldCover_10m_2021_v200_{tile}_Map.tif"

# class: (name, Manning n, runoff share)
CLASSES = {
    10: ("tree cover", 0.10, 0.20),
    20: ("shrubland", 0.07, 0.30),
    30: ("grassland", 0.035, 0.30),
    40: ("cropland", 0.035, 0.40),
    50: ("built-up", 0.02, 0.85),
    60: ("bare / sparse vegetation", 0.025, 0.50),
    70: ("snow and ice", 0.02, 0.80),
    80: ("permanent water", 0.03, 1.00),
    90: ("herbaceous wetland", 0.07, 0.90),
    95: ("mangroves", 0.12, 0.90),
    100: ("moss and lichen", 0.035, 0.40),
}
BUILT, TREES, WATER = 50, 10, 80


def tiles(area: Area) -> list[str]:
    names = []
    for lat in range(int(math.floor(area.south / 3) * 3), int(math.floor(area.north / 3) * 3) + 1, 3):
        for lon in range(int(math.floor(area.west / 3) * 3), int(math.floor(area.east / 3) * 3) + 1, 3):
            names.append(f"{'N' if lat >= 0 else 'S'}{abs(lat):02d}{'E' if lon >= 0 else 'W'}{abs(lon):03d}")
    return names


def read(grid: Grid, area: Area, resampling: str = "mode") -> tuple[np.ndarray, list[str]]:
    """WorldCover classes on `grid` (0 where there is none); returns the classes and the tile URLs used."""
    return read_to(transform_of(grid), grid.shape, grid.crs, area, resampling)


def read_to(transform, shape: tuple[int, int], crs, area: Area, resampling: str = "mode") -> tuple[np.ndarray, list[str]]:
    """WorldCover classes on any raster grid (affine `transform`, `shape`, `crs`) covering `area`."""
    import rasterio
    from rasterio.warp import Resampling, reproject

    out = np.zeros(shape, dtype="uint8")
    used = []
    with gdal_env():
        for tile in tiles(area):
            url = URL.format(tile=tile)
            if not exists(url):
                continue
            with rasterio.open("/vsicurl/" + url) as src:
                tmp = np.zeros(shape, dtype="uint8")
                reproject(rasterio.band(src, 1), tmp, dst_transform=transform, dst_crs=crs,
                          resampling=getattr(Resampling, resampling), src_nodata=0, dst_nodata=0)
            out = np.where(out == 0, tmp, out)
            used.append(url)
    return out, used


def parameters(classes: np.ndarray, default_class: int = BUILT) -> tuple[np.ndarray, np.ndarray]:
    """Manning's n and runoff share per cell; cells without a class take `default_class`."""
    n = np.full(classes.shape, CLASSES[default_class][1])
    c = np.full(classes.shape, CLASSES[default_class][2])
    for code, (_, manning, runoff) in CLASSES.items():
        n[classes == code] = manning
        c[classes == code] = runoff
    return n, c
