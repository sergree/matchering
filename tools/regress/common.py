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

# Shared pieces of the regression stand: cases, expected files, thresholds

import argparse
import importlib
import json
import re
import tomllib
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Literal
from unittest.mock import patch

# Every case asks for all of these: name, subtype, use_limiter, normalize
RESULTS = (
    ("pcm16.wav", "PCM_16", True, True),
    ("pcm24.wav", "PCM_24", True, True),
    ("float.wav", "FLOAT", False, False),
    ("float_norm.wav", "FLOAT", False, True),
)
PREVIEWS = ("preview_target.mp3", "preview_result.mp3")
OUTPUTS = tuple(name for name, *_ in RESULTS) + PREVIEWS
# What every result must be with the default Config: 44.1 kHz, stereo
OUTPUT_FORMATS = {name: ("WAV", subtype) for name, subtype, _, _ in RESULTS} | dict.fromkeys(
    PREVIEWS, ("MP3", "MPEG_LAYER_III")
)
OUTPUT_SAMPLERATE = 44100
OUTPUT_CHANNELS = 2
NATIVE: dict[str, Literal["int16", "int32", "float32", "float64"]] = {
    "PCM_16": "int16",
    "PCM_24": "int32",
    "PCM_32": "int32",
    "FLOAT": "float32",
    "DOUBLE": "float64",
}
AUDIO_EXTENSIONS = {".wav", ".flac", ".mp3", ".aif", ".aiff", ".ogg", ".oga", ".opus"}
# Lines of the library's debug log that count what happened
FIR_LINE = "FIR for the matching EQ"
CONVOLUTION_LINE = "Convolving the TARGET audio with calculated FIRs..."
RESAMPLING_LINE = "Resampling "
LIMITER_STARTED = "The limiter is started"
LIMITER_APPLIED = "Finalizing the gain envelope..."
LIMITER_NOT_NEEDED = "The limiter is not needed!"
# Limits for a change with slightly different arithmetic (a ported smoother, another resampler):
# an EQ curve may move at most 0.05 dB, the difference of a result must stay below -70 dB,
# and its true peak may rise at most 0.01 dBTP
EQ_MAX_DIFF_DB = 0.05
RMS_DIFF_MAX_DB = -70.0
TRUE_PEAK_MAX_RISE_DB = 0.01
TRIM_SECONDS = 1
WHOLE_FILE_BELOW_SECONDS = 4
TOLERANCE_HELP = (
    "allow a slightly different arithmetic: EQ curves move at most 0.05 dB, the difference stays "
    "below -70 dB, the true peak rises at most 0.01 dBTP"
)
# An id becomes the name of one folder, so it stays short, plain and unique
IDENTIFIER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
OUTPUT_PATH = re.compile(r"'[^']*[/\\](" + "|".join(re.escape(name) for name in OUTPUTS) + ")'")


class StandError(Exception):
    """The stand cannot do its job. The message is safe to print."""


@dataclass(frozen=True)
class Case:
    identifier: str
    target: str
    references: tuple[str, ...]
    force_ffmpeg: bool = False
    limiter_used: bool | None = None
    log_contains: tuple[str, ...] = ()
    slow: bool = False

    @property
    def files(self) -> tuple[str, ...]:
        return (self.target, *self.references)

    def expected_checks(self) -> set[str]:
        names = {"hooks_attached", "lowess_seen", "resample_seen"}
        if self.limiter_used is not None:
            names.add("limiter_used")
        names.update(f"log_contains_{number}" for number in range(1, len(self.log_contains) + 1))
        return names


def add_tolerance_options(parser: argparse.ArgumentParser) -> None:
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--tolerance", action="store_true", help=TOLERANCE_HELP)
    mode.add_argument(
        "--resample-tolerance",
        action="store_true",
        help="apply the same limits only to cases where the base resampled audio",
    )
    parser.add_argument(
        "--convolution-tolerance",
        action="store_true",
        help="allow rounding in masters after EQ convolution, keeping previews and intermediates strict",
    )


def keep_text(text: str) -> str:
    return text


def arrays_expected(lowess: int, resampled: int) -> set[str]:
    """The intermediates a run must leave: one pair per LOWESS call, one array per resampler call."""
    names = {f"lowess_{number:02d}_{part}.npy" for number in range(1, lowess + 1) for part in ("in", "out")}
    return names | {f"resample_{number:02d}.npy" for number in range(1, resampled + 1)}


def load_cases(path: Path, folder_names: bool = True) -> list[Case]:
    """Cases of a file. With folder_names the ids become folder names, so they must be
    plain and unique; an own folder shows its cases as own_NN and may name them as it likes."""
    keys = {"id", "target", "reference", "limiter_used", "force_ffmpeg", "log_contains", "slow"}
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except OSError as error:
        raise StandError(f"cannot read {path.name}: {error.strerror}") from None
    except tomllib.TOMLDecodeError as error:
        raise StandError(f"{path.name} is not valid TOML: {error}") from None
    entries = data.get("case")
    if not isinstance(entries, list) or not entries:
        raise StandError(f"{path.name} has no [[case]] entries")
    cases: list[Case] = []
    seen: set[str] = set()
    for number, entry in enumerate(entries, 1):
        label = f"{path.name}, case {number}"
        if not isinstance(entry, dict):
            raise StandError(f"{label}: must be a [[case]] table")
        if unknown := sorted(set(entry) - keys):
            raise StandError(f"{label}: unknown keys {unknown}")
        identifier = entry.get("id", f"case_{number:02d}")
        if not isinstance(identifier, str) or not identifier.strip():
            raise StandError(f"{label}: 'id' must be a non-empty string")
        if folder_names:
            if not IDENTIFIER.match(identifier):
                raise StandError(f"{label}: 'id' must be one folder name: letters, digits, dot, dash or underscore")
            if identifier.casefold() in seen:
                raise StandError(f"{label}: id is used twice, names that differ only in case count as the same")
            seen.add(identifier.casefold())
        target = entry.get("target")
        if not isinstance(target, str) or not target.strip():
            raise StandError(f"{label}: 'target' must be a file name")
        references = entry.get("reference")
        if isinstance(references, str):
            references = [references]
        if (
            not isinstance(references, list)
            or not references
            or not all(isinstance(r, str) and r.strip() for r in references)
        ):
            raise StandError(f"{label}: 'reference' must be a file name or a non-empty list of them")
        for key in ("limiter_used", "force_ffmpeg", "slow"):
            if key in entry and not isinstance(entry[key], bool):
                raise StandError(f"{label}: '{key}' must be true or false")
        log_contains = entry.get("log_contains", [])
        if not isinstance(log_contains, list) or not all(isinstance(item, str) and item for item in log_contains):
            raise StandError(f"{label}: 'log_contains' must be a list of lines")
        for file in (target, *references):
            if Path(file).is_absolute() or ".." in Path(file).parts:
                raise StandError(f"{label}: paths must stay inside the audio folder")
        cases.append(
            Case(
                identifier,
                target,
                tuple(references),
                bool(entry.get("force_ffmpeg", False)),
                entry.get("limiter_used"),
                tuple(log_contains),
                bool(entry.get("slow", False)),
            )
        )
    return cases


def audio_files(folder: Path) -> list[str]:
    if not folder.is_dir():
        return []
    return sorted(path.name for path in folder.iterdir() if path.is_file() and path.suffix.lower() in AUDIO_EXTENSIONS)


def hide_output_paths(text: str) -> str:
    """Where a result was written says nothing about the sound: make it the same on every run."""
    return OUTPUT_PATH.sub(lambda match: f"'<out>/{match.group(1)}'", text)


def redactor(folder: Path, names: list[str]) -> Callable[[str], str]:
    """Hide the folder path and every file name behind neutral ids.

    Only whole names, extension included: a bare stem such as "target" would also hit
    the library's word TARGET and the stand's own file preview_target.mp3."""
    hidden = {str(folder).lower(): "<own folder>", folder.as_posix().lower(): "<own folder>"}
    hidden.update({name.lower(): f"own_file_{number:02d}" for number, name in enumerate(names, 1)})
    pattern = re.compile("|".join(re.escape(rule) for rule in sorted(hidden, key=len, reverse=True)), re.IGNORECASE)
    return lambda text: pattern.sub(lambda match: hidden[match.group(0).lower()], text)


def own_redactor(folder: Path, cases: list[Case]) -> Callable[[str], str]:
    """Hide everything that names a track of the own folder, the missing ones included."""
    present = audio_files(folder)
    mentioned = {Path(file).name for case in cases for file in case.files}
    return redactor(folder.resolve(), sorted({*present, *mentioned}))


def force_ffmpeg() -> Callable[[], None]:
    """Make mp3 look unknown to libsndfile, so the library has to call ffmpeg. Returns how to undo it."""
    loader = importlib.import_module("matchering.loader")
    # Both sf.read in 2.0.6 and the current loader open a SoundFile
    open_file = getattr(getattr(loader, "sf", None), "SoundFile", None)
    if open_file is None:
        raise StandError("cannot force ffmpeg: matchering.loader has no sf.SoundFile in this version")

    def open_without_mp3(file, mode="r", *args, **kwargs):
        if mode == "r" and str(file).lower().endswith(".mp3"):
            raise RuntimeError("Error unknown format (forced by the regression stand)")
        return open_file(file, mode, *args, **kwargs)

    patcher = patch.object(loader.sf, "SoundFile", open_without_mp3)
    patcher.start()
    return patcher.stop


def limiter_state(lines: list[str]) -> bool | None:
    """Return None if the log cannot confirm whether limiting was needed."""
    applied = LIMITER_APPLIED in lines
    bypassed = LIMITER_NOT_NEEDED in lines
    if applied == bypassed or not any(line.startswith(LIMITER_STARTED) for line in lines):
        return None
    return applied


def read_json(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def display_ids(cases: list[Case], prefix: str | None) -> list[str]:
    if prefix is None:
        return [case.identifier for case in cases]
    return [f"{prefix}_{number:02d}" for number in range(1, len(cases) + 1)]
