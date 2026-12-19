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

import numpy as np

from .defaults import Config
from .dsp import batch_rms_2d, clip, fade, size, strided_app_2d
from .log import Code, debug, debug_line, info
from .results import Result
from .saver import save
from .utils import time_str


def create_preview(
    target: np.ndarray,
    result: np.ndarray,
    config: Config,
    preview_target: Result | None,
    preview_result: Result | None,
) -> None:
    """Write excerpts of the input and master at the loudest window of the master."""
    debug_line()
    info(Code.INFO_MAKING_PREVIEWS)

    debug(
        f"The maximum duration of the preview is {config.preview_size / config.internal_sample_rate} seconds, "
        f"with the analysis step of {config.preview_analysis_step / config.internal_sample_rate} seconds"
    )

    target_pieces = strided_app_2d(target, config.preview_size, config.preview_analysis_step)
    result_pieces = strided_app_2d(result, config.preview_size, config.preview_analysis_step)

    # Measure one window at a time so reshaping strided audio never copies all the overlapping windows
    result_loudest_piece_idx = np.argmax(
        [batch_rms_2d(result_pieces[window][None]) for window in range(size(result_pieces))]
    )

    # Clip only the selected window to avoid copying the entire target
    target_piece = clip(target_pieces[result_loudest_piece_idx], config.threshold)
    result_piece = result_pieces[result_loudest_piece_idx].copy()

    del target_pieces, result_pieces

    debug_sample_begin = config.preview_analysis_step * int(result_loudest_piece_idx)
    debug_sample_end = debug_sample_begin + size(result_piece)
    debug(
        f"The best part to preview: "
        f"{time_str(debug_sample_begin, config.internal_sample_rate)} "
        f"- {time_str(debug_sample_end, config.internal_sample_rate)}"
    )

    if size(result) != size(result_piece):
        fade_size = min(
            config.preview_fade_size,
            size(result_piece) // config.preview_fade_coefficient,
        )
        fade_size = int(fade_size)
        target_piece, result_piece = fade(target_piece, fade_size), fade(result_piece, fade_size)

    if preview_target:
        save(
            preview_target.file,
            target_piece,
            config.internal_sample_rate,
            preview_target.subtype,
            "target preview",
            dither=preview_target.dither,
        )

    if preview_result:
        save(
            preview_result.file,
            result_piece,
            config.internal_sample_rate,
            preview_result.subtype,
            "result preview",
            dither=preview_result.dither,
        )
