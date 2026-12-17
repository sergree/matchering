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
from dataclasses import dataclass, field

import numpy as np

from .defaults import Config
from .dsp import amplify, clip, ms_to_lr, normalize
from .limiter.hyrax import _limit
from .log import Code, ModuleError, debug, debug_line, info
from .stage_helpers import (
    ReferenceAnalysis,
    analyze_levels,
    convolve,
    get_average_rms,
    get_fir,
    get_lpis_and_match_rms,
    get_rms_c_and_amplify_pair,
    measure_reference,
    normalize_reference,
)
from .utils import to_db


@dataclass
class _Details:
    # Keep the filter coefficients and gains for the report without retaining the audio
    fir_mid: np.ndarray | None = None
    fir_side: np.ndarray | None = None
    match: float = 1.0
    corrections: list[float] = field(default_factory=list)
    reference: float = 1.0
    limiter: float | None = None
    normalization: float | None = None


def __match_levels(
    target: np.ndarray, references: list, reference_weights: list, config: Config
) -> tuple[
    np.ndarray,
    np.ndarray,
    float,
    np.ndarray,
    np.ndarray,
    list,
    int,
    int,
    float,
    float,
]:
    debug_line()
    info(Code.INFO_MATCHING_LEVELS)

    debug(
        f"The maximum size of the analyzed piece: {config.max_piece_size} samples "
        f"or {config.max_piece_size / config.internal_sample_rate:.2f} seconds"
    )

    # Only audio references need normalization. Profiles already contain the coefficients.
    normalized_references = {}
    amplitude_coefficients = []
    for i, reference in enumerate(references):
        if isinstance(reference, ReferenceAnalysis):
            # Match normalize(): both clamps are Python scalars, the measured ratio is a NumPy scalar
            coeff = reference.final_amplitude_coefficient
            amplitude_coefficients.append(coeff if coeff in (1.0, config.min_value) else np.float64(coeff))
            continue
        norm_ref, amp_coeff = normalize_reference(reference, config)
        normalized_references[i] = norm_ref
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
    analyses = list(references)
    for i, analysis in enumerate(analyses):
        if isinstance(analysis, ReferenceAnalysis):
            continue
        match_rms, mid_average_fft, side_average_fft = measure_reference(
            normalized_references.pop(i), f"reference_{i}", config
        )
        analyses[i] = ReferenceAnalysis(amplitude_coefficients[i], match_rms, mid_average_fft, side_average_fft)

    # Compute weighted average RMS
    reference_match_rms = sum(
        analysis.match_rms * weight for analysis, weight in zip(analyses, reference_weights, strict=False)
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
        analyses,
        target_divisions,
        target_piece_size,
        reference_match_rms,
        rms_coefficient,
    )


def __match_firs(
    target_mid_loudest_pieces: np.ndarray,
    target_side_loudest_pieces: np.ndarray,
    analyses: list,
    reference_weights: list,
    config: Config,
) -> tuple[np.ndarray, np.ndarray]:
    # A reference used only for levels need not have a usable EQ spectrum
    active = [(analysis, weight) for analysis, weight in zip(analyses, reference_weights, strict=False) if weight != 0]
    mid_fir = sum(
        get_fir(target_mid_loudest_pieces, analysis.mid_average_fft, "mid", config) * weight
        for analysis, weight in active
    )
    side_fir = sum(
        get_fir(target_side_loudest_pieces, analysis.side_average_fft, "side", config) * weight
        for analysis, weight in active
    )

    return mid_fir, side_fir


def __correct_levels(
    result: np.ndarray,
    result_mid: np.ndarray,
    target_divisions: int,
    target_piece_size: int,
    reference_match_rms: float,
    config: Config,
    details: _Details,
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

        # Release the clipped copy before the next iteration
        del result_mid_clipped
        coefficient, result_mid, result = get_rms_c_and_amplify_pair(
            result_mid,
            result,
            result_mid_clipped_match_rms,
            reference_match_rms,
            config.min_value,
            "result",
            in_place=True,
        )
        details.corrections.append(coefficient)

    return result


def __finalize(
    result_no_limiter: np.ndarray,
    final_amplitude_coefficient: float,
    need_default: bool,
    need_no_limiter: bool,
    need_no_limiter_normalized: bool,
    config: Config,
    details: _Details,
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
        details.normalization = coefficient

    result = None
    if need_default:
        result, details.limiter = _limit(result_no_limiter, config)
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
    references = [reference] if isinstance(reference, np.ndarray) else reference
    if not references:
        raise ModuleError(Code.ERROR_REFERENCE_IS_MISSING)
    return _run_stages(
        [target, references],
        config,
        need_default=need_default,
        need_no_limiter=need_no_limiter,
        need_no_limiter_normalized=need_no_limiter_normalized,
        reference_weights_levels=_normalize_weights(reference_weights_levels, len(references)),
        reference_weights_frequencies=_normalize_weights(reference_weights_frequencies, len(references)),
        keep_target=False,
    )[:3]


def _normalize_weights(weights: Sequence[float] | None, reference_count: int) -> list[float]:
    # Normalize the defaults too. Rounding can make their sum differ from 1.0.
    if weights is None:
        weights = [1.0 / reference_count] * reference_count
    total = sum(weights)
    return [weight / total for weight in weights]


def _run_stages(
    inputs: list,
    config: Config,
    *,
    need_default: bool,
    need_no_limiter: bool,
    need_no_limiter_normalized: bool,
    reference_weights_levels: Sequence[float],
    reference_weights_frequencies: Sequence[float],
    keep_target: bool,
    details: _Details | None = None,
) -> tuple[np.ndarray | None, np.ndarray | None, np.ndarray | None, np.ndarray | None]:
    if details is None:
        details = _Details()
    # Clear the caller's list so we can release the arrays after level matching.
    # Only previews need the original target.
    target, references = inputs
    del inputs[:]

    # The caller has already distributed each profile's weight among its references
    reference_weights_levels = list(reference_weights_levels)
    reference_weights_frequencies = list(reference_weights_frequencies)

    (
        target_mid,
        target_side,
        final_amplitude_coefficient,
        target_mid_loudest_pieces,
        target_side_loudest_pieces,
        analyses,
        target_divisions,
        target_piece_size,
        reference_match_rms,
        details.match,
    ) = __match_levels(target, references, reference_weights_levels, config)
    details.reference = final_amplitude_coefficient

    if not keep_target:
        del target
    del references

    # Release the loudest sections before convolution allocates its FFT buffers
    if config.eq_strength == 0.0:
        # Even a flat curve would shift the result by one sample after the filter
        debug("Skipping the matching EQ because eq_strength is 0")
        del target_mid_loudest_pieces, target_side_loudest_pieces
        result_no_limiter = ms_to_lr(target_mid, target_side)
        result_no_limiter_mid = target_mid
    else:
        debug_line()
        info(Code.INFO_MATCHING_FREQS)

        mid_fir, side_fir = __match_firs(
            target_mid_loudest_pieces,
            target_side_loudest_pieces,
            analyses,
            reference_weights_frequencies,
            config,
        )
        del target_mid_loudest_pieces, target_side_loudest_pieces

        result_no_limiter, result_no_limiter_mid = convolve(target_mid, mid_fir, target_side, side_fir)
        details.fir_mid, details.fir_side = mid_fir, side_fir

    del target_mid, target_side

    result_no_limiter = __correct_levels(
        result_no_limiter,
        result_no_limiter_mid,
        target_divisions,
        target_piece_size,
        reference_match_rms,
        config,
        details,
    )

    del result_no_limiter_mid

    result, no_limiter, no_limiter_normalized = __finalize(
        result_no_limiter,
        final_amplitude_coefficient,
        need_default,
        need_no_limiter,
        need_no_limiter_normalized,
        config,
        details,
    )

    return result, no_limiter, no_limiter_normalized, target if keep_target else None
