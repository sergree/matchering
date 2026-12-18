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

import importlib.metadata
import math
import os
import sys
import tempfile
from collections.abc import Callable, Sequence
from operator import attrgetter
from typing import TypeAlias, TypeVar, cast

from .checker import check, check_equality
from .defaults import Config
from .dsp import channel_count, size
from .loader import _FileInput, load
from .log import Code, ModuleError, debug, debug_line, info
from .preview_creator import create_preview
from .profile import PROFILE_EXTENSION, Profile
from .report import LIMITED, NORMALIZED, PLAIN, Report, build_report, measure
from .results import Result
from .saver import save
from .stage_helpers import analyze_reference
from .stages import _Details, _normalize_weights, _run_stages
from .stages import main as main
from .utils import get_temp_folder

_Reference: TypeAlias = _FileInput | Profile
_RefT = TypeVar("_RefT", bound=_Reference)
_FileT = TypeVar("_FileT", bound=_FileInput)
_ProfileFile: TypeAlias = str | os.PathLike[str] | bytes
_Weights: TypeAlias = list[float] | list[int] | tuple[float, ...]


def _validate_reference_weights(weights: object, reference_count: int) -> None:
    if weights is None:
        return
    valid = isinstance(weights, (list, tuple)) and len(weights) == reference_count
    if valid:
        try:
            total = sum(weights)
            valid = all(math.isfinite(w) and w >= 0 for w in weights)
            valid = valid and math.isfinite(total) and total > 0
        except (TypeError, ValueError, OverflowError):
            valid = False
    if not valid:
        raise ModuleError(Code.ERROR_REFERENCE_WEIGHTS)


def _reference_list(reference: object, profiles: bool) -> list[_Reference]:
    references = reference if isinstance(reference, list) else [reference]
    if not references:
        raise ModuleError(Code.ERROR_REFERENCE_IS_MISSING)
    for source in references:
        if isinstance(source, Profile) or _is_profile(source):
            if not profiles:
                raise ModuleError(Code.ERROR_REFERENCE_IS_MISSING)
        elif not isinstance(source, (str, os.PathLike, bytes)) and not hasattr(source, "read"):
            raise ModuleError(Code.ERROR_REFERENCE_IS_MISSING)
    return cast("list[_Reference]", references)


def _is_profile(source: object) -> bool:
    if isinstance(source, bytes):
        return source.lower().endswith(PROFILE_EXTENSION.encode())
    return isinstance(source, (str, os.PathLike)) and os.fsdecode(source).lower().endswith(PROFILE_EXTENSION)


def _load_profile(source: Profile | _ProfileFile, index: int, config: Config) -> Profile:
    if isinstance(source, Profile):
        profile = source
    else:
        debug(f"Loading the REFERENCE_{index} profile: '{source}'...")
        profile = Profile.load(source)
    if profile.internal_sample_rate != config.internal_sample_rate or profile.fft_size != config.fft_size:
        debug(
            f"The profile was made for {profile.internal_sample_rate} Hz and fft_size {profile.fft_size}, "
            f"the settings are {config.internal_sample_rate} Hz and fft_size {config.fft_size}"
        )
        raise ModuleError(Code.ERROR_REFERENCE_PROFILE_DOES_NOT_MATCH)
    # A finite value in a JSON file can still overflow when squared or divided during processing
    max_rms = math.sqrt(sys.float_info.max)
    max_bin = sys.float_info.max * config.min_value
    for analysis in profile.analyses:
        if (
            analysis.match_rms > max_rms
            or analysis.mid_average_fft.max() > max_bin
            or analysis.side_average_fft.max() > max_bin
        ):
            raise ModuleError(Code.ERROR_REFERENCE_PROFILE_IS_DAMAGED)
    return profile


def _final_weights(
    weights: _Weights | None, profiles: Sequence[Profile | None], own: Callable[[Profile], tuple[float, ...] | None]
) -> list[float]:
    # Split each profile's weight among its tracks using the weights stored in the profile
    final = []
    for profile, weight in zip(profiles, _normalize_weights(weights, len(profiles)), strict=True):
        if profile is None:
            final.append(weight)
        else:
            final.extend(weight * item for item in _normalize_weights(own(profile), len(profile.analyses)))
    return final


def analyze(
    reference: _FileT | list[_FileT],
    config: Config | None = None,
    reference_weights_levels: _Weights | None = None,
    reference_weights_frequencies: _Weights | None = None,
) -> Profile:
    if config is None:
        config = Config()

    debug_line()
    info(Code.INFO_LOADING)

    sources = cast("list[_FileInput]", _reference_list(reference, profiles=False))

    # Invalid weights take precedence over file errors
    for weights in (reference_weights_levels, reference_weights_frequencies):
        _validate_reference_weights(weights, len(sources))

    # FFmpeg uses this folder to decode files that SoundFile can't read
    temp_folder = config.temp_folder or tempfile.gettempdir()

    analyses = []
    for i, source in enumerate(sources):
        array, sample_rate = load(source, f"reference_{i}", temp_folder)
        array, sample_rate = check(array, sample_rate, config, f"reference_{i}")
        if not (channel_count(array) == 2 and size(array) > config.fft_size):
            raise ModuleError(Code.ERROR_VALIDATION)
        analyses.append(analyze_reference(array, f"reference_{i}", config))

    levels = None if reference_weights_levels is None else tuple(reference_weights_levels)
    frequencies = None if reference_weights_frequencies is None else tuple(reference_weights_frequencies)

    profile = Profile(
        tuple(analyses),
        levels,
        frequencies,
        config.internal_sample_rate,
        config.fft_size,
        config.max_piece_size,
        config.threshold,
        importlib.metadata.version("matchering"),
    )
    debug_line()
    info(Code.INFO_COMPLETED)
    return profile


def process(
    target: _FileInput,
    reference: _Reference | list[_RefT],
    results: Sequence[Result],
    config: Config | None = None,
    preview_target: Result | None = None,
    preview_result: Result | None = None,
    reference_weights_levels: _Weights | None = None,
    reference_weights_frequencies: _Weights | None = None,
    measure_loudness: bool = False,
) -> Report:
    if config is None:
        config = Config()

    debug("Please give us a star to help the project: https://github.com/sergree/matchering")
    debug_line()
    info(Code.INFO_LOADING)

    if not results:
        raise RuntimeError("The result list is empty")

    sources = _reference_list(reference, profiles=True)

    # Invalid weights take precedence over file errors
    for weights in (reference_weights_levels, reference_weights_frequencies):
        _validate_reference_weights(weights, len(sources))

    # FFmpeg uses this folder to decode files that SoundFile can't read
    temp_folder = config.temp_folder or get_temp_folder(results)

    # Load the target
    loaded_target, target_sample_rate = load(target, "target", temp_folder)
    # Analyze the target
    loaded_target, target_sample_rate = check(loaded_target, target_sample_rate, config, "target")
    # The loudness of the input in the format and at the sample rate of the master
    target_loudness = measure(loaded_target, config.internal_sample_rate) if measure_loudness else None

    # Load all references: an analysis for a profile, the audio for a track
    references = []
    loaded_references = []
    profiles: list[Profile | None] = []
    reference_sample_rate = None
    for i, source in enumerate(sources):
        if isinstance(source, Profile) or _is_profile(source):
            profile = _load_profile(cast("Profile | _ProfileFile", source), i, config)
            profiles.append(profile)
            references.extend(profile.analyses)
            continue
        profiles.append(None)
        ref, ref_sr = load(source, f"reference_{i}", temp_folder)
        # Analyze the reference
        ref, ref_sr = check(ref, ref_sr, config, f"reference_{i}")
        references.append(ref)
        loaded_references.append(ref)
        if reference_sample_rate is None:
            reference_sample_rate = ref_sr
        # A loop variable would keep the last reference in memory until process() returns
        del ref

    # Analyze the target and the references together
    if not config.allow_equality:
        for loaded_reference in loaded_references:
            check_equality(loaded_target, loaded_reference)
            del loaded_reference

    # Validation of the most important conditions
    valid = target_sample_rate == config.internal_sample_rate
    if loaded_references:
        valid = valid and reference_sample_rate == config.internal_sample_rate
    valid = valid and all(
        channel_count(ref) == 2 and size(ref) > config.fft_size for ref in [loaded_target, *loaded_references]
    )
    if not valid:
        raise ModuleError(Code.ERROR_VALIDATION)

    weights_levels = _final_weights(reference_weights_levels, profiles, attrgetter("reference_weights_levels"))
    weights_frequencies = _final_weights(
        reference_weights_frequencies, profiles, attrgetter("reference_weights_frequencies")
    )

    # Give _run_stages ownership of the audio arrays so it can free them early
    inputs = [loaded_target, references]
    del loaded_target, references, loaded_references
    details = _Details()
    result, result_no_limiter, result_no_limiter_normalized, loaded_target = _run_stages(
        inputs,
        config,
        details=details,
        need_default=any(rr.use_limiter for rr in results),
        need_no_limiter=any(not rr.use_limiter and not rr.normalize for rr in results),
        need_no_limiter_normalized=any(not rr.use_limiter and rr.normalize for rr in results),
        reference_weights_levels=weights_levels,
        reference_weights_frequencies=weights_frequencies,
        keep_target=bool(preview_target or preview_result),
    )

    loudness = {}
    if measure_loudness:
        # Every variant of the master that will be saved, before quantization and encoding
        for variant, master in (
            (LIMITED, result),
            (PLAIN, result_no_limiter),
            (NORMALIZED, result_no_limiter_normalized),
        ):
            if master is not None:
                loudness[variant] = measure(master, config.internal_sample_rate)
    report = build_report(results, details, config.fft_size, config.internal_sample_rate, loudness, target_loudness)

    debug_line()
    info(Code.INFO_EXPORTING)

    # Save
    for required_result in results:
        if required_result.use_limiter:
            correct_result = result
        else:
            correct_result = result_no_limiter_normalized if required_result.normalize else result_no_limiter
        assert correct_result is not None
        save(
            required_result.file,
            correct_result,
            config.internal_sample_rate,
            required_result.subtype,
            dither=required_result.dither,
        )

    # Creating a preview (if needed)
    if preview_target or preview_result:
        assert loaded_target is not None
        result = next(item for item in [result, result_no_limiter, result_no_limiter_normalized] if item is not None)
        create_preview(loaded_target, result, config, preview_target, preview_result)

    debug_line()
    info(Code.INFO_COMPLETED)
    return report
