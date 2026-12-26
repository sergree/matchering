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

from matchering.dsp import (
    amplify,
    batch_rms,
    batch_rms_2d,
    channel_count,
    clip,
    count_max_peaks,
    fade,
    flip,
    is_1d,
    is_mono,
    is_stereo,
    lr_to_ms,
    max_mix,
    mono_to_stereo,
    ms_to_lr,
    normalize,
    rectify,
    rms,
    size,
    smooth_lowess,
    strided_app_2d,
    unfold,
)


def test_size_and_channel_helpers() -> None:
    stereo = np.zeros((5, 2))
    mono = np.zeros((5, 1))
    flat = np.zeros(5)
    assert size(stereo) == 5
    assert channel_count(stereo) == 2
    assert channel_count(mono) == 1
    assert is_stereo(stereo)
    assert not is_mono(stereo)
    assert is_mono(mono)
    assert not is_stereo(mono)
    assert is_1d(flat)
    assert not is_1d(stereo)


def test_mono_to_stereo_repeats_the_channel() -> None:
    converted = mono_to_stereo(np.array([[1.0], [2.0], [3.0]]))
    assert converted.shape == (3, 2)
    assert converted.tolist() == [[1.0, 1.0], [2.0, 2.0], [3.0, 3.0]]


def test_count_max_peaks_finds_the_loudest_samples() -> None:
    array = np.array([[0.5, -0.5], [0.25, 0.5], [0.0, -0.25]])
    assert count_max_peaks(array) == (0.5, 3)


@pytest.mark.parametrize(
    ("left", "right", "mid", "side"),
    [(3.0, 1.0, 2.0, 1.0), (2.0, 2.0, 2.0, 0.0), (0.0, 4.0, 2.0, -2.0)],
)
def test_lr_to_ms(left: float, right: float, mid: float, side: float) -> None:
    mid_array, side_array = lr_to_ms(np.array([[left, right]]))
    assert mid_array.tolist() == [mid]
    assert side_array.tolist() == [side]


def test_lr_to_ms_adds_and_halves_before_it_subtracts() -> None:
    left_right = np.random.default_rng(3).standard_normal((100, 2))
    mid, side = lr_to_ms(left_right)
    expected_mid = (left_right[:, 0] + left_right[:, 1]) * 0.5
    assert mid.tolist() == expected_mid.tolist()
    assert side.tolist() == (expected_mid - left_right[:, 1]).tolist()


def test_ms_to_lr_is_the_inverse_of_lr_to_ms() -> None:
    left_right = np.random.default_rng(1).standard_normal((50, 2))
    mid, side = lr_to_ms(left_right)
    assert np.allclose(ms_to_lr(mid, side), left_right)


def test_ms_to_lr_broadcasts_a_constant_mid() -> None:
    mid = np.array([0.0])
    side = np.array([0.2, 0.3, -0.5])
    assert np.array_equal(ms_to_lr(mid, side), np.column_stack((side, -side)))


def test_ms_to_lr_interleaves_left_and_right() -> None:
    rng = np.random.default_rng(4)
    mid, side = rng.standard_normal(100), rng.standard_normal(100)
    left_right = ms_to_lr(mid, side)
    assert left_right.shape == (100, 2)
    assert left_right.flags.c_contiguous
    assert left_right[:, 0].tolist() == (mid + side).tolist()
    assert left_right[:, 1].tolist() == (mid - side).tolist()
    single = mid.astype(np.float32), side.astype(np.float32)
    assert ms_to_lr(*single).dtype == np.float32


@pytest.mark.parametrize("length", [12, 14])
def test_unfold_cuts_the_array_into_equal_pieces(length: int) -> None:
    pieces = unfold(np.arange(length, dtype=float), piece_size=3, divisions=4)
    assert pieces.shape == (4, 3)
    assert pieces.tolist() == [[0.0, 1.0, 2.0], [3.0, 4.0, 5.0], [6.0, 7.0, 8.0], [9.0, 10.0, 11.0]]


def test_rms() -> None:
    assert rms(np.full(7, -2.0)) == 2.0
    assert rms(np.array([3.0, 4.0])) == pytest.approx(5.0 / np.sqrt(2))


def test_batch_rms_is_rms_per_row() -> None:
    rows = np.array([[3.0, 4.0], [0.0, 0.0], [-2.0, -2.0]])
    assert batch_rms(rows).tolist() == pytest.approx([5.0 / np.sqrt(2), 0.0, 2.0])


def test_amplify_multiplies() -> None:
    assert amplify(np.array([1.5, -2.0]), 2).tolist() == [3.0, -4.0]


@pytest.mark.parametrize(
    ("peak", "clipped", "coefficient"), [(0.5, False, 0.5), (0.5, True, 0.5), (2.0, False, 1.0), (2.0, True, 2.0)]
)
def test_normalize(peak: float, clipped: bool, coefficient: float) -> None:
    array = np.array([[peak, -peak / 2]])
    normalized, used = normalize(array, threshold=1.0, epsilon=1e-6, normalize_clipped=clipped)
    assert used == pytest.approx(coefficient)
    assert np.allclose(normalized, array / coefficient)
    assert array[0, 0] == peak


def test_normalize_keeps_a_silent_array_finite() -> None:
    normalized, used = normalize(np.zeros((4, 2)), 1.0, 1e-6, False)
    assert used == 1e-6
    assert np.all(normalized == 0.0)


def test_smooth_lowess_follows_a_straight_line() -> None:
    values = np.linspace(0.0, 1.0, 300)
    smoothed = smooth_lowess(values, frac=0.3, it=0, delta=0.0)
    assert smoothed.shape == (300,)
    assert np.allclose(smoothed, values, atol=1e-6)


def test_clip_limits_the_amplitude() -> None:
    array = np.array([-2.0, -0.5, 0.5, 2.0])
    assert clip(array).tolist() == [-1.0, -0.5, 0.5, 1.0]
    assert clip(array, to=1.5).tolist() == [-1.5, -0.5, 0.5, 1.5]


def test_flip_reverses_the_amplitude() -> None:
    assert flip(np.array([0.0, 0.25, 1.0])).tolist() == [1.0, 0.75, 0.0]


def test_rectify_takes_the_loudest_channel() -> None:
    array = np.array([[0.05, -0.2], [0.5, 0.0], [-0.1, 0.0]])
    assert rectify(array, 0.1).tolist() == pytest.approx([2.0, 5.0, 1.0])


def test_rectify_is_the_loudest_channel_sample_by_sample() -> None:
    stereo = np.random.default_rng(7).standard_normal((100, 2))
    loudest = np.abs(stereo).max(1)
    loudest[loudest <= 0.5] = 0.5
    loudest /= 0.5
    assert rectify(stereo, 0.5).tolist() == loudest.tolist()
    assert rectify(stereo[:, :1], 0.5).tolist() == (np.clip(np.abs(stereo[:, 0]), 0.5, None) / 0.5).tolist()


def test_max_mix_takes_the_maximum_of_each_sample() -> None:
    assert max_mix(np.array([1.0, 5.0]), np.array([3.0, 2.0]), np.array([0.0, 2.0])).tolist() == [3.0, 5.0]


def test_strided_app_2d_returns_overlapping_pieces() -> None:
    matrix = np.arange(20, dtype=float).reshape(10, 2)
    pieces = strided_app_2d(matrix, batch_size=4, step=2)
    assert pieces.shape == (4, 4, 2)
    assert pieces[1, :, 0].tolist() == [4.0, 6.0, 8.0, 10.0]
    assert pieces[3, -1, 1] == 19.0
    assert strided_app_2d(matrix, batch_size=11, step=1).shape == (1, 10, 2)


def test_batch_rms_2d_of_single_pieces_matches_the_whole_batch() -> None:
    pieces = strided_app_2d(np.random.default_rng(2).standard_normal((40, 2)), batch_size=9, step=4)
    whole = batch_rms_2d(pieces)
    assert [batch_rms_2d(piece[None])[0] for piece in pieces] == whole.tolist()


def test_batch_rms_2d_flattens_each_piece() -> None:
    pieces = np.array([[[3.0, 4.0], [0.0, 0.0]], [[1.0, 1.0], [1.0, -1.0]]])
    assert batch_rms_2d(pieces).tolist() == pytest.approx([2.5, 1.0])


def test_fade_smooths_both_ends_and_keeps_the_original() -> None:
    array = np.ones((8, 2))
    faded = fade(array, fade_size=3)
    assert faded[:3, 0].tolist() == pytest.approx([0.0, 0.5, 1.0])
    assert faded[2:-3].tolist() == [[1.0, 1.0]] * 3
    assert faded[-3:, 0].tolist() == pytest.approx([1.0, 0.5, 0.0])
    assert array.tolist() == [[1.0, 1.0]] * 8
