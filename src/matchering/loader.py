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
import subprocess
from typing import BinaryIO, TypeAlias

import numpy as np
import soundfile as sf

from .log import Code, ModuleError, debug, info, warning
from .utils import random_file

# A bytes value is a file name, audio in memory goes through a file object
_FileInput: TypeAlias = str | os.PathLike[str] | bytes | BinaryIO


def _decode_path(file: bytes) -> str | bytes:
    if os.name != "nt":
        return file
    try:
        return os.fsdecode(file)
    except UnicodeDecodeError:
        # Legacy bytes paths use the active Windows code page.
        return file.decode("mbcs")


def load(file: _FileInput, file_type: str, temp_folder: str) -> tuple[np.ndarray, int]:
    file_type = file_type.upper()
    # soundfile opens a str path with the Unicode API, a UTF-8 bytes path fails on Windows
    if isinstance(file, bytes):
        file = _decode_path(file)
    sound, sample_rate = None, None
    debug(f"Loading the {file_type} file: '{file}'...")
    try:
        # soundfile reads a bytes path too, its annotation does not list it
        sound, sample_rate = sf.read(file, always_2d=True)  # ty: ignore[invalid-argument-type]
    except RuntimeError as e:
        debug(e)
        e = str(e)
        # ffmpeg reads paths only, audio in memory that soundfile cannot read stays an error
        if isinstance(file, (str, os.PathLike, bytes)) and ("unknown format" in e or "Format not recognised" in e):
            sound, sample_rate = __load_with_ffmpeg(file, file_type, temp_folder)
    if sound is None or sample_rate is None:
        if file_type == "TARGET":
            raise ModuleError(Code.ERROR_TARGET_LOADING)
        else:
            raise ModuleError(Code.ERROR_REFERENCE_LOADING)
    debug(f"The {file_type} file is loaded")
    return sound, sample_rate


def __load_with_ffmpeg(
    file: str | os.PathLike[str] | bytes, file_type: str, temp_folder: str
) -> tuple[np.ndarray | None, int | None]:
    sound, sample_rate = None, None
    debug(f"Trying to load '{file}' with ffmpeg...")
    temp_file = os.path.join(temp_folder, random_file(prefix="temp"))
    # The temp folder may not exist yet
    if temp_folder:
        os.makedirs(temp_folder, exist_ok=True)
    with open(os.devnull, "w") as devnull:
        try:
            subprocess.check_call(["ffmpeg", "-i", file, temp_file], stdout=devnull, stderr=devnull)
            sound, sample_rate = sf.read(temp_file, always_2d=True)
            if file_type == "TARGET":
                warning(Code.WARNING_TARGET_IS_LOSSY)
            else:
                info(Code.INFO_REFERENCE_IS_LOSSY)
            os.remove(temp_file)
        except FileNotFoundError:
            debug(
                "ffmpeg is not found in the system! "
                "Download, install and add it to PATH: https://www.ffmpeg.org/download.html"
            )
        except subprocess.CalledProcessError:
            debug(f"ffmpeg cannot convert '{file}' to .wav!")
    return sound, sample_rate
