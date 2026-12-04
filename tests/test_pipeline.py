"""Offline checks of the real-city pipeline: grid, tile names, ground filter, land cover, design rainfall."""
import math

import numpy as np
import pytest

from urbanflood.pipeline import landcover, rainfall, terrain
from urbanflood.pipeline.aoi import Area


def test_area_utm_and_grid_snapping():
    glasgow = Area(-4.1747, 55.8536, -4.1591, 55.8575)
    assert glasgow.utm == "EPSG:32630"
    assert Area(151.1, -33.9, 151.2, -33.8).utm == "EPSG:32756"
    g = glasgow.grid(2.0)
    assert g.xll % 2 == 0 and g.yll % 2 == 0
    rows, cols = g.shape
    assert 400 < cols < 600 and 150 < rows < 300
    with pytest.raises(ValueError):
        Area(10, 0, 5, 1)


def test_tile_names():
    a = Area(-4.2, 55.8, -4.1, 55.9)
    assert terrain.tiles(a) == ["N55_00_W005"]
    assert landcover.tiles(a) == ["N54W006"]
    assert terrain.tiles(Area(-0.1, -0.1, 0.1, 0.1)) == ["S01_00_W001", "S01_00_E000", "N00_00_W001", "N00_00_E000"]


def test_ground_filter_removes_a_block_and_keeps_open_ground():
    _, x = np.mgrid[0:40, 0:40]
    ground = 10 + 0.05 * x                      # a gentle slope
    dsm = ground.copy()
    dsm[15:20, 15:20] += 12                     # a 5-pixel building
    built = np.zeros_like(dsm, dtype=bool)
    built[13:22, 13:22] = True
    out = terrain.ground_filter(dsm, built, 9)
    assert np.abs(out[15:20, 15:20] - ground[15:20, 15:20]).max() < 0.5
    assert np.allclose(out[:, :10], dsm[:, :10])        # open ground away from it is untouched


def test_landcover_parameters():
    classes = np.array([[50, 10], [0, 80]], dtype="uint8")
    n, c = landcover.parameters(classes)
    assert n[0, 0] == 0.02 and c[0, 1] == 0.20 and c[1, 1] == 1.0
    assert n[1, 0] == landcover.CLASSES[landcover.BUILT][1]   # no class -> built-up


def test_gev_quantile():
    # Gumbel limit: mu - sigma ln(-ln(1 - 1/T))
    assert rainfall.gev_quantile(10, 2, 100, shape=0) == pytest.approx(10 + 2 * 4.6001, rel=1e-4)
    y = -math.log(0.99)
    assert rainfall.gev_quantile(10, 2, 100) == pytest.approx(10 + 2 / 0.114 * (y ** -0.114 - 1))
    assert rainfall.gev_quantile(10, 2, 100) > rainfall.gev_quantile(10, 2, 100, shape=0)   # heavy tail


def test_pxr_scaling_and_idf_fit():
    p = {"a": 5.37, "alpha": -0.48, "b": 1.06, "beta": -0.48}   # the Glasgow cell, rounded
    hours = np.array(rainfall.DURATIONS_H, dtype=float)
    i = rainfall.intensity(p, hours, 100)
    assert np.all(np.diff(i) < 0) and np.all(np.diff(i * hours) > 0)   # intensity falls, depth grows
    idf, misfit = rainfall.fit_idf(hours * 60, i)
    assert misfit < 0.02
    assert float(idf.depth(60)) == pytest.approx(i[0], rel=0.02)
