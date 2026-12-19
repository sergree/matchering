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

"""Measure integrated loudness and estimate true peak in blocks."""

import cmath
import math

import numpy as np
from scipy import signal

# ITU-R BS.1770-5, Annex 1
OVERSAMPLING = 4
GATE_BLOCK_SECONDS = 0.4
ABSOLUTE_GATE_LUFS = -70.0
RELATIVE_GATE_DB = 10.0
CALIBRATION_DB = -0.691
# The coefficients of the K-weighting filter are published for 48 kHz only
REFERENCE_RATE = 48000
SHELF_48K = ([1.53512485958697, -2.69169618940638, 1.19839281085285], [1.0, -1.69065929318241, 0.73248077421585])
HIGH_PASS_48K = ([1.0, -2.0, 1.0], [1.0, -1.99004745483398, 0.99007225036621])
# Match the high-pass gain to the published filter at this frequency or below Nyquist
REFERENCE_FREQUENCY = 20000.0
# Cumulative sums restart every 60 s. Filter state carries across all blocks.
BLOCK_SECONDS = 60
FILTER_BLOCK = 32768
TRUE_PEAK_RADIUS = 10


def __roots(polynomial: list[float]) -> tuple[complex, complex]:
    discriminant = cmath.sqrt(polynomial[1] ** 2 - 4 * polynomial[2])
    return (-polynomial[1] + discriminant) / 2, (-polynomial[1] - discriminant) / 2


def __move(roots: tuple[complex, complex], from_rate: int, to_rate: int) -> tuple[complex, complex]:
    def convert(z: complex) -> complex:
        # Undo the bilinear transform, then apply it at the new sample rate
        pole = 2 * from_rate * (z - 1) / (z + 1)
        return (1 + pole / (2 * to_rate)) / (1 - pole / (2 * to_rate))

    return convert(roots[0]), convert(roots[1])


def __polynomial(roots: tuple[complex, complex]) -> list[float]:
    return [1.0, float((-(roots[0] + roots[1])).real), float((roots[0] * roots[1]).real)]


def __response(numerator: list[float], denominator: list[float], rate: int, frequency: float) -> complex:
    z = np.exp(-2j * np.pi * frequency / rate)
    return (numerator[0] + numerator[1] / z + numerator[2] / z**2) / (
        denominator[0] + denominator[1] / z + denominator[2] / z**2
    )


def k_weighting(sample_rate: int) -> tuple[list[float], list[float], list[float], list[float]]:
    """Return shelf and high-pass coefficients in the order ``b1, a1, b2, a2``."""
    shelf_b, shelf_a = SHELF_48K
    high_pass_b, high_pass_a = HIGH_PASS_48K
    if sample_rate == REFERENCE_RATE:
        return shelf_b.copy(), shelf_a.copy(), high_pass_b.copy(), high_pass_a.copy()

    # Preserve the frequency response of the 48 kHz filter
    zeros = __move(__roots([1.0, shelf_b[1] / shelf_b[0], shelf_b[2] / shelf_b[0]]), REFERENCE_RATE, sample_rate)
    poles = __move(__roots(shelf_a), REFERENCE_RATE, sample_rate)
    shelf_b = __polynomial(zeros)
    shelf_a = __polynomial(poles)
    # The shelf leaves direct current untouched
    gain = sum(shelf_a) / sum(shelf_b)
    shelf_b = [value * gain for value in shelf_b]

    zeros = __move(__roots([1.0, -2.0, 1.0]), REFERENCE_RATE, sample_rate)
    poles = __move(__roots(high_pass_a), REFERENCE_RATE, sample_rate)
    high_pass_b = __polynomial(zeros)
    high_pass_a = __polynomial(poles)
    reference = min(REFERENCE_FREQUENCY, 0.45 * sample_rate)
    gain = __response(*HIGH_PASS_48K, REFERENCE_RATE, reference) / __response(
        high_pass_b, high_pass_a, sample_rate, reference
    )
    high_pass_b = [float((value * gain).real) for value in high_pass_b]

    return shelf_b, shelf_a, high_pass_b, high_pass_a


def _sample_rate(rate: int | np.integer) -> int:
    if isinstance(rate, (bool, np.timedelta64)) or not isinstance(rate, (int, np.integer)) or rate <= 0:
        raise ValueError("sample_rate must be a positive integer")
    return int(rate)


def integrated_lufs(array: np.ndarray, sample_rate: int | np.integer) -> float | None:
    """Measure integrated loudness using both ITU-R BS.1770 gates.

    Return ``None`` if the track is shorter than one 400 ms block or
    no block passes the absolute gate.
    """
    sample_rate = _sample_rate(sample_rate)
    if array.ndim == 1:
        array = array[:, None]
    block = round(GATE_BLOCK_SECONDS * sample_rate)
    if len(array) < block:
        return None
    # The blocks overlap by three quarters
    if block < 4:
        raise ValueError("sample_rate is too low for the LUFS gating interval")
    hop = block // 4
    shelf_b, shelf_a, high_pass_b, high_pass_a = k_weighting(sample_rate)
    channels = array.shape[1]
    step = BLOCK_SECONDS * sample_rate
    shelf_state = np.zeros((2, channels))
    high_pass_state = np.zeros((2, channels))
    # Keep enough history for any gating window that crosses a chunk boundary
    carried = np.zeros(block - 1)
    powers = []
    for start in range(0, len(array), step):
        chunk = array[start : start + step]
        cumulative = np.empty(block + len(chunk))
        cumulative[0] = 0.0
        cumulative[1:block] = carried
        for offset in range(0, len(chunk), FILTER_BLOCK):
            part = chunk[offset : offset + FILTER_BLOCK]
            filtered, shelf_state = signal.lfilter(shelf_b, shelf_a, part, axis=0, zi=shelf_state)
            filtered, high_pass_state = signal.lfilter(high_pass_b, high_pass_a, filtered, axis=0, zi=high_pass_state)
            energy = cumulative[block + offset : block + offset + len(part)]
            squared = filtered.real
            np.square(squared, out=squared)
            if channels == 2:
                np.add(squared[:, 0], squared[:, 1], out=energy)
            else:
                np.sum(squared, axis=1, out=energy)

        carried[:] = cumulative[1 - block :]
        np.cumsum(cumulative, out=cumulative)

        # Blocks end on the hop grid, the first one a block after the start of the track
        first_end = max(block, block + ((start - block) // hop + 1) * hop)
        offsets = np.arange(first_end, min(len(array), start + len(chunk)) + 1, hop) - start
        powers.extend((cumulative[offsets + block - 1] - cumulative[offsets - 1]).tolist())
    if not powers:
        return None
    power = np.asarray(powers) / block
    loudness = CALIBRATION_DB + 10 * np.log10(np.maximum(power, 1e-30))
    gated = power[loudness > ABSOLUTE_GATE_LUFS]
    if not len(gated):
        return None
    relative = CALIBRATION_DB + 10 * np.log10(gated.mean()) - RELATIVE_GATE_DB
    # BS.1770-5, Annex 1, equation 7: a block has to pass both gates
    included = loudness > max(ABSOLUTE_GATE_LUFS, relative)
    return float(CALIBRATION_DB + 10 * np.log10(power[included].mean()))


def _peak_phases(dtype: np.dtype) -> list[np.ndarray]:
    # Match the Kaiser filter and centering of scipy.signal.resample_poly(x, 4, 1)
    length = 2 * TRUE_PEAK_RADIUS * OVERSAMPLING + 1
    taps = signal.firwin(length, 1 / OVERSAMPLING, window=("kaiser", 5.0))
    if dtype.kind in "fc":
        taps = taps.astype(dtype, copy=False)
    taps *= OVERSAMPLING
    return [taps[p::OVERSAMPLING][::-1] for p in range(OVERSAMPLING)]


def true_peak_db(array: np.ndarray, sample_rate: int | np.integer) -> float | None:
    """Estimate true peak in dBTP by oversampling fourfold.

    Return ``None`` for empty input or digital silence.
    """
    sample_rate = _sample_rate(sample_rate)
    if not array.size:
        return None
    if array.ndim == 1:
        array = array[:, None]
    channels = array.shape[1]
    phases = _peak_phases(array.dtype)
    radius = TRUE_PEAK_RADIUS
    step = min(FILTER_BLOCK, BLOCK_SECONDS * sample_rate)
    peak = 0.0
    for start in range(0, len(array), step):
        first = start - radius
        last = min(len(array), start + step) + radius
        part = array[max(0, first) : last]
        if first < 0 or last > len(array):
            part = np.pad(part, ((max(0, -first), max(0, last - len(array))), (0, 0)))

        # Each row follows one channel through the interleaved frames
        windows = np.lib.stride_tricks.sliding_window_view(part.ravel(), 2 * radius * channels + 1)[:, ::channels]
        for phase in phases:
            # Only the first phase spans the full window
            samples = np.einsum("ij,j->i", windows[:, -len(phase) :], phase)
            loudest = float(np.max(np.abs(samples)))
            if math.isnan(loudest):
                return math.nan
            peak = max(peak, loudest)
    return 20 * math.log10(peak) if peak > 0 else None
