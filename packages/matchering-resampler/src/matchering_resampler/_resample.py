# Matchering Resampler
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
#
# Filter design and interpolation adapted from resampy 0.4.3
# https://github.com/bmcfee/resampy/tree/0.4.3
#
# ISC License
#
# Copyright (c) 2016, Brian McFee
#
# Permission to use, copy, modify, and/or distribute this software for any
# purpose with or without fee is hereby granted, provided that the above
# copyright notice and this permission notice appear in all copies.
#
# THE SOFTWARE IS PROVIDED "AS IS" AND THE AUTHOR DISCLAIMS ALL WARRANTIES
# WITH REGARD TO THIS SOFTWARE INCLUDING ALL IMPLIED WARRANTIES OF
# MERCHANTABILITY AND FITNESS. IN NO EVENT SHALL THE AUTHOR BE LIABLE FOR
# ANY SPECIAL, DIRECT, INDIRECT, OR CONSEQUENTIAL DAMAGES OR ANY DAMAGES
# WHATSOEVER RESULTING FROM LOSS OF USE, DATA OR PROFITS, WHETHER IN AN
# ACTION OF CONTRACT, NEGLIGENCE OR OTHER TORTIOUS ACTION, ARISING OUT OF
# OR IN CONNECTION WITH THE USE OR PERFORMANCE OF THIS SOFTWARE.

"""Blockwise resampling with a Kaiser-windowed sinc filter."""

from fractions import Fraction
from functools import cache

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view
from numpy.typing import ArrayLike

# Parameters of resampy's kaiser_best filter
# https://github.com/bmcfee/resampy/blob/0.4.3/resampy/filters.py#L10-L18
_ZERO_CROSSINGS = 50
_PRECISION = 2**13
_ROLLOFF = 0.9173473712608761
_BETA = 12.98458524704046

_BLOCK_FRAMES = 131_072
_MAX_COEFFICIENTS = 131_072


@cache
def _kaiser_best() -> np.ndarray:
    """Build the right half of the symmetric filter once, on first use."""
    size = _ZERO_CROSSINGS * _PRECISION
    sinc = _ROLLOFF * np.sinc(_ROLLOFF * np.arange(size + 1) / _PRECISION)
    curve = sinc * np.kaiser(2 * size + 1, _BETA)[size:]
    curve.flags.writeable = False
    return curve


def _kernels(curve: np.ndarray, step: int, scale: float, phases: np.ndarray) -> np.ndarray:
    """One filter per fractional input position, with taps in sample order."""
    taps = np.arange(len(curve) // step) * step

    def wing(distance: np.ndarray) -> np.ndarray:
        start = distance[:, None] * _PRECISION
        offset = start.astype(np.int64)
        index = offset + taps
        # resampy uses only complete filter steps on each side
        valid = index + step <= len(curve)
        index[~valid] = 0
        left = curve[index]
        right = curve.take(index + 1, mode="clip")
        return np.where(valid, left + (start - offset) * (right - left), 0.0)

    left = phases * scale
    return np.concatenate((wing(left)[:, ::-1], wing(scale - left)), axis=1)


def _windows(data: np.ndarray, first: int, last: int, radius: int) -> np.ndarray:
    """Read both sides of each block from the track. Only the track ends get zero padding."""
    start = first - radius + 1
    stop = last + radius + 1
    lo, hi = max(0, start), min(len(data), stop)
    block = np.zeros((data.shape[1], stop - start), dtype=np.result_type(data, np.float64))
    block[:, lo - start : hi - start] = data[lo:hi].T
    return sliding_window_view(block, 2 * radius, axis=1)


def resample(data: ArrayLike, source_rate: float, target_rate: float) -> np.ndarray:
    """Change the sample rate of mono or multichannel audio.

    Parameters
    ----------
    data : array_like
        Real samples with shape ``(frames,)`` or ``(frames, channels)``.
        Each column is a separate channel.
    source_rate, target_rate : float
        Input and output rates in Hz. Both must be positive and finite.

    Returns
    -------
    ndarray
        Audio with ``floor(frames * target_rate / source_rate)`` frames
        and the original channel layout. Equal rates return a copy.
        When the rate changes, floating-point samples keep their dtype
        and integer samples become ``float32`` in their original units.
        No normalization or clipping.

    Raises
    ------
    TypeError
        If the samples have a nonnumeric, boolean, or complex dtype.
    ValueError
        If the input is empty, the shape or rates are invalid, the result
        would have no frames, or downsampling exceeds the filter resolution.

    Notes
    -----
    The resampler builds the ``kaiser_best`` filter table once and reuses
    it across calls. Within each block, output positions with the same
    fractional offset can share filter coefficients. Only the ends of the
    track get zero padding.

    Examples
    --------
    >>> import numpy as np
    >>> from matchering_resampler import resample
    >>> t = np.arange(48000) / 48000
    >>> tone = np.sin(2 * np.pi * 440 * t)
    >>> resample(tone, 48000, 44100).shape
    (44100,)
    """
    if not (0 < source_rate < np.inf and 0 < target_rate < np.inf):
        raise ValueError("Sample rates must be positive and finite")
    samples = np.asarray(data)
    if samples.ndim not in (1, 2) or not samples.size:
        raise ValueError("Expected audio with shape (frames,) or (frames, channels)")
    if samples.dtype.kind not in "iuf":
        raise TypeError("Audio samples must be real numbers")
    if source_rate == target_rate:
        return samples.copy()

    mono = samples.ndim == 1
    audio = samples[:, None] if mono else samples
    ratio = Fraction(float(target_rate)) / Fraction(float(source_rate))
    result = _convert(audio, ratio)
    return result[:, 0] if mono else result


def _convert(data: np.ndarray, ratio: Fraction) -> np.ndarray:
    up, down = ratio.as_integer_ratio()
    frames = len(data) * up // down
    if not frames:
        raise ValueError("The input is too short to resample")
    scale = min(1.0, float(ratio))
    step = int(scale * _PRECISION)
    if not step:
        raise ValueError("The downsampling ratio exceeds the filter resolution")

    curve = _kaiser_best()
    if scale < 1:
        curve = curve * scale
    radius = len(curve) // step
    dtype = np.float32 if np.issubdtype(data.dtype, np.integer) else data.dtype
    result = np.empty_like(data, shape=(frames, data.shape[1]), dtype=dtype)

    max_rows = max(1, _MAX_COEFFICIENTS // (2 * radius))
    size = max(1, int(_BLOCK_FRAMES * scale)) if up <= max_rows else max_rows
    increment = 1.0 / float(ratio)
    for start in range(0, frames, size):
        out = result[start : start + size]
        positions = np.arange(start, start + len(out)) * increment
        centers = positions.astype(np.int64)
        phases = positions - centers
        windows = _windows(data, int(centers[0]), int(centers[-1]), radius)
        offsets = centers - centers[0]
        if up > max_rows:
            # When a phase cycle exceeds the budget, use one row per output frame
            rows = _kernels(curve, step, scale, phases)
            np.einsum("cnt,nt->nc", windows[:, offsets], rows, out=out, casting="same_kind")
            continue

        # Reuse a filter every 'up' frames until rounding changes the fractional position.
        # Walk backwards so each run ends at the next change for the same phase.
        changes = np.flatnonzero(phases[up:] != phases[:-up]) + up
        starts = np.concatenate((np.arange(min(up, len(out))), changes))[::-1]
        stops = [len(out)] * up
        for first in range(0, len(starts), max_rows):
            indices = starts[first : first + max_rows]
            rows = _kernels(curve, step, scale, phases[indices])
            for index, row in zip(indices.tolist(), rows, strict=True):
                phase = index % up
                dest = out[index : stops[phase] : up]
                stops[phase] = index
                samples = windows[:, offsets[index] :: down][:, : len(dest)]
                np.einsum("cnt,t->nc", samples, row, out=dest, casting="same_kind")
    return result
