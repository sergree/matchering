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

"""Extract matching excerpts from a mix and its master."""

from dataclasses import dataclass

import numpy as np

from .checker import _check_output
from .defaults import Config
from .dsp import batch_rms_2d, clip, fade, size
from .log import Code, debug, debug_line, info
from .results import Result
from .saver import save
from .utils import time_str


@dataclass(eq=False)
class _Preview:
    start: int
    end: int
    outputs: list[tuple[Result, np.ndarray, str]]

    def write(self, config: Config) -> None:
        rate = config.internal_sample_rate
        debug_line()
        info(Code.INFO_MAKING_PREVIEWS)
        debug(
            f"The maximum duration of the preview is {config.preview_size / rate} seconds, "
            f"with the analysis step of {config.preview_analysis_step / rate} seconds"
        )
        debug(f"The best part to preview: {time_str(self.start, rate)} - {time_str(self.end, rate)}")
        for output, samples, name in self.outputs:
            save(output.file, samples, rate, output.subtype, name, dither=output.dither)


def _prepare_preview(
    target: np.ndarray,
    result: np.ndarray,
    config: Config,
    preview_target: Result | None,
    preview_result: Result | None,
    invalid_audio: Code,
) -> _Preview:
    # A view of all overlapping windows can exceed NumPy's 32-bit index range
    width = min(config.preview_size, size(result))
    starts = range(0, size(result) - width + 1, config.preview_analysis_step)
    levels = [batch_rms_2d(result[pos : pos + width][None]) for pos in starts]
    start = starts[int(np.argmax(levels))]
    end = start + width
    outputs = []
    if preview_target:
        outputs.append((preview_target, clip(target[start:end], config.threshold), "target preview"))
    if preview_result:
        outputs.append((preview_result, result[start:end], "result preview"))
    if width < size(result):
        fade_size = int(min(config.preview_fade_size, width // config.preview_fade_coefficient))
        outputs = [(output, fade(piece, fade_size), name) for output, piece, name in outputs]

    # A float master may exceed full scale outside the excerpt or under a fade
    for output, samples, _ in outputs:
        _check_output(samples, {output.subtype.upper()}, invalid_audio)
    return _Preview(start, end, outputs)


def create_preview(
    target: np.ndarray,
    result: np.ndarray,
    config: Config,
    preview_target: Result | None,
    preview_result: Result | None,
) -> None:
    """Write excerpts of the input and master at the loudest window of the master."""
    preview = _prepare_preview(target, result, config, preview_target, preview_result, Code.ERROR_VALIDATION)
    preview.write(config)
