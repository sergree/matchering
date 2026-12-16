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

import math
import os
from collections.abc import Sequence
from typing import TypeAlias, TypeVar

from .checker import check, check_equality
from .defaults import Config
from .dsp import channel_count, size
from .loader import _FileInput, load
from .log import Code, ModuleError, debug, debug_line, info
from .preview_creator import create_preview
from .results import Result
from .saver import save
from .stages import _main
from .stages import main as main
from .utils import get_temp_folder

_PathT = TypeVar("_PathT", bound=_FileInput)
_Weights: TypeAlias = list[float] | list[int] | tuple[float, ...]


def process(
    target: _FileInput,
    reference: _FileInput | list[_PathT],
    results: Sequence[Result],
    config: Config | None = None,
    preview_target: Result | None = None,
    preview_result: Result | None = None,
    reference_weights_levels: _Weights | None = None,
    reference_weights_frequencies: _Weights | None = None,
) -> None:
    if config is None:
        config = Config()

    debug("Please give us a star to help the project: https://github.com/sergree/matchering")
    debug_line()
    info(Code.INFO_LOADING)

    if not results:
        raise RuntimeError("The result list is empty")

    # A single reference takes the same inputs as the target, a file object included
    if isinstance(reference, list):
        references = reference
    elif isinstance(reference, (str, os.PathLike, bytes)) or hasattr(reference, "read"):
        references = [reference]
    else:
        raise RuntimeError('"reference" must be a file name or a list of file names')

    for weights in (reference_weights_levels, reference_weights_frequencies):
        if weights is None:
            continue
        valid = isinstance(weights, (list, tuple)) and len(weights) == len(references)
        if valid:
            try:
                total = sum(weights)
                valid = all(math.isfinite(w) and w >= 0 for w in weights)
                valid = valid and math.isfinite(total) and total > 0
            except (TypeError, ValueError, OverflowError):
                valid = False
        if not valid:
            raise ModuleError(Code.ERROR_REFERENCE_WEIGHTS)

    # Get a temporary folder for converting mp3's
    temp_folder = config.temp_folder or get_temp_folder(results)

    # Load the target
    loaded_target, target_sample_rate = load(target, "target", temp_folder)
    # Analyze the target
    loaded_target, target_sample_rate = check(loaded_target, target_sample_rate, config, "target")

    # Load all references
    loaded_references = []
    reference_sample_rate = None
    for i, reference_path in enumerate(references):
        ref, ref_sr = load(reference_path, f"reference_{i}", temp_folder)
        # Analyze the reference
        ref, ref_sr = check(ref, ref_sr, config, f"reference_{i}")
        loaded_references.append(ref)
        if reference_sample_rate is None:
            reference_sample_rate = ref_sr
        # A loop variable would keep the last reference in memory until process() returns.
        del ref

    # Analyze the target and the references together
    if not config.allow_equality:
        for loaded_reference in loaded_references:
            check_equality(loaded_target, loaded_reference)
            del loaded_reference

    # Validation of the most important conditions
    if (
        not (target_sample_rate == reference_sample_rate == config.internal_sample_rate)
        or not (channel_count(loaded_target) == 2)
        or not all(channel_count(ref) == 2 for ref in loaded_references)
        or not (size(loaded_target) > config.fft_size)
        or not all(size(ref) > config.fft_size for ref in loaded_references)
    ):
        raise ModuleError(Code.ERROR_VALIDATION)

    # Default weights: equal distribution
    if reference_weights_levels is None:
        reference_weights_levels = [1.0 / len(loaded_references)] * len(loaded_references)
    if reference_weights_frequencies is None:
        reference_weights_frequencies = [1.0 / len(loaded_references)] * len(loaded_references)

    # Let _main release the audio arrays as soon as it finishes using them.
    inputs = [loaded_target, loaded_references]
    del loaded_target, loaded_references
    result, result_no_limiter, result_no_limiter_normalized, loaded_target = _main(
        inputs,
        config,
        need_default=any(rr.use_limiter for rr in results),
        need_no_limiter=any(not rr.use_limiter and not rr.normalize for rr in results),
        need_no_limiter_normalized=any(not rr.use_limiter and rr.normalize for rr in results),
        reference_weights_levels=reference_weights_levels,
        reference_weights_frequencies=reference_weights_frequencies,
        keep_target=bool(preview_target or preview_result),
    )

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
        )

    # Creating a preview (if needed)
    if preview_target or preview_result:
        assert loaded_target is not None
        result = next(item for item in [result, result_no_limiter, result_no_limiter_normalized] if item is not None)
        create_preview(loaded_target, result, config, preview_target, preview_result)

    debug_line()
    info(Code.INFO_COMPLETED)
