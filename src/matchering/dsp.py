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

"""Signal processing primitives for frame-major audio arrays."""

import numpy as np

from matchering_lowess import smooth as _smooth


def size(array: np.ndarray) -> int:
    """Return the length along the first axis, in frames for audio."""
    return array.shape[0]


def channel_count(array: np.ndarray) -> int:
    """Return the number of channel columns in an audio array."""
    return array.shape[1]


def is_mono(array: np.ndarray) -> bool:
    """Check for a single channel column in a two-dimensional array."""
    return array.shape[1] == 1


def is_stereo(array: np.ndarray) -> bool:
    """Check for two channel columns in a two-dimensional array."""
    return array.shape[1] == 2


def is_1d(array: np.ndarray) -> bool:
    """Check whether the input has a single axis."""
    return len(array.shape) == 1


def mono_to_stereo(array: np.ndarray) -> np.ndarray:
    """Duplicate a mono column to produce identical left and right channels."""
    return np.repeat(array, repeats=2, axis=1)


def count_max_peaks(array: np.ndarray) -> tuple[float, int | np.intp]:
    """Return the absolute peak and count samples close to it in either polarity."""
    max_value = np.abs(array).max()
    max_count = np.count_nonzero(np.logical_or(np.isclose(array, max_value), np.isclose(array, -max_value)))
    return max_value, max_count


def lr_to_ms(array: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    # (L - R) / 2 can round differently from mid - R
    """Split stereo into mid (half the sum) and side (half the difference)."""
    mid = array[:, 0] + array[:, 1]
    mid *= 0.5
    side = mid - array[:, 1]
    return mid, side


def ms_to_lr(mid_array: np.ndarray, side_array: np.ndarray) -> np.ndarray:
    # Preserve NumPy broadcasting for callers that pass a constant mid or side
    """Combine mid and side into left and right channel columns."""
    if np.ndim(mid_array) != 1 or np.shape(mid_array) != np.shape(side_array):
        return np.vstack((mid_array + side_array, mid_array - side_array)).T

    # Interleave the channels here to avoid a copy when writing the file
    result = np.empty((size(mid_array), 2), dtype=np.result_type(mid_array, side_array))
    np.add(mid_array, side_array, out=result[:, 0])
    np.subtract(mid_array, side_array, out=result[:, 1])
    return result


def unfold(array: np.ndarray, piece_size: int, divisions: int) -> np.ndarray:
    # (len(array),) -> (divisions, piece_size)
    """Split a vector into equal rows and drop any trailing samples."""
    return array[: piece_size * divisions].reshape(-1, piece_size)


def rms(array: np.ndarray) -> float:
    """Compute the root mean square of a real vector."""
    return np.sqrt(array @ array / array.shape[0])


def batch_rms(array: np.ndarray) -> np.ndarray:
    """Compute one RMS value per row of samples."""
    piece_size = array.shape[1]
    # (divisions, piece_size) -> (divisions, 1, piece_size)
    multiplicand = array[:, None, :]
    # (divisions, piece_size) -> (divisions, piece_size, 1)
    multiplier = array[..., None]
    return np.sqrt(np.squeeze(multiplicand @ multiplier, axis=(1, 2)) / piece_size)


def amplify(array: np.ndarray, gain: float) -> np.ndarray:
    """Multiply all samples by the same linear gain."""
    return array * gain


def normalize(array: np.ndarray, threshold: float, epsilon: float, normalize_clipped: bool) -> tuple[np.ndarray, float]:
    """Return the peak-normalized signal and the divisor applied to it.

    If ``normalize_clipped`` is false, peaks at or above ``threshold`` leave
    the signal unchanged. The divisor is bounded below by ``epsilon``.
    """
    coefficient = 1.0
    max_value = np.abs(array).max()
    if max_value < threshold or normalize_clipped:
        coefficient = max(epsilon, max_value / threshold)
    return array / coefficient, coefficient


def smooth_lowess(array: np.ndarray, frac: float, it: int, delta: float) -> np.ndarray:
    """Smooth one evenly spaced curve with local linear regression."""
    return _smooth(array, frac, it, delta)


def clip(array: np.ndarray, to: float = 1) -> np.ndarray:
    """Clamp samples symmetrically to the range ``[-to, to]``."""
    return np.clip(array, -to, to)


def flip(array: np.ndarray) -> np.ndarray:
    """Subtract each value from one to switch between gain and gain reduction."""
    return 1.0 - array


def rectify(array: np.ndarray, threshold: float) -> np.ndarray:
    # Comparing whole channels is faster than reducing each stereo frame separately
    """Return each frame's absolute peak divided by the threshold, floored at one."""
    rectified = np.abs(array[:, 0])
    for channel in range(1, array.shape[1]):
        np.maximum(rectified, np.abs(array[:, channel]), out=rectified)
    rectified[rectified <= threshold] = threshold
    rectified /= threshold
    return rectified


def max_mix(*args: np.ndarray) -> np.ndarray:
    """Take the elementwise maximum across the input arrays."""
    return np.maximum.reduce(args)


def strided_app_2d(matrix: np.ndarray, batch_size: int, step: int) -> np.ndarray:
    """View audio as overlapping windows of frames with all channels intact.

    A short track yields one window containing the entire track.
    Treat the windows as read-only because they can share samples.
    """
    matrix_length = matrix.shape[0]
    matrix_width = matrix.shape[1]
    if batch_size > matrix_length:
        return np.expand_dims(matrix, axis=0)
    batch_count = ((matrix_length - batch_size) // step) + 1
    stride_length, stride_width = matrix.strides
    return np.lib.stride_tricks.as_strided(
        matrix,
        shape=(batch_count, batch_size, matrix_width),
        strides=(step * stride_length, stride_length, stride_width),
    )


def batch_rms_2d(array: np.ndarray) -> np.ndarray:
    """Compute one RMS value per window across all frames and channels."""
    return batch_rms(array.reshape(array.shape[0], array.shape[1] * array.shape[2]))


def fade(array: np.ndarray, fade_size: int) -> np.ndarray:
    """Return a copy with linear fades over the first and last ``fade_size`` frames."""
    array = np.copy(array)
    fade_in = np.linspace(0, 1, fade_size)
    fade_out = fade_in[::-1]
    array[:fade_size].T[:] *= fade_in
    array[size(array) - fade_size :].T[:] *= fade_out
    return array
