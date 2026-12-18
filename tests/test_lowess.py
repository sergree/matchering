"""
Matchering - Audio Matching and Mastering Python Library
Copyright (C) 2016-2027 Sergree

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.

This program is distributed in the hope that it will be useful,
but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
GNU General Public License for more details.

You should have received a copy of the GNU General Public License
along with this program.  If not, see <https://www.gnu.org/licenses/>.
"""

import numpy as np
import pytest

from matchering import _lowess
from matchering.dsp import smooth_lowess


def test_default_eq_grid_matches_statsmodels() -> None:
    # Sample both edges, the first centered window and interpolated points between fits
    curve = np.zeros(8193)
    curve[[0, 150, 151, 4096, 4098, -10, -1]] = [1, 0.25, -0.2, 1, -0.75, -0.5, 1]
    result = smooth_lowess(curve, frac=0.0375, it=0, delta=0.001)
    expected = [
        0.018794909928392615,
        0.018022606897095585,
        0.0002810232785493224,
        0.001410852857493514,
        0.009854438336763425,
        0.009940526480897022,
        0.010028297043305523,
    ]
    np.testing.assert_allclose(result[[0, 5, 153, 4102, -3, -2, -1]], expected, rtol=0, atol=1e-14)


@pytest.mark.parametrize(("size", "frac", "delta"), [(8193, 0.0375, 0.0), (16385, 0.0375, 0.001), (8193, 0.3, 0.001)])
def test_reused_weights_match_blockwise_fits(monkeypatch, size: int, frac: float, delta: float) -> None:
    mid, side = np.random.default_rng(42).standard_normal((2, size))
    _lowess._prepare.cache_clear()
    smooth_lowess(mid, frac, 0, delta)
    cached = smooth_lowess(side, frac, 0, delta)
    assert _lowess._prepare.cache_info().hits == 1
    assert _lowess._prepare(size, int(size * frac), delta) is not None

    monkeypatch.setattr(_lowess, "_MAX_CACHE_BYTES", 0)
    _lowess._prepare.cache_clear()
    try:
        separate = smooth_lowess(side, frac, 0, delta)
        assert _lowess._prepare(size, int(size * frac), delta) is None
    finally:
        _lowess._prepare.cache_clear()
    np.testing.assert_allclose(cached, separate, rtol=0, atol=1e-14)


def test_robust_passes_reweight_an_outlier() -> None:
    curve = np.array([0, 2, 1, -1, 0.5, 3, -2, 7, 9, 150, 4, 0, 1, 0, 5])
    result = smooth_lowess(curve, frac=0.5, it=2, delta=0.2)
    expected = [0.808127870458, 3.139013720866, 4.704496276835, 2.225635564442, 3.197033304189]
    np.testing.assert_allclose(result[[0, 6, 9, 13, 14]], expected, rtol=0, atol=1e-11)


def test_missing_values_leave_gaps_in_the_frequency_grid() -> None:
    curve = np.array([2, 1, np.nan, 3, -4, np.inf, 2, 1, 4, 2, -1])
    result = smooth_lowess(curve, frac=0.75, it=0, delta=0)
    assert result.shape == (9,)
    np.testing.assert_allclose(
        result[[0, 2, 4, -1]], [2.122611285688, 0.116283520466, 0.557745088778, 0.386750881302], rtol=0, atol=1e-11
    )


def test_too_few_neighbors_preserve_each_sample() -> None:
    curve = np.array([1.0, -0.0, 0.0, 0.5, -0.5])
    assert smooth_lowess(curve, frac=0.1, it=2, delta=0).tobytes() == curve.tobytes()


def test_zero_residual_scale() -> None:
    with np.errstate(divide="raise", invalid="raise"):
        result = smooth_lowess(np.zeros(33), frac=0.3, it=2, delta=0.1)
    np.testing.assert_array_equal(result, np.zeros(33))
