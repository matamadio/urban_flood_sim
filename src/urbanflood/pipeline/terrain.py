"""Terrain from the Copernicus GLO-30 DEM, a surface model (DSM) at 1 arc-second, with a ground filter.

GLO-30 sees roofs and canopies. Where WorldCover says built-up or trees, a morphological opening (erosion then
dilation, the core of Zhang et al. 2003's progressive filter) with a window wider than most buildings lowers the
surface towards the ground; elsewhere the DSM is kept. This is a screening approximation: its error is measured
against LiDAR in docs/PIPELINE.md, and a local DTM should replace it wherever one exists.
Heights are above the EGM2008 geoid, as published.
"""
from __future__ import annotations

import math

import numpy as np

from ..raster import Grid
from .aoi import Area, transform_of
from .remote import exists, gdal_env

SOURCE = "Copernicus DEM GLO-30 (DSM)"
LICENCE = ("Free licence (Copernicus DEM); © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018 "
           "provided under COPERNICUS by the European Union and ESA; all rights reserved")
URL = ("https://copernicus-dem-30m.s3.amazonaws.com/Copernicus_DSM_COG_10_{tile}_00_DEM/"
       "Copernicus_DSM_COG_10_{tile}_00_DEM.tif")


def tiles(area: Area) -> list[str]:
    names = []
    for lat in range(int(math.floor(area.south)), int(math.floor(area.north)) + 1):
        for lon in range(int(math.floor(area.west)), int(math.floor(area.east)) + 1):
            names.append(f"{'N' if lat >= 0 else 'S'}{abs(lat):02d}_00_{'E' if lon >= 0 else 'W'}{abs(lon):03d}")
    return names


def read_native(area: Area) -> tuple[np.ndarray, object, list[str]]:
    """The DSM in its own lon/lat grid over `area`: values, affine transform, tile URLs."""
    import rasterio
    from rasterio.merge import merge

    urls = [URL.format(tile=t) for t in tiles(area)]
    with gdal_env():
        urls = [u for u in urls if exists(u)]
        if not urls:
            raise RuntimeError("no Copernicus GLO-30 tile covers this area (open sea?)")
        sources = [rasterio.open("/vsicurl/" + u) for u in urls]
        try:
            mosaic, transform = merge(sources, bounds=(area.west, area.south, area.east, area.north), nodata=np.nan)
        finally:
            for s in sources:
                s.close()
    return mosaic[0].astype("float64"), transform, urls


def ground_filter(dsm: np.ndarray, not_ground: np.ndarray, window: int) -> np.ndarray:
    """Lower the surface where `not_ground` by a morphological opening of `window` cells (odd), then blend the
    edges of the filtered patches with a 3-cell mean so no steps remain."""
    from scipy.ndimage import grey_opening, uniform_filter

    if window < 3 or window % 2 == 0:
        raise ValueError("window must be an odd number of cells >= 3")
    y, x = np.mgrid[-(window // 2):window // 2 + 1, -(window // 2):window // 2 + 1]
    disk = x ** 2 + y ** 2 <= (window // 2) ** 2
    filled = np.where(np.isnan(dsm), np.nanmax(dsm), dsm)
    opened = grey_opening(filled, footprint=disk)
    weight = uniform_filter(not_ground.astype(float), 3)
    ground = filled - weight * (filled - np.minimum(filled, opened))
    return np.where(np.isnan(dsm), np.nan, ground)


def to_grid(values: np.ndarray, transform, grid: Grid) -> np.ndarray:
    from rasterio.warp import Resampling, reproject

    out = np.full(grid.shape, np.nan)
    reproject(values, out, src_transform=transform, src_crs="EPSG:4326", dst_transform=transform_of(grid),
              dst_crs=grid.crs, resampling=Resampling.bilinear, src_nodata=np.nan, dst_nodata=np.nan)
    return out


