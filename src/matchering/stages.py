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

from collections.abc import Sequence

import numpy as np

from .defaults import Config
from .dsp import amplify, clip, normalize
from .limiter import limit
from .log import Code, debug, debug_line, info
from .stage_helpers import (
    analyze_levels,
    convolve,
    get_average_rms,
    get_fir,
    get_lpis_and_match_rms,
    get_rms_c_and_amplify_pair,
    normalize_reference,
)
from .utils import to_db


def __match_levels(
    target: np.ndarray, references: list, reference_weights: list, config: Config
) -> tuple[
    np.ndarray,
    np.ndarray,
    float,
    np.ndarray,
    np.ndarray,
    list,
    list,
    int,
    int,
    float,
]:
    debug_line()
    info(Code.INFO_MATCHING_LEVELS)

    debug(
        f"The maximum size of the analyzed piece: {config.max_piece_size} samples "
        f"or {config.max_piece_size / config.internal_sample_rate:.2f} seconds"
    )

    # Normalize references and compute weighted average amplitude coefficient
    normalized_references = []
    amplitude_coefficients = []
    for reference in references:
        norm_ref, amp_coeff = normalize_reference(reference, config)
        normalized_references.append(norm_ref)
        amplitude_coefficients.append(amp_coeff)

    final_amplitude_coefficient = sum(
        coeff * weight for coeff, weight in zip(amplitude_coefficients, reference_weights, strict=False)
    )

    (
        target_mid,
        target_side,
        target_mid_loudest_pieces,
        target_side_loudest_pieces,
        target_match_rms,
        target_divisions,
        target_piece_size,
    ) = analyze_levels(target, "target", config)

    # Analyze each reference separately
    reference_mid_loudest_pieces_list = []
    reference_side_loudest_pieces_list = []
    reference_match_rms_list = []

    for i, reference in enumerate(normalized_references):
        (
            _ref_mid,
            _ref_side,
            ref_mid_loudest_pieces,
            ref_side_loudest_pieces,
            ref_match_rms,
            *_,
        ) = analyze_levels(reference, f"reference_{i}", config)
        del _ref_mid, _ref_side
        reference_mid_loudest_pieces_list.append(ref_mid_loudest_pieces)
        reference_side_loudest_pieces_list.append(ref_side_loudest_pieces)
        reference_match_rms_list.append(ref_match_rms)

    # Compute weighted average RMS
    reference_match_rms = sum(
        rms * weight for rms, weight in zip(reference_match_rms_list, reference_weights, strict=False)
    )

    rms_coefficient, target_mid, target_side = get_rms_c_and_amplify_pair(
        target_mid,
        target_side,
        target_match_rms,
        reference_match_rms,
        config.min_value,
        "target",
    )

    debug("Modifying the amplitudes of the extracted loudest TARGET pieces...")
    target_mid_loudest_pieces = amplify(target_mid_loudest_pieces, rms_coefficient)
    target_side_loudest_pieces = amplify(target_side_loudest_pieces, rms_coefficient)

    return (
        target_mid,
        target_side,
        final_amplitude_coefficient,
        target_mid_loudest_pieces,
        target_side_loudest_pieces,
        reference_mid_loudest_pieces_list,
        reference_side_loudest_pieces_list,
        target_divisions,
        target_piece_size,
        reference_match_rms,
    )


def __match_firs(
    target_mid_loudest_pieces: np.ndarray,
    reference_mid_loudest_pieces_list: list,
    target_side_loudest_pieces: np.ndarray,
    reference_side_loudest_pieces_list: list,
    reference_weights: list,
    config: Config,
) -> tuple[np.ndarray, np.ndarray]:
    # Extract FIRs from each reference
    mid_firs = [
        get_fir(target_mid_loudest_pieces, ref_mid_loudest_pieces, "mid", config)
        for ref_mid_loudest_pieces in reference_mid_loudest_pieces_list
    ]
    side_firs = [
        get_fir(target_side_loudest_pieces, ref_side_loudest_pieces, "side", config)
        for ref_side_loudest_pieces in reference_side_loudest_pieces_list
    ]

    # Combine FIRs with weights
    mid_fir = sum(fir * weight for fir, weight in zip(mid_firs, reference_weights, strict=False))
    side_fir = sum(fir * weight for fir, weight in zip(side_firs, reference_weights, strict=False))

    return mid_fir, side_fir


def __correct_levels(
    result: np.ndarray,
    result_mid: np.ndarray,
    target_divisions: int,
    target_piece_size: int,
    reference_match_rms: float,
    config: Config,
) -> np.ndarray:
    debug_line()
    info(Code.INFO_CORRECTING_LEVELS)

    for step in range(1, config.rms_correction_steps + 1):
        debug(f"Applying RMS correction #{step}...")
        result_mid_clipped = clip(result_mid)

        _, clipped_rmses, clipped_average_rms = get_average_rms(
            result_mid_clipped, target_piece_size, target_divisions, "result"
        )

        _, result_mid_clipped_match_rms = get_lpis_and_match_rms(clipped_rmses, clipped_average_rms)

        # Release the clipped copy before the next iteration.
        del result_mid_clipped
        _, result_mid, result = get_rms_c_and_amplify_pair(
            result_mid,
            result,
            result_mid_clipped_match_rms,
            reference_match_rms,
            config.min_value,
            "result",
            in_place=True,
        )

    return result


def __finalize(
    result_no_limiter: np.ndarray,
    final_amplitude_coefficient: float,
    need_default: bool,
    need_no_limiter: bool,
    need_no_limiter_normalized: bool,
    config: Config,
) -> tuple[np.ndarray | None, np.ndarray | None, np.ndarray | None]:
    debug_line()
    info(Code.INFO_FINALIZING)

    result_no_limiter_normalized = None
    if need_no_limiter_normalized:
        result_no_limiter_normalized, coefficient = normalize(
            result_no_limiter,
            config.threshold,
            config.min_value,
            normalize_clipped=True,
        )
        debug(f"The amplitude of the normalized RESULT should be adjusted by {to_db(coefficient)}")
        if not np.isclose(final_amplitude_coefficient, 1.0):
            debug(f"And by {to_db(final_amplitude_coefficient)} after applying some brickwall limiter to it")

    result = None
    if need_default:
        result = limit(result_no_limiter, config)
        result = amplify(result, final_amplitude_coefficient)

    return result, result_no_limiter if need_no_limiter else None, result_no_limiter_normalized


def main(
    target: np.ndarray,
    reference: np.ndarray | list,
    config: Config,
    need_default: bool = True,
    need_no_limiter: bool = False,
    need_no_limiter_normalized: bool = False,
    reference_weights_levels: Sequence[float] | None = None,
    reference_weights_frequencies: Sequence[float] | None = None,
) -> tuple[np.ndarray | None, np.ndarray | None, np.ndarray | None]:
    return _main(
        [target, reference],
        config,
        need_default=need_default,
        need_no_limiter=need_no_limiter,
        need_no_limiter_normalized=need_no_limiter_normalized,
        reference_weights_levels=reference_weights_levels,
        reference_weights_frequencies=reference_weights_frequencies,
        keep_target=False,
    )[:3]


def _main(
    inputs: list,
    config: Config,
    *,
    need_default: bool,
    need_no_limiter: bool,
    need_no_limiter_normalized: bool,
    reference_weights_levels: Sequence[float] | None,
    reference_weights_frequencies: Sequence[float] | None,
    keep_target: bool,
) -> tuple[np.ndarray | None, np.ndarray | None, np.ndarray | None, np.ndarray | None]:
    # Clear the caller's list so we can release the arrays after level matching.
    # Only previews need the original target.
    target, reference = inputs
    del inputs[:]

    # Handle single reference or list of references
    references = [reference] if isinstance(reference, np.ndarray) else reference
    del reference

    # Default weights: equal distribution
    if reference_weights_levels is None:
        reference_weights_levels = [1.0 / len(references)] * len(references)
    if reference_weights_frequencies is None:
        reference_weights_frequencies = [1.0 / len(references)] * len(references)

    # Normalize weights to sum to 1.0
    weights_sum = sum(reference_weights_levels)
    reference_weights_levels = [w / weights_sum for w in reference_weights_levels]
    weights_sum = sum(reference_weights_frequencies)
    reference_weights_frequencies = [w / weights_sum for w in reference_weights_frequencies]

    (
        target_mid,
        target_side,
        final_amplitude_coefficient,
        target_mid_loudest_pieces,
        target_side_loudest_pieces,
        reference_mid_loudest_pieces_list,
        reference_side_loudest_pieces_list,
        target_divisions,
        target_piece_size,
        reference_match_rms,
    ) = __match_levels(target, references, reference_weights_levels, config)

    if not keep_target:
        del target
    del references

    debug_line()
    info(Code.INFO_MATCHING_FREQS)

    # Release the loudest sections before convolution allocates its FFT buffers.
    mid_fir, side_fir = __match_firs(
        target_mid_loudest_pieces,
        reference_mid_loudest_pieces_list,
        target_side_loudest_pieces,
        reference_side_loudest_pieces_list,
        reference_weights_frequencies,
        config,
    )
    del (
        target_mid_loudest_pieces,
        reference_mid_loudest_pieces_list,
        target_side_loudest_pieces,
        reference_side_loudest_pieces_list,
    )

    result_no_limiter, result_no_limiter_mid = convolve(target_mid, mid_fir, target_side, side_fir)

    del target_mid, target_side

    result_no_limiter = __correct_levels(
        result_no_limiter,
        result_no_limiter_mid,
        target_divisions,
        target_piece_size,
        reference_match_rms,
        config,
    )

    del result_no_limiter_mid

    result, no_limiter, no_limiter_normalized = __finalize(
        result_no_limiter,
        final_amplitude_coefficient,
        need_default,
        need_no_limiter,
        need_no_limiter_normalized,
        config,
    )

    return result, no_limiter, no_limiter_normalized, target if keep_target else None
