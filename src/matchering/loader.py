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

"""Decode audio with SoundFile and fall back to FFmpeg for files on disk."""

import os
import subprocess
import tempfile
from typing import BinaryIO, TypeAlias

import numpy as np
import soundfile as sf

from .log import Code, ModuleError, debug, info, warning

_FileInput: TypeAlias = str | os.PathLike[str] | bytes | BinaryIO


def _decode_path(file: bytes) -> str | bytes:
    if os.name != "nt":
        return file
    try:
        return os.fsdecode(file)
    except UnicodeDecodeError:
        # Legacy bytes paths use the active Windows code page
        return file.decode("mbcs")


def load(file: _FileInput, file_type: str, temp_folder: str) -> tuple[np.ndarray, int]:
    """Decode a track at its original sample rate and channel count.

    Parameters
    ----------
    file : str, path-like, bytes or binary file
        A path or a readable, seekable file object positioned at the
        start of the audio file. Bytes denote a path. If SoundFile does
        not recognize the format, only paths can fall back to FFmpeg.
    file_type : str
        Use ``"target"`` or ``"reference"`` to select log and error codes.
    temp_folder : str
        Directory for the temporary WAV file if FFmpeg is needed.

    Returns
    -------
    audio : ndarray of shape (frames, channels)
        Floating-point samples. Mono has one column.
    sample_rate : int
        Sample rate in Hz.

    Raises
    ------
    ModuleError
        If decoding fails (4001 for the target, 4101 for a reference).

    Examples
    --------
    >>> import matchering as mg
    >>> audio, rate = mg.load("mix.wav", "target", ".")
    >>> stereo, rate = mg.check(audio, rate, mg.Config(), "target")
    """
    file_type = file_type.upper()
    # SoundFile uses the Unicode API on Windows only for str paths
    if isinstance(file, bytes):
        file = _decode_path(file)
    debug(f"Loading the {file_type} file: '{file}'...")
    try:
        # SoundFile also reads bytes paths, which its type hints omit
        with sf.SoundFile(file) as source:  # ty: ignore[invalid-argument-type]
            sound = source.read(always_2d=True)
            sample_rate = source.samplerate
            lossy = source.subtype in ("MPEG_LAYER_III", "VORBIS", "OPUS")
    except RuntimeError as error:
        debug(error)
        message = str(error)
        unknown = "unknown format" in message or "Format not recognised" in message
        failure = Code.ERROR_TARGET_LOADING if file_type == "TARGET" else Code.ERROR_REFERENCE_LOADING
        if not unknown or not isinstance(file, (str, os.PathLike, bytes)):
            raise ModuleError(failure) from None
        decoded = __load_with_ffmpeg(file, temp_folder)
        if decoded is None:
            raise ModuleError(failure) from None
        sound, sample_rate = decoded
        # The temporary WAV no longer identifies the original codec
        lossy = True

    if lossy:
        if file_type == "TARGET":
            warning(Code.WARNING_TARGET_IS_LOSSY)
        else:
            info(Code.INFO_REFERENCE_IS_LOSSY)
    debug(f"The {file_type} file is loaded")
    return sound, sample_rate


def __load_with_ffmpeg(file: str | os.PathLike[str] | bytes, temp_folder: str) -> tuple[np.ndarray, int] | None:
    debug(f"Trying to load '{file}' with ffmpeg...")
    if temp_folder:
        os.makedirs(temp_folder, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=temp_folder or ".") as work:
        temp_file = os.path.join(work, "decoded.wav")
        try:
            subprocess.check_call(
                ["ffmpeg", "-nostdin", "-i", file, temp_file], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
            )
        except FileNotFoundError:
            debug(
                "ffmpeg is not found in the system! "
                "Download, install and add it to PATH: https://www.ffmpeg.org/download.html"
            )
            return None
        except subprocess.CalledProcessError:
            debug(f"ffmpeg cannot convert '{file}' to .wav!")
            return None
        return sf.read(temp_file, always_2d=True)
