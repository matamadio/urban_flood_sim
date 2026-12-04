"""Offline checks of the BURGER reader on a tiny NetCDF in the released file's layout."""
import math
from pathlib import Path

import numpy as np
import pytest

from urbanflood.pipeline import burger
from urbanflood.pipeline.prepare import prepare
from urbanflood.pipeline.aoi import Area

HOURS = (1, 3, 6, 12, 24)
PERIODS = (2, 5, 10, 20, 50, 100, 200)


def truth(d: float, t: float) -> float:
    """Intensity (mm/h) of the synthetic field: Gumbel in T, power law in d."""
    return (20 + 8 * -math.log(-math.log(1 - 1 / t))) * d ** -0.6


def make(path: Path, filled: list[tuple[int, int]] = (), lat0=45.45, lon0=9.05, n=8) -> Path:
    """An 8 x 8 piece of the 0.1° grid, north to south, int16 mm/h x 0.01, fill -9999 at `filled` cells."""
    import netCDF4

    with netCDF4.Dataset(path, "w") as d:
        d.createDimension("lat", n)
        d.createDimension("lon", n)
        d.createVariable("lat", "f4", ("lat",))[:] = lat0 - 0.1 * np.arange(n)
        d.createVariable("lon", "f4", ("lon",))[:] = lon0 + 0.1 * np.arange(n)
        d.setncattr("name", "BURGER")
        d.setncattr("version", "1.0")
        d.setncattr("license", "CC BY-NC-SA 4.0")
        for h in HOURS:
            for t in PERIODS:
                v = d.createVariable(f"{h}hr_{t}yr", "i2", ("lat", "lon"), fill_value=-9999)
                v.scale_factor = 0.01
                v.units = "mm/h"
                field = np.full((n, n), truth(h, t))
                for r, c in filled:
                    field[r, c] = np.nan
                v[:] = np.ma.masked_array(np.nan_to_num(field), np.isnan(field))
        d.createVariable("spatial_ref", "i8")
    return path


@pytest.fixture(autouse=True)
def cache(tmp_path, monkeypatch):
    monkeypatch.setenv("URBANFLOOD_CACHE", str(tmp_path / "cache"))


def test_layers_and_design(tmp_path):
    f = make(tmp_path / "b.nc")
    import netCDF4
    with netCDF4.Dataset(f) as d:
        assert burger.layers(d) == (list(HOURS), list(PERIODS))
    out = burger.design(45.15, 9.35, 100, f)
    assert out["cell"]["lat"] == pytest.approx(45.15, abs=1e-4) and out["cell"]["lon"] == pytest.approx(9.35, abs=1e-4)
    for h in HOURS:
        assert out["depths_mm"][f"{h}h"] == pytest.approx(truth(h, 100) * h, abs=0.06 * h)
    assert out["idf_max_misfit"] < 0.02
    assert out["licence"].startswith("CC BY-NC-SA") and len(out["file"]["sha256"]) == 64
    assert "interpolated_between_years" not in out
    assert set(out) >= {"source", "licence", "return_period_years", "cell", "depths_mm", "idf", "caveat"}


def test_filled_cell_takes_nearest_valid(tmp_path):
    f = make(tmp_path / "b.nc", filled=[(3, 3), (3, 4)])
    out = burger.design(45.15, 9.35, 100, f)            # cell (3, 3) is filled
    assert out["cell"]["distance_km"] > 5
    assert (out["cell"]["lat"], out["cell"]["lon"]) != pytest.approx((45.15, 9.35), abs=1e-4)
    assert out["depths_mm"]["1h"] == pytest.approx(truth(1, 100), abs=0.06)


def test_no_data_nearby_is_an_error(tmp_path):
    f = make(tmp_path / "b.nc", filled=[(r, c) for r in range(8) for c in range(8)])
    with pytest.raises(RuntimeError, match="no data"):
        burger.design(45.15, 9.35, 100, f)


def test_return_period_interpolation_and_range(tmp_path):
    f = make(tmp_path / "b.nc")
    out = burger.design(45.15, 9.35, 30, f)
    assert out["interpolated_between_years"] == [20, 50]
    assert out["depths_mm"]["1h"] == pytest.approx(truth(1, 30), rel=0.01)   # linear in the Gumbel variate
    with pytest.raises(ValueError, match="return periods"):
        burger.design(45.15, 9.35, 500, f)


def test_checksum_is_cached(tmp_path):
    f = make(tmp_path / "b.nc")
    first = burger.checksum(f)
    assert first == burger.checksum(f)
    assert (tmp_path / "cache" / "checksums.json").exists()


def test_prepare_refuses_burger_without_file(tmp_path):
    area = Area.parse("9.1,45.1,9.12,45.11")
    with pytest.raises(ValueError, match="rainfall-file"):
        prepare(area, tmp_path / "case", rainfall_source="burger")
    with pytest.raises(ValueError, match="unknown"):
        prepare(area, tmp_path / "case", rainfall_source="gpex")
