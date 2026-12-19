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

from matchering import Config, LimiterConfig
from matchering.limiter import limit

SAMPLE_RATE = 44100


@pytest.mark.parametrize("hold", [0.03, 0.05])
def test_one_and_two_sample_hold_preserve_the_envelope_length(hold: float) -> None:
    config = Config(limiter=LimiterConfig(hold=hold))
    samples = np.full((5000, 2), 1.2)
    limited = limit(samples, config)
    assert limited.shape == samples.shape
    assert 0 < np.abs(limited).max() <= config.threshold + 1e-12


@pytest.mark.parametrize("channels", [1, 2, 4])
@pytest.mark.parametrize("dtype", [np.float32, np.float64])
def test_limiter_applies_the_same_gain_to_every_channel(channels, dtype) -> None:
    mono = np.random.default_rng(42).standard_normal(SAMPLE_RATE).astype(dtype)
    # Identical samples have the same gain envelope regardless of the channel count
    stereo = np.column_stack((mono, mono))
    expected = limit(stereo, Config())[:, 0]
    audio = np.repeat(mono[:, None], channels, axis=1)
    limited = limit(audio, Config())
    assert limited.dtype == np.float64
    assert np.array_equal(limited, np.repeat(expected[:, None], channels, axis=1))


def test_limiter_bypasses_rounding_noise_at_the_threshold() -> None:
    config = Config()
    audio = np.zeros((SAMPLE_RATE, 2))
    audio[0, 1] = config.threshold * 1.000009
    assert limit(audio, config) is audio
    audio[-1, 0] = config.threshold * 1.000011
    assert np.abs(limit(audio, config)).max() <= config.threshold + 1e-12


def test_limiter_leaves_its_input_untouched() -> None:
    array = np.random.default_rng(6).standard_normal((SAMPLE_RATE, 2)) * 1.5
    before = array.copy()
    limited = limit(array, Config())
    assert np.array_equal(array, before)
    assert np.abs(limited).max() < np.abs(array).max()


def test_limiter_reduces_both_channels_before_a_peak_on_the_left() -> None:
    samples = np.full((SAMPLE_RATE, 2), 0.25)
    peak = SAMPLE_RATE // 2
    samples[peak, 0] = 2.0

    limited = limit(samples, Config())

    left, right = limited[peak - 20]
    assert 0 < right < 0.20
    assert left == right
