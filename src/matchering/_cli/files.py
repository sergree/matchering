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

"""Plan output paths and protect inputs when publishing files."""

from __future__ import annotations

import os
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from ..profile import PROFILE_EXTENSION
from ..results import Result
from . import UsageError

if TYPE_CHECKING:
    import argparse
    from collections.abc import Generator, Sequence

SUBTYPES = {16: "PCM_16", 24: "PCM_24", 32: "FLOAT"}
# Lossy formats have no bit depth to choose
CODECS = {".mp3": "MPEG_LAYER_III", ".ogg": "VORBIS"}
FOLDER_FORMATS = ("wav", "flac", "aiff", "mp3", "ogg")
TRACK_EXTENSIONS = (
    ".aif",
    ".aifc",
    ".aiff",
    ".au",
    ".caf",
    ".flac",
    ".m4a",
    ".mp3",
    ".oga",
    ".ogg",
    ".opus",
    ".rf64",
    ".w64",
    ".wav",
)


@dataclass(frozen=True)
class Output:
    path: Path
    subtype: str


@dataclass(frozen=True)
class Track:
    target: Path
    results: tuple[Output, ...]
    preview: Output | None = None

    @property
    def outputs(self) -> tuple[Output, ...]:
        return self.results + ((self.preview,) if self.preview else ())


def output_extension(args: argparse.Namespace) -> str:
    """Return the common output extension in lowercase, including the dot."""
    if Path(args.target).is_dir():
        return f".{args.format or 'wav'}"
    return Path(args.result).suffix.lower()


def is_profile(path: Path) -> bool:
    return path.suffix.lower() == PROFILE_EXTENSION


def key(path: Path) -> str:
    return os.path.normcase(os.path.realpath(path))


def is_inside(path: str, folder: str) -> bool:
    return Path(path).is_relative_to(folder)


def make_outputs(
    folder: Path, stem: str, extension: str, bits: Sequence[int], subtypes: Sequence[str], preview: str | None
) -> tuple[tuple[Output, ...], Output | None]:
    names = [f"{stem}{extension}"] if len(bits) == 1 else [f"{stem}.{bit}{extension}" for bit in bits]
    results = tuple(Output(folder / name, subtype) for name, subtype in zip(names, subtypes, strict=True))
    note = Output(folder / f"{stem}.preview.wav", preview) if preview else None
    return results, note


def subtypes_for(extension: str, bits: Sequence[int], bit_given: bool) -> list[str]:
    extension = extension.lower()
    if extension in CODECS:
        if bit_given:
            raise UsageError(f"--bit does not apply to {extension[1:]} files")
        return [CODECS[extension]]
    if extension == ".flac" and 32 in bits:
        raise UsageError("FLAC does not support 32-bit float. Use -b 16 or -b 24")
    return [SUBTYPES[bit] for bit in bits]


def ensure_writable(outputs: Sequence[Output]) -> None:
    try:
        for output in outputs:
            Result(output.path, output.subtype)
    except TypeError as error:
        raise UsageError(f"{error}. Try WAV or check which formats your version of libsndfile supports.") from None


def plan_file(args: argparse.Namespace, bits: Sequence[int], target: Path) -> Track:
    result = Path(args.result)
    if result.is_dir():
        raise UsageError(f"{result} is a folder. Name the result file, for example {result / target.name}")
    if args.recursive:
        raise UsageError("--recursive is for a folder of tracks")
    if args.format:
        raise UsageError("--format is for a folder of tracks")
    extension = result.suffix
    if not extension:
        raise UsageError(f"{result.name} has no extension. Specify the output format with a file extension")
    preview = SUBTYPES[max(bits)] if args.preview else None
    results, note = make_outputs(
        result.parent, result.stem, extension, bits, subtypes_for(extension, bits, args.bit is not None), preview
    )
    track = Track(target, results, note)
    ensure_writable(track.outputs)
    return track


def plan_folder(args: argparse.Namespace, bits: Sequence[int], target: Path, references: Sequence[Path]) -> list[Track]:
    extension = f".{args.format or 'wav'}"
    subtypes = subtypes_for(extension, bits, args.bit is not None)
    preview = SUBTYPES[max(bits)] if args.preview else None
    results, note = make_outputs(Path(), "check", extension, bits, subtypes, preview)
    ensure_writable(results + ((note,) if note else ()))

    folder = Path(args.result)
    if folder.exists() and not folder.is_dir():
        raise UsageError(f"expected an output folder, got a file: {folder}")
    folder_key = key(folder)
    if is_inside(key(target), folder_key):
        raise UsageError("the output folder cannot be the input folder or one of its parents")
    reference_keys = {file_key(path) for path in references}
    paths = target.rglob("*") if args.recursive else target.iterdir()
    tracks = []
    for path in sorted(paths, key=lambda item: [part.casefold() for part in item.relative_to(target).parts]):
        relative = path.relative_to(target)
        if any(part.startswith(".") for part in relative.parts):
            continue
        if not (path.is_file() and path.suffix.lower() in TRACK_EXTENSIONS):
            continue
        if is_inside(key(path), folder_key) or file_key(path) in reference_keys:
            continue
        results, note = make_outputs(folder / relative.parent, relative.stem, extension, bits, subtypes, preview)
        tracks.append(Track(path, results, note))
    if not tracks:
        raise UsageError(f"no tracks found in {target}")
    return tracks


def plan(args: argparse.Namespace, bits: Sequence[int], references: Sequence[Path]) -> list[Track]:
    target = Path(args.target)
    if not target.exists():
        raise UsageError(f"the target does not exist: {target}")
    if target.is_dir():
        return plan_folder(args, bits, target, references)
    return [plan_file(args, bits, target)]


def reference_paths(args: argparse.Namespace) -> list[Path]:
    references = [Path(args.reference), *(Path(path) for path in args.more_references)]
    for path in references:
        if not path.is_file():
            raise UsageError(f"the reference is not a file: {path}")
    return references


def file_key(path: Path) -> str | tuple[int, int]:
    # Two hard links can have different real paths but share the same file ID
    try:
        info = path.stat()
    except FileNotFoundError:
        return key(path)
    return (info.st_dev, info.st_ino) if info.st_ino else key(path)


def check_paths(
    tracks: Sequence[Track],
    references: Sequence[Path],
    log_path: Path | None,
    extra: Sequence[tuple[Path, str]] = (),
) -> None:
    sources = {file_key(path) for path in references} | {file_key(track.target) for track in tracks}
    claimed: dict[str | tuple[int, int], str] = {}

    def claim(path: Path, what: str) -> None:
        if path.is_dir():
            raise UsageError(f"{what} is a folder: {path}")
        path_key = file_key(path)
        if path_key in sources:
            raise UsageError(f"{what} would overwrite a source: {path}")
        if path_key in claimed:
            raise UsageError(f"two files would be written to the same place: {claimed[path_key]} and {path}")
        claimed[path_key] = str(path)

    for track in tracks:
        for output in track.outputs:
            claim(output.path, f"the result of {track.target}")
    for path, what in extra:
        claim(path, what)
    if log_path is not None:
        claim(log_path, "the log")


def state_of(track: Track, force: bool) -> str:
    existing = sum(output.path.exists() for output in track.outputs)
    if not existing or force:
        return "run"
    # An interrupted run may have left an incomplete set of results
    return "skip" if existing == len(track.outputs) else "conflict"


def publish(temporary: Path, destination: Path, *, force: bool) -> None:
    if force:
        os.replace(temporary, destination)
    elif os.name == "nt":
        # On Windows rename fails if the destination appeared while we were processing
        os.rename(temporary, destination)
    else:
        # POSIX rename would overwrite a concurrent writer
        os.link(temporary, destination)


@contextmanager
def temporary_output(path: Path, *, force: bool) -> Generator[Path, None, None]:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent, prefix=".matchering-") as directory:
        temporary = Path(directory) / path.name
        yield temporary
        publish(temporary, path, force=force)
