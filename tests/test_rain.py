import numpy as np
import pytest

from urbanflood import lisflood
from urbanflood.raster import Grid
from urbanflood.storm import block


def test_roof_rain_moves_to_the_street_and_is_conserved():
    z = np.zeros((20, 30))
    buildings = np.zeros_like(z, dtype=bool)
    buildings[5:15, 10:20] = True
    runoff = np.full(z.shape, 0.5)
    setup = lisflood.Setup(dem=Grid(z, 0, 0, 1.0), rain=block(10, 10, 5), duration=600, runoff=Grid(runoff, 0, 0, 1.0),
                           buildings=buildings)
    w = lisflood.runoff_weights(setup)
    assert np.all(w[buildings] == 0)
    # open cells keep their share, roofs (impervious) add one full cell each
    assert w.sum() == pytest.approx(0.5 * (~buildings).sum() + buildings.sum())
    assert w[4, 15] > 0.5 and w[0, 0] == 0.5
    rain = lisflood.effective_rain(setup)
    assert rain.shape == (3, 20, 30) and np.all(rain[-1] == 0)
    assert np.isnan(lisflood.solver_dem(setup).values[buildings]).all()
