# -*- coding: utf-8 -*-

"""
Matchering - Audio Matching and Mastering Python Library
Copyright (C) 2016-2022 Sergree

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

# True peak: the loudest sample after oversampling the signal 4 times, in dBTP.
# Long files are read in blocks with a margin, so memory stays flat. A silent file
# is -inf dBTP, a file with NaN gives NaN, and neither turns into a quiet zero.

import math
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import resample_poly

OVERSAMPLING = 4
BLOCK_SECONDS = 60
# Half the length of the polyphase filter that resample_poly builds
MARGIN = 10 * OVERSAMPLING


def true_peak_db(path: Path) -> float:
    peak = 0.0
    with sf.SoundFile(str(path)) as handle:
        frames, step = handle.frames, handle.samplerate * BLOCK_SECONDS
        start = 0
        while start < frames:
            first, last = max(0, start - MARGIN), min(frames, start + step + MARGIN)
            handle.seek(first)
            data = handle.read(last - first, dtype="float64", always_2d=True)
            up = resample_poly(data, OVERSAMPLING, 1, axis=0)
            keep = slice((start - first) * OVERSAMPLING, (min(frames, start + step) - first) * OVERSAMPLING)
            loudest = float(np.max(np.abs(up[keep]), initial=0.0))
            if not math.isfinite(loudest):
                return loudest
            peak = max(peak, loudest)
            start += step
    return 20 * math.log10(peak) if peak > 0 else -math.inf


def true_peak_rise(old: Path, new: Path) -> float:
    """How much louder the true peak got, in dBTP. Two silent files did not move."""
    before, after = true_peak_db(old), true_peak_db(new)
    if before == -math.inf and after == -math.inf:
        return 0.0
    return after - before
