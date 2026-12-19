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

"""Write audio files with optional dither for integer PCM."""

import os
from collections.abc import Iterator

import numpy as np
import soundfile as sf

from .log import debug

DITHER_BITS = {"PCM_16": 16, "PCM_24": 24}
DITHER_BLOCK = 8192
DITHER_SEED = 2016
_COMMENT_FORMATS = ("AIFF", "CAF", "FLAC", "MP3", "OGG", "RF64", "WAV", "WAVEX")


def _dithered(result: np.ndarray, bits: int) -> Iterator[np.ndarray]:
    """Quantize in blocks using two random draws per sample per channel."""
    rng = np.random.RandomState(DITHER_SEED)
    scale = 2 ** (bits - 1)
    for start in range(0, len(result), DITHER_BLOCK):
        piece = np.asarray(result[start : start + DITHER_BLOCK], dtype=np.float64)
        pair = rng.random_sample((*piece.shape, 2))
        integers = np.floor(piece * scale + 0.5 + (pair[..., 0] - pair[..., 1]))
        integers = np.clip(integers, -scale, scale - 1).astype(np.int32)
        if bits == 24:
            # The upper 24 bits of an int32 carry the samples
            integers <<= 8
            yield integers
        else:
            yield integers.astype(np.int16)


def save(
    file: str | os.PathLike[str],
    result: np.ndarray,
    sample_rate: int,
    subtype: str,
    name: str = "result",
    dither: bool = False,
    *,
    comment: str | None = None,
) -> None:
    """Write audio at the supplied rate, optionally dithering 16-bit or 24-bit PCM."""
    name = name.upper()
    debug(f"Saving the {name} {sample_rate} Hz Stereo {subtype} to: '{file}'...")
    folder = os.path.dirname(file)
    if folder:
        os.makedirs(folder, exist_ok=True)
    bits = DITHER_BITS.get(subtype.upper()) if dither else None
    if bits is not None:
        debug(f"Dithering the {name} with TPDF noise before {subtype}...")
    channels = 1 if result.ndim == 1 else result.shape[1]
    with sf.SoundFile(file, "w", samplerate=sample_rate, channels=channels, subtype=subtype) as handle:
        if comment is not None and handle.format in _COMMENT_FORMATS:
            handle.comment = comment
        if bits is None:
            handle.write(result)
        else:
            for integers in _dithered(result, bits):
                handle.write(integers)
    debug(f"'{file}' is saved")
