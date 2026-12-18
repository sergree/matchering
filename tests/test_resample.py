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

from matchering import Config, _resample, check


@pytest.mark.parametrize(
    ("source", "rate", "expected"),
    [
        (
            48000,
            44100,
            [0.842757218932427, -0.00881931685914, -0.00027443856324, 0.025388874767172, 0.009822452912211],
        ),
        (
            96000,
            32000,
            [0.303380235450839, -0.00003849736649, -0.00000025108321, 0.074672189415981, -0.025526800811592],
        ),
        (
            44100,
            48000,
            [0.917366214303843, 0.03168098044586, 0.00470943700390, -0.023800919247214, -0.011420482802221],
        ),
        (
            44117,
            48000,
            [0.917366214303843, 0.03044707811800, 0.00388631392313, -0.002767283151217, 0.014670329136575],
        ),
    ],
)
def test_kaiser_best_response(source: int, rate: int, expected: list[float]) -> None:
    # Sample the track edges and the filter tails of resampy 0.4.3 (kaiser_best)
    data = np.zeros((941, 2))
    data[[0, 41, 932], 0] = [1, -0.5, 0.5]
    actual = _resample.resample(data, source, rate)
    assert actual.shape == (len(data) * rate // source, 2)
    np.testing.assert_allclose(actual[[0, 49, 54, -3, -1], 0], expected, rtol=0, atol=1e-12)
    assert not actual[:, 1].any()


def test_fractional_positions_match_resampy_after_a_block_boundary() -> None:
    data = np.zeros((150020, 1))
    data[150000] = 1
    actual = _resample.resample(data, 48000, 44100)
    # Adjacent samples straddle the impulse. Rounding the phase once per cycle loses this asymmetry.
    expected = [0.5796102347736934, 0.5796102347484886]
    np.testing.assert_allclose(actual[137812:137814, 0], expected, rtol=0, atol=1e-12)


@pytest.mark.parametrize(("source", "rate"), [(48000, 44100), (44100, 96000), (44117, 48000)])
def test_block_boundaries_preserve_phase_and_filter_tails(monkeypatch, source: int, rate: int) -> None:
    data = np.random.default_rng(42).standard_normal((5003, 2))
    expected = _resample.resample(data, source, rate)
    monkeypatch.setattr(_resample, "_BLOCK_FRAMES", 701)
    monkeypatch.setattr(_resample, "_MAX_COEFFICIENTS", 48000)
    np.testing.assert_array_equal(_resample.resample(data, source, rate), expected)


@pytest.mark.parametrize("dtype", [np.float32, np.int16])
def test_check_resamples_mono_to_float32_stereo(dtype) -> None:
    data = np.zeros((5003, 1), dtype=dtype)
    data[100] = 100
    actual, rate = check(data, 48000, Config(), "reference")
    assert rate == 44100
    assert actual.dtype == np.float32
    assert actual.shape == (len(data) * rate // 48000, 2)
    assert actual.max() > 50
    np.testing.assert_array_equal(actual[:, 0], actual[:, 1])
