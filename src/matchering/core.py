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

"""Master tracks and build reusable reference profiles."""

import math
import os
import sys
import tempfile
from collections.abc import Callable, Sequence
from operator import attrgetter
from typing import TypeAlias, TypeVar, cast

import numpy as np

from . import __version__
from .checker import _all_finite, check, check_equality
from .defaults import Config
from .loader import _FileInput, load
from .log import Code, ModuleError, debug, debug_line, info
from .preview_creator import create_preview
from .profile import PROFILE_EXTENSION, Profile
from .report import Report, build_report, measure
from .results import LIMITED, NORMALIZED, PLAIN, Result
from .saver import save
from .stage_helpers import ReferenceAnalysis, analyze_reference
from .stages import _Details, _normalize_weights, _run_stages, _weight_total
from .stages import main as main
from .utils import get_temp_folder

_Reference: TypeAlias = _FileInput | Profile
_RefT = TypeVar("_RefT", bound=_Reference)
_FileT = TypeVar("_FileT", bound=_FileInput)
_ProfileFile: TypeAlias = str | os.PathLike[str] | bytes
_Weight: TypeAlias = float | np.integer | np.floating | np.bool_
_LevelT = TypeVar("_LevelT", bound=_Weight)
_FrequencyT = TypeVar("_FrequencyT", bound=_Weight)


def _weight(value: object) -> float:
    # Preserve large integers and use the same arithmetic before and after a JSON round trip
    if isinstance(value, (int, np.integer, np.bool_)) and not isinstance(value, np.timedelta64):
        return int(value)
    if isinstance(value, (float, np.floating)):
        return float(value)
    raise ModuleError(Code.ERROR_REFERENCE_WEIGHTS)


def _reference_weights(weights: object, reference_count: int) -> tuple[float, ...] | None:
    if weights is None:
        return None
    if not isinstance(weights, (list, tuple)):
        raise ModuleError(Code.ERROR_REFERENCE_WEIGHTS)
    values = tuple(_weight(w) for w in weights)
    _weight_total(values, reference_count)
    return values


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
    # A nonzero RMS must come from a representable mean square
    min_rms = math.sqrt(math.ulp(0.0))
    max_rms = math.sqrt(sys.float_info.max)
    max_bin = sys.float_info.max * config.min_value
    for analysis in profile.analyses:
        if (
            not min_rms <= analysis.match_rms <= max_rms
            or analysis.mid_average_fft.max() > max_bin
            or analysis.side_average_fft.max() > max_bin
        ):
            raise ModuleError(Code.ERROR_REFERENCE_PROFILE_IS_DAMAGED)
    return profile


def _final_weights(
    weights: tuple[float, ...] | None,
    profiles: Sequence[Profile | None],
    own: Callable[[Profile], tuple[float, ...] | None],
) -> list[float]:
    # Split each profile's weight among its tracks using the weights stored in the profile
    final = []
    for profile, weight in zip(profiles, _normalize_weights(weights, len(profiles)), strict=True):
        if profile is None:
            final.append(weight)
        else:
            final.extend(weight * item for item in _normalize_weights(own(profile), len(profile.analyses)))
    return final


def _prepare_references(
    sources: Sequence[_Reference],
    levels: tuple[float, ...] | None,
    frequencies: tuple[float, ...] | None,
    target: np.ndarray,
    config: Config,
    temp_folder: str,
) -> tuple[list[np.ndarray | ReferenceAnalysis], list[float], list[float]]:
    references: list[np.ndarray | ReferenceAnalysis] = []
    audio: list[np.ndarray] = []
    profiles: list[Profile | None] = []
    for i, source in enumerate(sources):
        if isinstance(source, Profile) or _is_profile(source):
            profile = _load_profile(cast("Profile | _ProfileFile", source), i, config)
            profiles.append(profile)
            references.extend(profile.analyses)
            continue
        profiles.append(None)
        ref, ref_sr = load(source, f"reference_{i}", temp_folder)
        ref, _ = check(ref, ref_sr, config, f"reference_{i}")
        references.append(ref)
        audio.append(ref)

    # Finish loading every source before reporting a duplicate
    if not config.allow_equality:
        for ref in audio:
            check_equality(target, ref)

    return (
        references,
        _final_weights(levels, profiles, attrgetter("reference_weights_levels")),
        _final_weights(frequencies, profiles, attrgetter("reference_weights_frequencies")),
    )


def analyze(
    reference: _FileT | list[_FileT],
    config: Config | None = None,
    reference_weights_levels: list[_LevelT] | tuple[_LevelT, ...] | None = None,
    reference_weights_frequencies: list[_FrequencyT] | tuple[_FrequencyT, ...] | None = None,
) -> Profile:
    """Analyze reference tracks once and reuse their sound across an album.

    Parameters
    ----------
    reference : str, path-like, bytes, binary file or list
        One audio input or a nonempty list of audio inputs. Bytes denote
        a path. File objects must be readable and seekable. Profiles are
        accepted only by ``process``.
    config : Config, optional
        Analysis settings. Each piece must fit a full FFT window, even
        with zero EQ strength or a zero EQ weight. The profile stores
        both spectra so you can change EQ strength later.
    reference_weights_levels, reference_weights_frequencies : list or tuple, optional
        Relative weights for level and EQ, respectively. Supply one
        nonnegative number per track with a finite, positive sum.
        Each set defaults independently to equal weights.

    Returns
    -------
    Profile
        Reference levels, mid and side spectra, and the original weights.

    Raises
    ------
    ModuleError
        If a reference or a set of weights is invalid.
    ConfigError
        If an analysis piece is shorter than one FFT window.

    Examples
    --------
    >>> import matchering as mg
    >>> profile = mg.analyze(["a.wav", "b.wav"], reference_weights_levels=[70, 30])
    >>> profile.save("album.mgprofile")
    >>> report = mg.process("mix.wav", profile, [mg.pcm24("track-01.wav")])
    """
    if config is None:
        config = Config()

    debug_line()
    info(Code.INFO_LOADING)

    sources = cast("list[_FileInput]", _reference_list(reference, profiles=False))

    levels = _reference_weights(reference_weights_levels, len(sources))
    frequencies = _reference_weights(reference_weights_frequencies, len(sources))

    temp_folder = config.temp_folder or tempfile.gettempdir()

    analyses = []
    for i, source in enumerate(sources):
        array, sample_rate = load(source, f"reference_{i}", temp_folder)
        array, _ = check(array, sample_rate, config, f"reference_{i}")
        analyses.append(analyze_reference(array, f"reference_{i}", config))

    profile = Profile(
        tuple(analyses),
        levels,
        frequencies,
        config.internal_sample_rate,
        config.fft_size,
        config.max_piece_size,
        config.threshold,
        __version__,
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
    reference_weights_levels: list[_LevelT] | tuple[_LevelT, ...] | None = None,
    reference_weights_frequencies: list[_FrequencyT] | tuple[_FrequencyT, ...] | None = None,
    measure_loudness: bool = False,
) -> Report:
    """Master a track and export one or more versions in a single pass.

    Use the same reference for level and EQ or take them from different
    tracks. If you already have a ``Profile``, use it in place of a track.

    Parameters
    ----------
    target : str, path-like, bytes or binary file
        The mix to master. Bytes denote a path. A file object must support
        reading and seeking. Use a path for formats that require FFmpeg.
    reference : audio input, Profile or list
        A track in any of the input forms above, a ``Profile``, a path to a
        ``.mgprofile`` file, or a nonempty list mixing these. Each profile
        counts as one reference and divides its share among its tracks.
    results : sequence of Result
        At least one output, for example ``[mg.pcm24("master.wav")]``.
        Use distinct paths. Existing files are overwritten.
    config : Config, optional
        Processing settings. Profiles must match the sample rate and FFT
        size. To use a CLI profile, set its rate and ``fft_size="auto"``.
    preview_target, preview_result : Result, optional
        Save matching excerpts of the input and master. The loudest window
        of the master sets the position for both. Matchering prefers
        the limited master, then the plain one, then the peak-normalized
        one, regardless of output order. Preview settings control the
        path, encoding, and dither only.
    reference_weights_levels : list or tuple of numbers, optional
        One nonnegative weight per reference, in order. The sum must be
        finite and positive. Matchering normalizes the weights for you.
        The default gives each reference an equal share.
    reference_weights_frequencies : list or tuple of numbers, optional
        Independent EQ weights with the same rules and default. A track
        with zero EQ weight can set the level even if its analysis pieces
        are too short for an FFT.
    measure_loudness : bool, optional
        Measure integrated loudness (LUFS) and true peak (dBTP) before
        mastering and again before encoding each variant. Mono input
        counts as two identical channels. Off by default.

    Returns
    -------
    Report
        EQ curves, gain changes, limiter activity, and one entry per output.

    Raises
    ------
    RuntimeError
        If ``results`` is empty.
    ModuleError
        If an input, profile, or set of weights is invalid, or the audio
        cannot be processed.
    ConfigError
        If an analysis piece is shorter than one FFT window with EQ enabled.

    Examples
    --------
    >>> import matchering as mg
    >>> report = mg.process("mix.wav", "reference.wav", [mg.pcm24("master.wav")])

    Take the level from one track and the tone from another.

    >>> report = mg.process(
    ...     "mix.wav", ["level.wav", "tone.wav"], [mg.pcm16("single.wav")],
    ...     reference_weights_levels=[1, 0],
    ...     reference_weights_frequencies=[0, 1],
    ...     measure_loudness=True,
    ... )
    >>> loudness = report.results[0].loudness
    """
    if config is None:
        config = Config()

    debug("Please give us a star to help the project: https://github.com/sergree/matchering")
    debug_line()
    info(Code.INFO_LOADING)

    if not results:
        raise RuntimeError("The result list is empty")

    sources = _reference_list(reference, profiles=True)

    # Invalid weights take precedence over file errors
    levels = _reference_weights(reference_weights_levels, len(sources))
    frequencies = _reference_weights(reference_weights_frequencies, len(sources))

    temp_folder = config.temp_folder or get_temp_folder(results)

    loaded_target, target_sample_rate = load(target, "target", temp_folder)
    loaded_target, _ = check(loaded_target, target_sample_rate, config, "target")
    target_loudness = measure(loaded_target, config.internal_sample_rate) if measure_loudness else None

    references, weights_levels, weights_frequencies = _prepare_references(
        sources, levels, frequencies, loaded_target, config, temp_folder
    )

    requested = {result._variant for result in results}
    has_profile = any(isinstance(ref, ReferenceAnalysis) for ref in references)
    invalid_audio = Code.ERROR_REFERENCE_PROFILE_IS_DAMAGED if has_profile else Code.ERROR_VALIDATION
    # Give _run_stages ownership of the audio arrays so it can free them early
    inputs = [loaded_target, references]
    del loaded_target, references

    details = _Details()
    try:
        with np.errstate(over="raise", invalid="raise"):
            limited, plain, normalized, loaded_target = _run_stages(
                inputs,
                config,
                details=details,
                need_default=LIMITED in requested,
                need_no_limiter=PLAIN in requested,
                need_no_limiter_normalized=NORMALIZED in requested,
                reference_weights_levels=weights_levels,
                reference_weights_frequencies=weights_frequencies,
                keep_target=bool(preview_target or preview_result),
            )
    except (FloatingPointError, OverflowError) as error:
        raise ModuleError(invalid_audio) from error

    # Preview priority is independent of the order in which the user requested the files
    masters = {
        kind: data for kind, data in ((LIMITED, limited), (PLAIN, plain), (NORMALIZED, normalized)) if data is not None
    }
    preview_kind = next(iter(masters))

    # Validate all variants before opening the first file. FLOAT stores 32-bit samples.
    float_outputs = {result._variant for result in results if result.subtype.upper() == "FLOAT"}
    if preview_result and preview_result.subtype.upper() == "FLOAT":
        float_outputs.add(preview_kind)
    for kind, data in masters.items():
        if not _all_finite(data, single_precision=kind in float_outputs):
            raise ModuleError(invalid_audio)

    rate = config.internal_sample_rate
    loudness = {kind: measure(data, rate) for kind, data in masters.items()} if measure_loudness else {}
    report = build_report(results, details, config.fft_size, rate, loudness, target_loudness)

    debug_line()
    info(Code.INFO_EXPORTING)
    comment = f"Track mastered with Matchering {__version__} https://github.com/sergree/matchering"
    for result in results:
        save(result.file, masters[result._variant], rate, result.subtype, dither=result.dither, comment=comment)

    if preview_target or preview_result:
        assert loaded_target is not None
        create_preview(loaded_target, masters[preview_kind], config, preview_target, preview_result)

    debug_line()
    info(Code.INFO_COMPLETED)
    return report
