# Matchering - Audio Matching and Mastering Python Library
# Copyright (C) 2016-2027 Sergree
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.

"""Shape a shared gain envelope for all channels with sliding windows and IIR filters."""

import math

import numpy as np
from scipy import signal
from scipy.ndimage import maximum_filter1d

from ..defaults import Config
from ..dsp import rectify
from ..log import debug
from ..utils import make_odd, ms_to_samples


def __sliding_window_fast(array: np.ndarray, window_size: int, mode: str = "attack") -> np.ndarray:
    if mode == "attack":
        window_size = make_odd(window_size)
        return maximum_filter1d(array, size=(2 * window_size - 1))
    half_window_size = (window_size - 1) // 2
    padded = np.pad(array, (half_window_size, 0))
    return maximum_filter1d(padded, size=window_size)[: len(array)]


def __process_attack(array: np.ndarray, config: Config) -> tuple[np.ndarray, np.ndarray]:
    attack = ms_to_samples(config.limiter.attack, config.internal_sample_rate)

    slided_input = __sliding_window_fast(array, attack, mode="attack")

    coef = math.exp(config.limiter.attack_filter_coefficient / attack)
    b = [1 - coef]
    a = [1, -coef]
    output = signal.filtfilt(b, a, slided_input)

    return output, slided_input


def __process_release(array: np.ndarray, config: Config) -> np.ndarray:
    hold = ms_to_samples(config.limiter.hold, config.internal_sample_rate)

    slided_input = __sliding_window_fast(array, hold, mode="hold")

    b, a = signal.butter(
        config.limiter.hold_filter_order,
        config.limiter.hold_filter_coefficient,
        fs=config.internal_sample_rate,
    )
    hold_output = signal.lfilter(b, a, slided_input)

    b, a = signal.butter(
        config.limiter.release_filter_order,
        config.limiter.release_filter_coefficient / config.limiter.release,
        fs=config.internal_sample_rate,
    )
    release_output = signal.lfilter(b, a, np.maximum(slided_input, hold_output))

    return np.maximum(hold_output, release_output)


def _limit(array: np.ndarray, config: Config) -> tuple[np.ndarray, float]:
    # The limited array and the deepest dip of its gain envelope, 1.0 when no gain was needed
    debug("The limiter is started. Preparing the gain envelope...")
    hard_clip = rectify(array, config.threshold)

    # Rectification puts every sample at or above 1
    peak = hard_clip.max(initial=1.0)
    if np.isclose(peak, 1.0):
        debug("The limiter is not needed!")
        return array, 1.0

    # The envelope stores 1 - gain. Rounding it to one would mute the peak.
    if 1.0 - 1.0 / peak == 1.0:
        raise FloatingPointError("The limiter gain is too small to represent")

    # Each float64 envelope takes about 300 MiB for 15 minutes at 44.1 kHz
    np.divide(1.0, hard_clip, out=hard_clip)
    np.subtract(1.0, hard_clip, out=hard_clip)

    debug("Modifying the gain envelope: attack stage...")
    gain, peaks = __process_attack(hard_clip, config)

    debug("Modifying the gain envelope: hold / release stage...")
    release = __process_release(peaks, config)
    del peaks

    debug("Finalizing the gain envelope...")
    np.maximum(hard_clip, gain, out=gain)
    np.maximum(gain, release, out=gain)
    np.subtract(1.0, gain, out=gain)
    del hard_clip, release

    # Applying gain per channel is faster on interleaved audio
    limited = np.empty_like(array, dtype=np.result_type(array, gain))
    for channel in range(array.shape[1]):
        np.multiply(array[:, channel], gain, out=limited[:, channel])
    # With custom filter orders the envelope can overshoot and change sign
    np.abs(gain, out=gain)
    return limited, float(gain.min())


def limit(array: np.ndarray, config: Config) -> np.ndarray:
    """Limit sample peaks with one gain envelope shared by all channels.

    Pass a floating-point array with one frame per row at the configured
    sample rate. If the limiter needs no gain reduction, it returns the
    original array. The threshold applies to sample peaks, so true peaks
    can exceed it.
    """
    return _limit(array, config)[0]
