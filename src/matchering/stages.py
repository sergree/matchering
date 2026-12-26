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

"""Match levels and tone, correct the level after EQ, and prepare each master."""

import math
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import cast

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
    get_lpis_and_match_rms,
    get_rms_c_and_amplify_pair,
    match_frequencies,
    measure_reference,
    normalize_reference,
    reference_pieces,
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


@dataclass
class _LevelMatch:
    mid: np.ndarray
    side: np.ndarray
    loud_mid: np.ndarray
    loud_side: np.ndarray
    eq_references: list[tuple[ReferenceAnalysis, float]]
    divisions: int
    piece_size: int
    reference_rms: float


def _match_levels(
    target: np.ndarray,
    references: Sequence[np.ndarray | ReferenceAnalysis],
    level_weights: Sequence[float],
    frequency_weights: Sequence[float],
    config: Config,
    details: _Details,
) -> _LevelMatch:
    debug_line()
    info(Code.INFO_MATCHING_LEVELS)

    debug(
        f"The maximum size of the analyzed piece: {config.max_piece_size} samples "
        f"or {config.max_piece_size / config.internal_sample_rate:.2f} seconds"
    )

    normalized_references = {}
    amplitude_coefficients = []
    for i, reference in enumerate(references):
        if isinstance(reference, ReferenceAnalysis):
            # Match normalize(): both clamps are Python scalars, the measured ratio is a NumPy scalar
            coeff = reference.final_amplitude_coefficient
            if coeff not in (1.0, config.min_value):
                coeff = cast("float", np.float64(coeff))
            amplitude_coefficients.append(coeff)
            continue
        normalized_references[i], amp_coeff = normalize_reference(reference, config)
        amplitude_coefficients.append(amp_coeff)

    details.reference = sum(coeff * weight for coeff, weight in zip(amplitude_coefficients, level_weights, strict=True))

    (
        target_mid,
        target_side,
        target_mid_loudest_pieces,
        target_side_loudest_pieces,
        target_match_rms,
        target_divisions,
        target_piece_size,
    ) = analyze_levels(target, "target", config)

    eq_references: list[tuple[ReferenceAnalysis, float]] = []
    reference_levels = []
    for i, (reference, weight) in enumerate(zip(references, frequency_weights, strict=True)):
        needs_spectrum = config.eq_strength != 0 and weight != 0
        if isinstance(reference, ReferenceAnalysis):
            analysis = reference
        elif needs_spectrum:
            measured = measure_reference(normalized_references.pop(i), f"reference_{i}", config)
            analysis = ReferenceAnalysis(amplitude_coefficients[i], *measured)
        else:
            # Matching levels alone does not require a complete FFT window
            match_rms = reference_pieces(normalized_references.pop(i), f"reference_{i}", config)[0]
            reference_levels.append(match_rms)
            continue
        if needs_spectrum:
            eq_references.append((analysis, weight))
        reference_levels.append(analysis.match_rms)

    reference_match_rms = sum(level * weight for level, weight in zip(reference_levels, level_weights, strict=True))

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

    details.match = rms_coefficient
    return _LevelMatch(
        mid=target_mid,
        side=target_side,
        loud_mid=target_mid_loudest_pieces,
        loud_side=target_side_loudest_pieces,
        eq_references=eq_references,
        divisions=target_divisions,
        piece_size=target_piece_size,
        reference_rms=reference_match_rms,
    )


def _match_firs(levels: _LevelMatch, config: Config) -> tuple[np.ndarray, np.ndarray]:
    mid = match_frequencies.average_fft(levels.loud_mid, config.internal_sample_rate, config.fft_size)
    mid_fir = sum(
        match_frequencies.fir_from_spectrum(mid, analysis.mid_average_fft, "mid", config) * weight
        for analysis, weight in levels.eq_references
    )
    side = match_frequencies.average_fft(levels.loud_side, config.internal_sample_rate, config.fft_size)
    side_fir = sum(
        match_frequencies.fir_from_spectrum(side, analysis.side_average_fft, "side", config) * weight
        for analysis, weight in levels.eq_references
    )

    return np.asarray(mid_fir), np.asarray(side_fir)


def _correct_levels(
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


def _finalize(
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
    """Master stereo arrays in memory at the configured sample rate.

    Parameters
    ----------
    target : ndarray of shape (frames, 2)
        Mix to master, with left and right channels in columns.
    reference : ndarray or list of ndarray
        One or more stereo tracks in the same layout. Use ``check`` to
        prepare inputs that need validation or resampling.
    config : Config
        Processing settings for all tracks.
    need_default : bool, optional
        Return the limited master. On by default.
    need_no_limiter : bool, optional
        Return the plain master, which may exceed full scale.
    need_no_limiter_normalized : bool, optional
        Return a peak-normalized master without limiting.
    reference_weights_levels, reference_weights_frequencies : sequence, optional
        Relative weights for level and EQ. Each set defaults to equal
        weights. Supply one nonnegative value per reference and a finite,
        positive sum.

    Returns
    -------
    limited : ndarray or None
        Limited master if requested.
    plain : ndarray or None
        Master before limiting or peak normalization if requested.
    normalized : ndarray or None
        Peak-normalized master without limiting if requested.
    """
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


def _weight_total(weights: Sequence[float], reference_count: int) -> float:
    try:
        if len(weights) != reference_count or not all(w >= 0 for w in weights):
            raise ModuleError(Code.ERROR_REFERENCE_WEIGHTS)
        with np.errstate(over="raise", invalid="raise"):
            total = sum(weights)
        if not math.isfinite(total) or total <= 0:
            raise ModuleError(Code.ERROR_REFERENCE_WEIGHTS)
    except (TypeError, ValueError, ArithmeticError) as error:
        raise ModuleError(Code.ERROR_REFERENCE_WEIGHTS) from error
    return total


def _normalize_weights(weights: Sequence[float] | None, reference_count: int) -> list[float]:
    # Even the default weights can sum to slightly more or less than 1
    if weights is None:
        weights = [1.0 / reference_count] * reference_count
    total = _weight_total(weights, reference_count)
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

    # Drop the caller's references so the audio can be freed before convolution
    target, references = inputs
    del inputs[:]

    levels = _match_levels(target, references, reference_weights_levels, reference_weights_frequencies, config, details)
    if not keep_target:
        del target
    del references

    if config.eq_strength == 0.0:
        # Even a flat filter would shift the output by one sample
        debug("Skipping the matching EQ because eq_strength is 0")
    else:
        debug_line()
        info(Code.INFO_MATCHING_FREQS)
        details.fir_mid, details.fir_side = _match_firs(levels, config)

    # Release the loudest sections before convolution allocates its FFT buffers
    target_mid, target_side = levels.mid, levels.side
    target_divisions, target_piece_size = levels.divisions, levels.piece_size
    reference_match_rms = levels.reference_rms
    del levels

    if details.fir_mid is None or details.fir_side is None:
        result_no_limiter = ms_to_lr(target_mid, target_side)
        result_no_limiter_mid = target_mid
    else:
        result_no_limiter, result_no_limiter_mid = convolve(target_mid, details.fir_mid, target_side, details.fir_side)
    del target_mid, target_side

    result_no_limiter = _correct_levels(
        result_no_limiter,
        result_no_limiter_mid,
        target_divisions,
        target_piece_size,
        reference_match_rms,
        config,
        details,
    )

    del result_no_limiter_mid

    result, no_limiter, no_limiter_normalized = _finalize(
        result_no_limiter,
        details.reference,
        need_default,
        need_no_limiter,
        need_no_limiter_normalized,
        config,
        details,
    )

    return result, no_limiter, no_limiter_normalized, target if keep_target else None
