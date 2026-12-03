import numpy as np
import pytest

from urbanflood.storm import IDF, block, chicago, table

IDF_EXAMPLE = IDF(a=1500.0, b=10.0, c=0.75)


def test_block_total():
    h = block(30.0, 60, 5)
    assert h.total == pytest.approx(30.0)
    assert h.peak_intensity == pytest.approx(30.0)


@pytest.mark.parametrize("peak", [0.3, 0.4, 0.5])
def test_chicago_total_matches_idf(peak):
    h = chicago(IDF_EXAMPLE, 120, 5, peak)
    assert h.total == pytest.approx(float(IDF_EXAMPLE.depth(120)), rel=1e-12)
    assert np.all(h.depths >= 0)


def test_chicago_every_centred_window_holds_idf_depth():
    # The defining property: the 30-minute window around the peak holds the 30-minute IDF depth.
    h = chicago(IDF_EXAMPLE, 120, 1, 0.5)
    mid = len(h.depths) // 2
    assert h.depths[mid - 15:mid + 15].sum() == pytest.approx(float(IDF_EXAMPLE.depth(30)), rel=1e-9)


def test_chicago_peak_position():
    h = chicago(IDF_EXAMPLE, 100, 5, 0.3)
    assert int(np.argmax(h.depths)) in (5, 6)


def test_table_integrates_steps():
    h = table([0, 10, 20, 30], [12, 60, 6, 0], 5)
    assert h.total == pytest.approx((12 + 60 + 6) * 10 / 60)
    assert h.depths[2] == pytest.approx(5.0)


def test_bad_step():
    with pytest.raises(ValueError):
        block(10, 62, 5)
