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

"""Choose a master variant and its output format."""

import os

import soundfile as sf

from .saver import DITHER_BITS

LIMITED, PLAIN, NORMALIZED = "limited", "plain", "normalized"


class Result:
    """Specify one output file, its encoding, and the master to write.

    Parameters
    ----------
    file : str or path-like
        Output path. The extension selects the container, for example
        ``.wav`` or ``.flac``. Missing directories are created on export.
    subtype : str
        SoundFile subtype, such as ``"PCM_16"``, ``"PCM_24"``, or
        ``"FLOAT"`` for 32-bit floating-point WAV.
    use_limiter : bool, optional
        Apply the Hyrax peak limiter. On by default.
    normalize : bool, optional
        With the limiter off, peak-normalize the master by default.
        Set both flags to ``False`` for the plain master. Peaks can
        exceed full scale. Use ``"FLOAT"`` or ``"DOUBLE"`` to keep them.
        Other subtypes reject peaks above 0 dBFS (error 4203).
    dither : bool, optional
        Apply TPDF dither to 16-bit and 24-bit PCM by default. It changes
        the least significant bits, with independent noise per channel.
        Pass ``False`` to disable it. Other subtypes ignore this setting.

    Raises
    ------
    TypeError
        If the extension is missing or the format and subtype are
        unsupported together.

    Examples
    --------
    Keep the peaks intact for further processing in a DAW.

    >>> import matchering as mg
    >>> output = mg.Result("mix-float.wav", "FLOAT", use_limiter=False, normalize=False)
    """

    def __init__(
        self,
        file: str | os.PathLike[str],
        subtype: str,
        use_limiter: bool = True,
        normalize: bool = True,
        dither: bool = True,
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
        """Whether this output will receive dither when written."""
        return self.dither and self.subtype.upper() in DITHER_BITS


def pcm16(file: str | os.PathLike[str], dither: bool = True) -> Result:
    """Request a limited 16-bit PCM master at the given path.

    Pass ``dither=False`` to disable TPDF dither. Use ``Result`` to
    export without the limiter.
    """
    return Result(file, "PCM_16", dither=dither)


def pcm24(file: str | os.PathLike[str], dither: bool = True) -> Result:
    """Request a limited 24-bit PCM master at the given path.

    Pass ``dither=False`` to disable TPDF dither. Use ``Result`` to
    export without the limiter.
    """
    return Result(file, "PCM_24", dither=dither)
