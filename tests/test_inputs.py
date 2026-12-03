import json

import numpy as np
import pytest

from urbanflood import lisflood
from urbanflood.raster import Grid
from urbanflood.storm import block


def setup(**kw):
    dem = Grid(np.zeros((10, 20)), 1000.0, 2000.0, 2.0)
    return lisflood.Setup(dem=dem, rain=block(10, 10, 5), duration=900, free=(), **kw)


def test_point_inflow_is_written_per_unit_width(tmp_path):
    f = lisflood.Inflow(1010.0, 2010.0, [0, 60, 120], [0, 5.0, 0], "culvert")
    lisflood.write(setup(inflows=[f], gauges=[(1001.0, 2001.0)], gauge_every=30), tmp_path)
    bdy = (tmp_path / "inflows.bdy").read_text().splitlines()
    assert bdy[1:3] == ["in0", "3\tseconds"] and bdy[4] == "2.5\t60"  # 5 m3/s over a 2 m cell
    assert "P\t1010.000\t2010.000\tQVAR\tin0" in (tmp_path / "edges.bci").read_text()
    assert (tmp_path / "gauges.stage").read_text() == "1\n1001.000\t2001.000\n"
    par = (tmp_path / "run.par").read_text()
    assert "stagefile\tgauges.stage" in par and "massint\t30" in par
    inputs = json.loads((tmp_path / "inputs.json").read_text())
    assert inputs["inflow_m3"] == pytest.approx(300.0)


def test_points_outside_the_grid_are_refused(tmp_path):
    with pytest.raises(ValueError):
        lisflood.write(setup(gauges=[(999.0, 2001.0)]), tmp_path)
    with pytest.raises(ValueError):
        lisflood.write(setup(inflows=[lisflood.Inflow(1041.0, 2001.0, [0, 1], [1, 1])]), tmp_path)


def test_fv1_par(tmp_path):
    par = lisflood.write(setup(solver="fv1"), tmp_path).read_text()
    assert "\nfv1\n" in par and "acceleration" not in par and "theta" not in par
