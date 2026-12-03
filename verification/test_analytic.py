"""Verification against exact results: conservation, still water, and the kinematic-wave plane.

Each case runs the real LISFLOOD-FP binary with the same writer the tool uses, so a pass checks both the engine
and our side of the input files (rain timing, units, orientation, boundaries).
"""
import numpy as np
import pytest

from urbanflood import lisflood
from urbanflood.raster import Grid
from urbanflood.results import Results
from urbanflood.storm import IDF, block, chicago

pytestmark = pytest.mark.engine


def bowl(rows=60, cols=80, cell=2.0) -> Grid:
    """A closed basin with a sloping floor and a bump, so water has to flow to settle."""
    y, x = np.mgrid[0:rows, 0:cols] * cell
    z = 0.002 * (x - cols * cell / 2) ** 2 / 10 + 0.001 * (y - rows * cell / 2) ** 2 / 10 + 0.01 * x
    z += 0.8 * np.exp(-((x - 60) ** 2 + (y - 60) ** 2) / 200.0)
    return Grid(z, 0.0, 0.0, cell, None)


def run(tmp_path, setup, binary):
    r = lisflood.run(lisflood.write(setup, tmp_path), binary)
    assert r.ok(), r.log[-2000:]
    return Results(tmp_path)


def test_closed_basin_keeps_every_drop(tmp_path, engine):
    """Spatially varying effective rain in a walled basin: stored volume = rain x runoff share x area."""
    dem = bowl()
    runoff = np.where(np.arange(dem.shape[1])[None, :] < 40, 1.0, 0.3) * np.ones(dem.shape)
    storm = chicago(IDF(1500.0, 10.0, 0.75), 60, 5, 0.4)
    setup = lisflood.Setup(dem=dem, rain=storm, runoff=dem.like(runoff), duration=5400, free=(), save_every=900)
    res = run(tmp_path, setup, engine)

    expected = float((storm.total / 1000.0) * (runoff * dem.cell_area).sum())
    stored = float(np.nansum(res.depth_at(len(res.snapshots()) - 1).values) * dem.cell_area)
    reported = float(res.mass()["Vol"][-1])
    assert stored == pytest.approx(expected, rel=5e-3)
    assert reported == pytest.approx(expected, rel=5e-3)


def test_still_water_stays_still(tmp_path, engine):
    """After the rain, the pond in the basin settles to a flat surface (well-balanced scheme)."""
    dem = bowl()
    setup = lisflood.Setup(dem=dem, rain=block(60.0, 30, 5), duration=6 * 3600, free=(), save_every=3600)
    res = run(tmp_path, setup, engine)
    last = res.depth_at(len(res.snapshots()) - 1).values
    wet = last > 0.05
    assert wet.sum() > 50
    surface = (dem.values + last)[wet]
    assert surface.max() - surface.min() < 0.005  # flat to 5 mm


def test_kinematic_plane_equilibrium(tmp_path, engine):
    """Steady rain on a 200 m plane of slope 0.01: outflow = rain x area, depth = (i x n / sqrt(S))^0.6.

    The kinematic-wave equilibrium (e.g. Woolhiser & Liggett 1967) is the reference the diffusive and inertial
    schemes approach on a plane this steep; 10 % on depth allows for that difference, the 1 m cells and the
    1 mm resolution of the depth files.
    """
    length, width, cell, slope, n = 200, 50, 1.0, 0.01, 0.03
    x = (np.arange(length) + 0.5) * cell
    dem = Grid(np.tile(slope * (length * cell - x), (width, 1)), 0.0, 0.0, cell, None)
    intensity = 100.0  # mm/h; equilibrium after about 13 minutes
    setup = lisflood.Setup(dem=dem, rain=block(intensity, 60, 5), manning=n, duration=3600, free=("E",),
                           save_every=1800)
    res = run(tmp_path, setup, engine)

    i = intensity / 1000 / 3600
    qout = res.mass()["Qout"][-1]
    # .mass prints Qout to 1 L/s: 0.4 % of this outflow.
    assert qout == pytest.approx(i * length * width * cell * cell, rel=0.01)

    depth = res.depth_at(len(res.snapshots()) - 1).values.mean(axis=0)
    for metres in (50, 100, 150):
        k = int(metres / cell)
        analytic = (i * x[k] * n / np.sqrt(slope)) ** 0.6
        assert depth[k] == pytest.approx(analytic, rel=0.10), f"x = {metres} m"


def test_street_grid_with_buildings_closes_water_balance(tmp_path, engine):
    """Rain on building blocks and streets draining off two edges: all rain, roofs included, reaches the streets,
    and rain = stored + outflow within 0.5 %. (Raising the buildings as 10 m blocks instead breaks this balance by
    up to 96 %; see docs/METHOD.md.)"""
    rows, cols, cell = 60, 80, 2.0
    y, x = (np.mgrid[0:rows, 0:cols] + 0.5) * cell
    ground = 10.0 - 0.01 * x - 0.004 * y
    blocks = ((x % 40) > 10) & ((y % 30) > 8)
    dem = Grid(ground, 0.0, 0.0, cell, None)
    storm = chicago(IDF(1500.0, 10.0, 0.75), 60, 5, 0.4)
    setup = lisflood.Setup(dem=dem, rain=storm, duration=5400, free=("E", "S"), manning=0.02, save_every=1800,
                           buildings=blocks)
    res = run(tmp_path, setup, engine)
    b = res.balance()
    assert b["rain_m3"] == pytest.approx(storm.total / 1000 * rows * cols * cell * cell, rel=1e-3)
    assert abs(b["residual_share"]) < 5e-3, b
