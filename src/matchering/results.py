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

import os

import soundfile as sf

from .saver import DITHER_BITS

LIMITED, PLAIN, NORMALIZED = "limited", "plain", "normalized"


class Result:
    def __init__(
        self,
        file: str | os.PathLike[str],
        subtype: str,
        use_limiter: bool = True,
        normalize: bool = True,
        dither: bool = False,
    ):
        _, file_ext = os.path.splitext(file)
        file_ext = file_ext[1:].upper()
        if not file_ext:
            raise TypeError(
                f"Cannot save the result to '{file}': the file name has no extension, the output format is unknown"
            )
        if not sf.check_format(file_ext):
            raise TypeError(f"Cannot save the result to '{file}': {file_ext} is not a supported output format")
        if not sf.check_format(file_ext, subtype):
            raise TypeError(
                f"Cannot save the result to '{file}': the {file_ext} format does not have the {subtype} subtype"
            )
        self.file = file
        self.subtype = subtype
        self.use_limiter = use_limiter
        self.normalize = normalize
        self.dither = dither

    @property
    def _variant(self) -> str:
        if self.use_limiter:
            return LIMITED
        return NORMALIZED if self.normalize else PLAIN

    @property
    def dithered(self) -> bool:
        """Whether this result will be dithered on export."""
        return self.dither and self.subtype.upper() in DITHER_BITS


def pcm16(file: str | os.PathLike[str], dither: bool = False) -> Result:
    return Result(file, "PCM_16", dither=dither)


def pcm24(file: str | os.PathLike[str], dither: bool = False) -> Result:
    return Result(file, "PCM_24", dither=dither)
