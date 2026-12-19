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

"""Match levels using the louder sections of the mono mix."""

from dataclasses import dataclass, field

import numpy as np

from ..defaults import Config
from ..dsp import amplify, batch_rms, lr_to_ms, normalize, rms, size, unfold
from ..log import Code, ModuleError, debug
from ..utils import to_db
from .match_frequencies import average_fft


@dataclass(frozen=True, eq=False)
class ReferenceAnalysis:
    """Level compensation, matching RMS, and average spectra for one reference."""

    final_amplitude_coefficient: float
    match_rms: float
    mid_average_fft: np.ndarray = field(repr=False)
    side_average_fft: np.ndarray = field(repr=False)


def normalize_reference(reference: np.ndarray, config: Config) -> tuple[np.ndarray, float]:
    """Boost a quiet reference and return the signal and the gain that undoes the boost."""
    debug("Normalizing the REFERENCE...")

    reference, final_amplitude_coefficient = normalize(
        reference, config.threshold, config.min_value, normalize_clipped=False
    )

    if np.isclose(final_amplitude_coefficient, 1.0):
        debug("The REFERENCE was not changed. There is no final amplitude coefficient")
    else:
        debug(
            f"The REFERENCE was normalized. "
            f"Final amplitude coefficient for the TARGET audio is: {to_db(final_amplitude_coefficient)}"
        )

    return reference, final_amplitude_coefficient


def analyze_reference(reference: np.ndarray, name: str, config: Config) -> ReferenceAnalysis:
    """Measure a stereo reference for reuse in a profile."""
    normalized, final_amplitude_coefficient = normalize_reference(reference, config)
    del reference

    match_rms, mid_average_fft, side_average_fft = measure_reference(normalized, name, config)

    return ReferenceAnalysis(final_amplitude_coefficient, match_rms, mid_average_fft, side_average_fft)


def reference_pieces(normalized: np.ndarray, name: str, config: Config) -> tuple[float, np.ndarray, np.ndarray]:
    # Release the full mid and side channels before computing either spectrum
    """Return the matching RMS and the selected mid and side sections."""
    _, _, loud_mid, loud_side, match_rms, *_ = analyze_levels(normalized, name, config)
    return match_rms, loud_mid, loud_side


def measure_reference(normalized: np.ndarray, name: str, config: Config) -> tuple[float, np.ndarray, np.ndarray]:
    """Return the matching RMS and average mid and side spectra after normalization."""
    match_rms, loud_mid, loud_side = reference_pieces(normalized, name, config)
    del normalized
    return (
        match_rms,
        average_fft(loud_mid, config.internal_sample_rate, config.fft_size),
        average_fft(loud_side, config.internal_sample_rate, config.fft_size),
    )


def __calculate_piece_sizes(
    array: np.ndarray, max_piece_size: float, name: str, sample_rate: int
) -> tuple[int, int, int]:
    array_size = size(array)
    divisions = int(array_size / max_piece_size) + 1
    debug(f"The {name} will be didived into {divisions} pieces")

    piece_size = int(array_size / divisions)
    debug(f"One piece of the {name} has a length of {piece_size} samples or {piece_size / sample_rate:.2f} seconds")

    return array_size, divisions, piece_size


def get_lpis_and_match_rms(rmses: np.ndarray, average_rms: float) -> tuple[tuple[np.ndarray, ...], float]:
    # For identical pieces the RMS of their levels can round just above every level
    """Select sections at or above the average level and return their indices and combined RMS."""
    loudest_piece_idxs = np.where(rmses >= min(average_rms, rmses.max()))

    loudest_rmses = rmses[loudest_piece_idxs]
    match_rms = rms(loudest_rmses)
    if match_rms > 0:
        debug(f"The current average RMS value in the loudest pieces is {to_db(match_rms)}")

    return loudest_piece_idxs, match_rms


def __extract_loudest_pieces(
    rmses: np.ndarray,
    average_rms: float,
    unfolded_mid: np.ndarray,
    unfolded_side: np.ndarray,
    name: str,
) -> tuple[np.ndarray, np.ndarray, float]:
    if average_rms > 0:
        debug(
            f"Extracting the loudest pieces of the {name} audio "
            f"with the RMS value more than average {to_db(average_rms)}..."
        )
    loudest_piece_idxs, match_rms = get_lpis_and_match_rms(rmses, average_rms)

    mid_loudest_pieces = unfolded_mid[loudest_piece_idxs]
    side_loudest_pieces = unfolded_side[loudest_piece_idxs]

    return mid_loudest_pieces, side_loudest_pieces, match_rms


def get_average_rms(
    array: np.ndarray, piece_size: int, divisions: int, name: str
) -> tuple[np.ndarray, np.ndarray, float]:
    """Return the sections, their individual RMS values, and the RMS of those values."""
    name = name.upper()
    unfolded_array = unfold(array, piece_size, divisions)

    debug(f"Calculating RMSes of the {name} pieces...")
    rmses = batch_rms(unfolded_array)
    average_rms = rms(rmses)

    return unfolded_array, rmses, average_rms


def __calculate_rms_coefficient(array_match_rms: float, reference_match_rms: float, epsilon: float) -> float:
    rms_coefficient = reference_match_rms / max(epsilon, array_match_rms)
    debug(f"The RMS coefficient is: {to_db(rms_coefficient)}")
    return rms_coefficient


def get_rms_c_and_amplify_pair(
    array_main: np.ndarray,
    array_additional: np.ndarray,
    array_main_match_rms: float,
    reference_match_rms: float,
    epsilon: float,
    name: str,
    in_place: bool = False,
) -> tuple[float, np.ndarray, np.ndarray]:
    """Apply one RMS correction to both arrays and return the gain followed by the arrays."""
    name = name.upper()
    rms_coefficient = __calculate_rms_coefficient(array_main_match_rms, reference_match_rms, epsilon)

    debug(f"Modifying the amplitudes of the {name} audio...")
    if in_place:
        array_main *= rms_coefficient
        array_additional *= rms_coefficient
    else:
        array_main = amplify(array_main, rms_coefficient)
        array_additional = amplify(array_additional, rms_coefficient)

    return rms_coefficient, array_main, array_additional


def analyze_levels(
    array: np.ndarray, name: str, config: Config
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, float, int, int]:
    """Select loud sections by the RMS of the mono mix.

    Return the full mid and side signals, their selected sections,
    the matching RMS, the number of sections, and their length in frames.
    """
    name = name.upper()
    debug(f"Calculating mid and side channels of the {name}...")
    mid, side = lr_to_ms(array)
    del array

    _, divisions, piece_size = __calculate_piece_sizes(mid, config.max_piece_size, name, config.internal_sample_rate)

    unfolded_mid, rmses, average_rms = get_average_rms(mid, piece_size, divisions, name)
    unfolded_side = unfold(side, piece_size, divisions)

    mid_loudest_pieces, side_loudest_pieces, match_rms = __extract_loudest_pieces(
        rmses, average_rms, unfolded_mid, unfolded_side, name
    )

    # Levels are matched by the mono mix, so silence and channels that cancel leave nothing to match
    if match_rms == 0:
        if name == "TARGET":
            raise ModuleError(Code.ERROR_TARGET_HAS_NO_SIGNAL)
        if name != "RESULT":
            raise ModuleError(Code.ERROR_REFERENCE_HAS_NO_SIGNAL)

    return (
        mid,
        side,
        mid_loudest_pieces,
        side_loudest_pieces,
        match_rms,
        divisions,
        piece_size,
    )
