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

from matchering_resampler import _resample, resample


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
    actual = resample(data, source, rate)
    assert actual.shape == (len(data) * rate // source, 2)
    np.testing.assert_allclose(actual[[0, 49, 54, -3, -1], 0], expected, rtol=0, atol=1e-12)
    assert not actual[:, 1].any()


def test_fractional_positions_match_resampy_after_a_block_boundary() -> None:
    data = np.zeros((150020, 1))
    data[150000] = 1
    actual = resample(data, 48000, 44100)
    # Adjacent samples straddle the impulse. Rounding the phase once per cycle loses this asymmetry.
    expected = [0.5796102347736934, 0.5796102347484886]
    np.testing.assert_allclose(actual[137812:137814, 0], expected, rtol=0, atol=1e-12)


@pytest.mark.parametrize(("source", "rate"), [(48000, 44100), (44100, 96000), (44117, 48000)])
def test_block_boundaries_preserve_phase_and_filter_tails(monkeypatch, source: int, rate: int) -> None:
    data = np.random.default_rng(42).standard_normal((5003, 2))
    expected = resample(data, source, rate)
    monkeypatch.setattr(_resample, "_BLOCK_FRAMES", 701)
    monkeypatch.setattr(_resample, "_MAX_COEFFICIENTS", 48000)
    np.testing.assert_array_equal(resample(data, source, rate), expected)


@pytest.mark.parametrize("dtype", [np.float32, np.float64, np.int16])
def test_mono_and_independent_channels(dtype):
    samples = np.arange(600, dtype=dtype).reshape(100, 6)
    result = resample(samples, 48000, 44100)
    assert result.dtype == (np.float32 if dtype == np.int16 else dtype)
    assert result.shape == (91, 6)
    if dtype == np.float32:
        expected = resample(samples.astype(np.float64), 48000, 44100)
        np.testing.assert_array_equal(result, expected.astype(np.float32))
    for channel in range(samples.shape[1]):
        mono = resample(samples[:, channel], 48000, 44100)
        np.testing.assert_array_equal(mono, result[:, channel])


def test_fractional_rate_uses_the_same_ratio_as_integer_rates():
    samples = np.arange(32, dtype=np.float64)
    expected = resample(samples, 44101, 48000)
    np.testing.assert_array_equal(resample(samples, 22050.5, 24000), expected)


def test_equal_rates_return_an_independent_copy():
    samples = np.arange(12, dtype=np.int16)
    result = resample(samples, 48000, 48000)
    assert result.dtype == samples.dtype
    np.testing.assert_array_equal(result, samples)
    assert not np.shares_memory(result, samples)


@pytest.mark.parametrize("shape", [(), (0,), (8, 0), (3, 8, 2)])
def test_invalid_audio_shape(shape):
    with pytest.raises(ValueError, match="shape"):
        resample(np.empty(shape), 48000, 44100)


@pytest.mark.parametrize(("source", "target"), [(0, 48000), (48000, -1), (44100, np.nan), (np.inf, 48000)])
def test_invalid_rate(source, target):
    with pytest.raises(ValueError, match="positive and finite"):
        resample([1, 2], source, target)


@pytest.mark.parametrize("dtype", [complex, object, bool])
def test_samples_must_be_real_numbers(dtype) -> None:
    with pytest.raises(TypeError, match="real numbers"):
        resample(np.ones(32, dtype=dtype), 44100, 48000)


def test_too_short_for_a_single_output_frame():
    with pytest.raises(ValueError, match="too short"):
        resample([1.0], 48000, 44100)
