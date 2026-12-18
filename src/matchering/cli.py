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

from __future__ import annotations

import argparse
import io
import json
import logging
import math
import os
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal, TextIO

import soundfile as sf

from . import Config, ConfigError, Profile, Result, __version__, analyze, check, load, log, process
from .checker import check_equality
from .defaults import FFT_SIZE_BY_RATE
from .log.codes import Code
from .log.exceptions import ModuleError
from .profile import PROFILE_EXTENSION
from .saver import DITHER_BITS

if TYPE_CHECKING:
    from collections.abc import Generator, Sequence

    from rich.console import Console
    from rich.progress import Progress, TaskID

    from .report import Report

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_USAGE = 2
EXIT_INTERRUPTED = 130

# Each status 2003-2009 starts a stage, 2010 completes the last one
STAGES = (
    Code.INFO_LOADING,
    Code.INFO_MATCHING_LEVELS,
    Code.INFO_MATCHING_FREQS,
    Code.INFO_CORRECTING_LEVELS,
    Code.INFO_FINALIZING,
    Code.INFO_EXPORTING,
    Code.INFO_MAKING_PREVIEWS,
)
TARGET_ERRORS = {
    Code.ERROR_TARGET_LOADING,
    Code.ERROR_TARGET_LENGTH_IS_EXCEEDED,
    Code.ERROR_TARGET_LENGTH_IS_TOO_SMALL,
    Code.ERROR_TARGET_NUM_OF_CHANNELS_IS_EXCEEDED,
    Code.ERROR_TARGET_EQUALS_REFERENCE,
    Code.ERROR_TARGET_HAS_NO_SIGNAL,
}
REFERENCE_ERRORS = {
    Code.ERROR_REFERENCE_LOADING,
    Code.ERROR_REFERENCE_LENGTH_LENGTH_IS_EXCEEDED,
    Code.ERROR_REFERENCE_LENGTH_LENGTH_TOO_SMALL,
    Code.ERROR_REFERENCE_NUM_OF_CHANNELS_IS_EXCEEDED,
    Code.ERROR_REFERENCE_HAS_NO_SIGNAL,
    Code.ERROR_REFERENCE_PROFILE_IS_DAMAGED,
    Code.ERROR_REFERENCE_PROFILE_DOES_NOT_MATCH,
}
LENGTH_ERRORS = {Code.ERROR_TARGET_LENGTH_IS_EXCEEDED, Code.ERROR_REFERENCE_LENGTH_LENGTH_IS_EXCEEDED}
LOADING_ERRORS = {Code.ERROR_TARGET_LOADING, Code.ERROR_REFERENCE_LOADING}
REPORT_FORMAT_VERSION = 1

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
LIVE_WIDTH = 70
STAR = "Liked the result? Star it: https://github.com/sergree/matchering"
FFMPEG_HINT = "Matchering could not find FFmpeg. Install it and add it to PATH to decode this file. https://www.ffmpeg.org/download.html"
# Keep the CLI and the library's automatic FFT sizes in sync
SAMPLE_RATES = tuple(FFT_SIZE_BY_RATE)
MP3_SAMPLE_RATES = (32000, 44100, 48000)
DITHER_NOTE = "Dither applies only to 16-bit and 24-bit PCM. Skipping it for this output."


class UsageError(Exception):
    pass


def sample_rate(text: str) -> int | Literal["auto"]:
    if text == "auto":
        return "auto"
    if text.isdigit() and int(text) in SAMPLE_RATES:
        return int(text)
    raise argparse.ArgumentTypeError("must be auto or one of " + ", ".join(str(rate) for rate in SAMPLE_RATES))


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


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="matchering",
        description="Master a track or a folder of tracks using a reference.",
        epilog="examples:\n"
        "  matchering song.wav reference.wav master.wav\n"
        "  matchering mixes/ reference.wav masters/ --recursive -b 16 -b 24 --preview\n"
        "  matchering profile a.wav b.wav -o mix.mgprofile --weights-levels 70,30\n"
        "  matchering song.wav mix.mgprofile master.wav --eq-strength 0.7 --report report.json\n"
        "  matchering song.wav reference.wav master.wav --sample-rate auto --dither",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("target", help="the track to master, or a folder of tracks")
    parser.add_argument("reference", help="the track or profile whose sound you want to match")
    parser.add_argument("result", help="output file for one track, or output folder for a batch")
    parser.add_argument(
        "--reference",
        dest="more_references",
        metavar="FILE",
        action="append",
        default=[],
        help="add a reference track or profile. Repeat for each additional reference",
    )
    parser.add_argument(
        "--weights-levels",
        metavar="70,30",
        help="level matching weights in reference order (default: equal weights)",
    )
    parser.add_argument(
        "--weights-frequencies",
        metavar="40,60",
        help="EQ weights in reference order (default: equal weights)",
    )
    parser.add_argument(
        "--eq-strength",
        type=float,
        metavar="STRENGTH",
        help="set the EQ strength from 0 (off) to 1 (full strength, the default)",
    )
    parser.add_argument(
        "--sample-rate",
        type=sample_rate,
        metavar="N|auto",
        help="set the output sample rate in Hz or use auto to match each target (default: 44100)",
    )
    parser.add_argument(
        "--report",
        metavar="FILE",
        help="write one JSON report for the entire run and measure loudness and true peak",
    )
    parser.add_argument(
        "-b",
        "--bit",
        type=int,
        choices=(16, 24, 32),
        action="append",
        help="output bit depth (default: 16). Use 32 for float. Repeat to export multiple bit depths",
    )
    parser.add_argument(
        "--dither",
        action=argparse.BooleanOptionalAction,
        default=False,
        help="apply TPDF dither to 16-bit and 24-bit PCM output (default: %(default)s)",
    )
    parser.add_argument("--log", metavar="FILE", help="append the full log to FILE")
    parser.add_argument(
        "--no-limiter",
        dest="no_limiter",
        action="store_true",
        help="skip the final limiter",
    )
    # Keep the old spellings for scripts that use mg_cli.py
    parser.add_argument("--no_limiter", dest="no_limiter", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument(
        "--dont-normalize",
        dest="dont_normalize",
        action="store_true",
        help="skip normalization with --no-limiter. Integer output may clip",
    )
    parser.add_argument("--dont_normalize", dest="dont_normalize", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--preview", action="store_true", help="save a WAV preview of up to 30 seconds")
    parser.add_argument(
        "--recursive",
        action="store_true",
        help="include subfolders and preserve the folder structure",
    )
    parser.add_argument(
        "--format",
        choices=FOLDER_FORMATS,
        help="output format for a batch (default: wav)",
    )
    parser.add_argument("--force", action="store_true", help="overwrite existing results")
    parser.add_argument("-q", "--quiet", action="store_true", help="show errors only")
    parser.add_argument("-v", "--verbose", action="store_true", help="show the full log and tracebacks")
    parser.add_argument("--no-color", action="store_true", help="disable color")
    parser.add_argument("--version", action="version", version=f"matchering {__version__}")
    return parser


def build_profile_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="matchering profile",
        description="Create a reusable profile from one or more reference tracks.",
        epilog="example:\n  matchering profile a.wav b.wav -o mix.mgprofile --weights-levels 70,30",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("reference", nargs="+", help="one or more reference tracks")
    parser.add_argument("-o", "--output", required=True, metavar="FILE", help="output file ending in .mgprofile")
    parser.add_argument(
        "--weights-levels", metavar="70,30", help="level matching weights in reference order (default: equal weights)"
    )
    parser.add_argument(
        "--weights-frequencies", metavar="40,60", help="EQ weights in reference order (default: equal weights)"
    )
    parser.add_argument(
        "--sample-rate",
        type=int,
        choices=SAMPLE_RATES,
        metavar="N",
        help="set the sample rate for the profile in Hz (default: 44100)",
    )
    parser.add_argument("--log", metavar="FILE", help="append the full log to FILE")
    parser.add_argument("-q", "--quiet", action="store_true", help="show errors only")
    parser.add_argument("-v", "--verbose", action="store_true", help="show the full log and tracebacks")
    parser.add_argument("--no-color", action="store_true", help="disable color")
    parser.add_argument("--force", action="store_true", help="overwrite an existing profile")
    return parser


def parse_weights(text: str | None, option: str) -> list[float] | None:
    if text is None:
        return None
    try:
        weights = [float(part) for part in text.split(",")]
    except ValueError:
        raise UsageError(f"{option} needs numbers separated by commas, for example 70,30") from None
    if not all(math.isfinite(value) for value in weights):
        raise UsageError(f"{option} needs finite numbers")
    return weights


def config_of(args: argparse.Namespace, sample_rate: int | None = None) -> Config:
    settings: dict[str, Any] = {}
    if sample_rate is not None:
        settings.update(internal_sample_rate=sample_rate, fft_size="auto")
    if args.eq_strength is not None:
        settings["eq_strength"] = args.eq_strength
    try:
        return Config(**settings)
    except ConfigError:
        raise UsageError("--eq-strength must be between 0 and 1") from None


def output_extension(args: argparse.Namespace) -> str:
    """The extension of every result, in lower case and with the dot."""
    if Path(args.target).is_dir():
        return f".{args.format or 'wav'}"
    return Path(args.result).suffix.lower()


def probe_sample_rate(path: Path) -> int | None:
    """Read the sample rate with SoundFile or, if needed, FFmpeg."""
    try:
        return sf.info(path).samplerate
    except (RuntimeError, OSError, ValueError):
        pass
    # One frame is enough, and the loader picks the audio stream the same way
    try:
        done = subprocess.run(
            ["ffmpeg", "-nostdin", "-v", "error", "-i", os.fspath(path), "-frames:a", "1", "-f", "wav", "pipe:1"],
            capture_output=True,
            check=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    try:
        return sf.info(io.BytesIO(done.stdout)).samplerate
    except (RuntimeError, ValueError):
        return None


def track_rate(track: Track, requested: int | Literal["auto"]) -> int:
    """Resolve and validate the output sample rate for one track."""
    rate = requested
    if rate == "auto":
        rate = probe_sample_rate(track.target)
        if rate is None:
            message = f"could not read the sample rate of {track.target}."
            if shutil.which("ffmpeg") is None:
                message += f" {FFMPEG_HINT}"
            raise UsageError(message)
        if rate not in SAMPLE_RATES:
            raise UsageError(
                f"{track.target} is at {rate} Hz. Pass --sample-rate to choose one of "
                + ", ".join(str(item) for item in SAMPLE_RATES)
            )
    if track.results[0].path.suffix.lower() == ".mp3" and rate not in MP3_SAMPLE_RATES:
        raise UsageError(f"MP3 does not support {rate} Hz. Use 32000, 44100 or 48000 Hz with --sample-rate")
    return rate


def is_profile(path: Path) -> bool:
    return path.suffix.lower() == PROFILE_EXTENSION


def prepared_frames(path: Path, sample_rate: int) -> int | None:
    try:
        info = sf.info(path)
    except (RuntimeError, OSError, ValueError):
        # FFmpeg can decode tracks that libsndfile cannot inspect
        return None
    # Match the output length of the resampler used by check()
    return info.frames * sample_rate // info.samplerate


@dataclass
class Analysis:
    """Cached reference analysis for one sample rate and FFT size."""

    profiles: list[Profile] | None = None
    frames: dict[int, int | None] = field(default_factory=dict)
    error: dict[str, Any] | None = None


class References:
    """Tracks and profiles in command-line order."""

    def __init__(self, paths: Sequence[Path], args: argparse.Namespace) -> None:
        self.paths = list(paths)
        self.weights_levels = parse_weights(args.weights_levels, "--weights-levels")
        self.weights_frequencies = parse_weights(args.weights_frequencies, "--weights-frequencies")
        # Cache failed analyses too
        self.analyses: dict[tuple[int, int], Analysis] = {}

    def analyze(self, config: Config) -> Analysis:
        """Prepare the references for the first track that uses these settings."""
        entry = Analysis()
        profiles = []
        for index, path in enumerate(self.paths):
            if is_profile(path):
                profiles.append(Profile.load(path))
                continue
            profiles.append(analyze(path, config))
            entry.frames[index] = prepared_frames(path, config.internal_sample_rate)
        entry.profiles = profiles
        self.analyses[(config.internal_sample_rate, config.fft_size)] = entry
        return entry

    def for_track(self, target: Path, temp_folder: str, config: Config) -> list[Profile | Path]:
        entry = self.analyses.get((config.internal_sample_rate, config.fft_size))
        if entry is None or entry.profiles is None:
            return list(self.paths)
        if config.allow_equality or not entry.frames:
            return list(entry.profiles)

        frames = prepared_frames(target, config.internal_sample_rate)
        checked_target = None
        for index, count in entry.frames.items():
            if count is not None and frames is not None and count != frames:
                continue
            # The cache holds spectra only. Compare the prepared samples when lengths may match.
            if checked_target is None:
                checked_target, _ = check(*load(target, "target", temp_folder), config, "target")
            reference, _ = check(*load(self.paths[index], "reference", temp_folder), config, "reference")
            check_equality(checked_target, reference)
            del reference
        return list(entry.profiles)

    def analyze_for(self, config: Config, folder: bool, ui: Interface) -> dict[str, Any] | None:
        """Prepare the references for a batch and return any analysis error."""
        if not folder:
            return None
        key = (config.internal_sample_rate, config.fft_size)
        if key in self.analyses:
            return self.analyses[key].error
        # The analysis of the references is not a stage of any track: log it, do not show it
        log(
            info_handler=lambda text: ui.record(logging.INFO, split_code(text)[1]),
            warning_handler=ui.warning,
            debug_handler=ui.debug,
            show_codes=True,
        )
        try:
            self.analyze(config)
        except ModuleError as error:
            ui.failure(describe(error, None, self.paths, ui.ffmpeg_missing))
            code, text = split_code(str(error))
            self.analyses[key] = Analysis(error={"code": code, "message": text})
        finally:
            log(info_handler=ui.info, warning_handler=ui.warning, debug_handler=ui.debug, show_codes=True)
        return self.analyses[key].error


def profile_hint(references: Sequence[Path], config: Config, track: Track) -> str | None:
    """Suggest settings that the CLI can actually use."""
    paths = [path for path in references if is_profile(path)]
    for path in paths:
        try:
            profile = Profile.load(path)
        except ModuleError:
            return None
        rate = profile.internal_sample_rate
        if rate == config.internal_sample_rate and profile.fft_size == config.fft_size:
            continue
        hint = f"Profile {path} uses {rate} Hz and an FFT size of {profile.fft_size}. "
        # Changing the rate can only fix a mismatch if the FFT size and output format also match
        mp3 = track.results[0].path.suffix.lower() == ".mp3"
        if len(paths) == 1 and FFT_SIZE_BY_RATE.get(rate) == profile.fft_size and (not mp3 or rate in MP3_SAMPLE_RATES):
            hint += f"Use --sample-rate {rate} or recreate the profile"
        else:
            hint += "Recreate the profile"
        return (
            hint + f" from the original audio with matchering profile ... --sample-rate {config.internal_sample_rate}"
        )
    return None


def split_code(message: str) -> tuple[int, str]:
    code, separator, text = message.partition(": ")
    return (int(code), text) if separator and code.isdigit() else (0, message)


def key(path: Path) -> str:
    # Real paths follow links, normcase follows the rules of the operating system
    return os.path.normcase(os.path.realpath(path))


def is_inside(path: str, folder: str) -> bool:
    return Path(path).is_relative_to(folder)


def clock(seconds: float) -> str:
    minutes, rest = divmod(int(seconds), 60)
    return f"{minutes}:{rest:02d}"


def make_outputs(
    folder: Path, stem: str, extension: str, bits: Sequence[int], subtypes: Sequence[str], preview: str | None
) -> tuple[tuple[Output, ...], Output | None]:
    # Keep the requested name unless we need to distinguish multiple bit depths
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
    # Result knows what this libsndfile build can save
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
        # The references and everything already in the results folder are not tracks to master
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
    # Nothing may be written over a source, over the log or over another output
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
        # POSIX rename would overwrite an existing file. Link the finished file instead.
        os.link(temporary, destination)


@contextmanager
def temporary_output(path: Path, *, force: bool) -> Generator[Path, None, None]:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent, prefix=".matchering-") as directory:
        temporary = Path(directory) / path.name
        yield temporary
        publish(temporary, path, force=force)


def master(
    track: Track,
    references: References,
    config: Config,
    args: argparse.Namespace,
    *,
    measure: bool,
) -> Report:
    # Each run owns a private directory on the same filesystem as its outputs
    folder = track.results[0].path.parent
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder, prefix=".matchering-") as directory:
        temporaries = {output: Path(directory) / output.path.name for output in track.outputs}
        report = process(
            target=track.target,
            reference=references.for_track(track.target, directory, config),
            results=[
                Result(
                    temporaries[output],
                    output.subtype,
                    not args.no_limiter,
                    not args.dont_normalize,
                    dither=args.dither,
                )
                for output in track.results
            ],
            config=config,
            preview_result=Result(temporaries[track.preview], track.preview.subtype, dither=False)
            if track.preview
            else None,
            reference_weights_levels=references.weights_levels,
            reference_weights_frequencies=references.weights_frequencies,
            measure_loudness=measure,
        )
        for output, temporary in temporaries.items():
            publish(temporary, output.path, force=args.force)
        return report


def final_report(report: Report, track: Track) -> dict[str, Any]:
    """The report with the names of the published files instead of the private temporary ones."""
    data = report.to_dict()
    names = {output.path.name: str(output.path) for output in track.outputs}
    for item in data["results"]:
        item["file"] = names.get(Path(item["file"]).name, item["file"])
    return data


def describe(
    error: ModuleError,
    track: Track | None,
    references: Sequence[Path],
    ffmpeg_missing: bool,
    config: Config | None = None,
) -> list[str]:
    code, text = split_code(str(error))
    line = f"error {code}: {text}"
    # With several references the library does not say which one failed
    where = ", ".join(str(path) for path in references)
    path = track.target if code in TARGET_ERRORS and track is not None else where
    lines = [f"{line}: {path}" if code in TARGET_ERRORS or code in REFERENCE_ERRORS else line]
    if code in LENGTH_ERRORS:
        limit = Config().max_length
        lines.append(f"the limit is {limit / 60:g} minutes" if limit >= 60 else f"the limit is {limit:g} seconds")
    if code == Code.ERROR_REFERENCE_PROFILE_DOES_NOT_MATCH and config is not None and track is not None:
        hint = profile_hint(references, config, track)
        if hint is not None:
            lines.append(hint)
    if code in LOADING_ERRORS and ffmpeg_missing:
        lines.append(FFMPEG_HINT)
    return lines


def unexpected(error: Exception, track: Track, verbose: bool) -> list[str]:
    if not verbose and isinstance(error, FileExistsError) and error.filename2:
        return [f"error: {error.filename2} already exists. Matchering left it untouched."]
    lines = [f"error: {track.target}: {type(error).__name__}: {error}"]
    if verbose:
        lines += traceback.format_exception(error)
    else:
        lines.append("run with --verbose to see the traceback")
    return lines


def duration(path: Path) -> tuple[str, int]:
    """The playing time of a file and its sample rate."""
    info = sf.info(path)
    return clock(info.frames / info.samplerate), info.samplerate


def describe_output(track: Track) -> str:
    first = track.results[0]
    detail, sample_rate = duration(first.path)
    if sample_rate != 44100:
        detail = f"{detail}, {sample_rate} Hz"
    if len(track.results) == 1 and first.subtype in SUBTYPES.values():
        depth = next(bit for bit, subtype in SUBTYPES.items() if subtype == first.subtype)
        bits = "32-bit float" if depth == 32 else f"{depth}-bit"
        detail = f"{detail}, {bits} {first.path.suffix[1:].upper()}"
    return detail


def loudness_text(report: Report | None) -> str:
    """All bit depths of a track share the same measurements before export."""
    if report is None or report.target is None or not report.results:
        return ""
    before, after = report.target, report.results[0].loudness
    if after is None:
        return ""
    parts = []
    if before.integrated_lufs is not None and after.integrated_lufs is not None:
        parts.append(f"{before.integrated_lufs:.1f} -> {after.integrated_lufs:.1f} LUFS")
    if before.true_peak_db is not None and after.true_peak_db is not None:
        parts.append(f"true peak {before.true_peak_db:.1f} -> {after.true_peak_db:.1f} dBTP")
    return ", ".join(parts)


def elapsed_text(seconds: float) -> str:
    hours, rest = divmod(int(seconds), 3600)
    minutes, rest = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{rest:02d}" if hours else f"{minutes:02d}:{rest:02d}"


def live_progress(console: Console) -> Progress:
    from rich.progress import BarColumn, Progress, ProgressColumn, Task, TextColumn
    from rich.text import Text

    class ElapsedColumn(ProgressColumn):
        # 00:04 is shorter than the 0:00:04 of TimeElapsedColumn
        def render(self, task: Task) -> Text:
            return Text(elapsed_text(task.elapsed or 0), style="progress.elapsed")

    return Progress(
        TextColumn("[bold]{task.fields[track]}"),
        TextColumn("[bold]{task.fields[stage]}"),
        BarColumn(bar_width=None),
        TextColumn("{task.description}"),
        ElapsedColumn(),
        console=console,
        transient=True,
    )


class Interface:
    def __init__(self, args: argparse.Namespace, stream: TextIO, live: bool) -> None:
        self.stream = stream
        self.live = live
        self.quiet = args.quiet
        self.verbose = args.verbose
        self.stages = len(STAGES) - (0 if args.preview else 1)
        self.console: Console | None = None
        self.progress: Progress | None = None
        self.task: TaskID | None = None
        self.running = False
        self.started = 0.0
        self.decode_attempted = False
        self.ffmpeg_missing = False
        self.warnings: list[int] = []
        self.logger: logging.Logger | None = None
        if live and not args.quiet:
            from rich.console import Console

            self.console = Console(
                file=stream,
                force_terminal=True,
                no_color=args.no_color or bool(os.environ.get("NO_COLOR")),
                highlight=False,
                markup=False,
            )
            # The stage line needs room for the track, the stage, the bar, the name and the time
            if not self.console.is_dumb_terminal and self.console.width >= LIVE_WIDTH:
                self.progress = live_progress(self.console)
            else:
                self.console = None

    def print(self, text: str = "", style: str = "") -> None:
        if self.console is not None:
            # Let the terminal wrap long paths
            self.console.print(text, style=style, soft_wrap=True)
        else:
            print(text, file=self.stream)

    def report(self, text: str, style: str = "") -> None:
        if not self.quiet:
            self.print(text, style)

    def open_log(self, path: str | None) -> None:
        if path is None:
            return
        handler = logging.FileHandler(path, encoding="utf-8")
        self.logger = logging.getLogger("matchering.cli")
        self.logger.setLevel(logging.DEBUG)
        self.logger.propagate = False
        handler.setFormatter(logging.Formatter("{asctime}: {levelname:>7}: {message}", style="{"))
        self.logger.addHandler(handler)

    def close_log(self) -> None:
        if self.logger is not None:
            for handler in self.logger.handlers[:]:
                self.logger.removeHandler(handler)
                handler.close()
            self.logger = None

    def record(self, level: int, text: str) -> None:
        if self.logger is not None:
            self.logger.log(level, text)

    def info(self, message: str) -> None:
        code, text = split_code(message)
        if code == Code.INFO_COMPLETED:
            if self.progress is not None and self.task is not None:
                self.progress.update(self.task, completed=self.stages)
            self.stop()
        elif code in STAGES:
            self.stage(STAGES.index(code) + 1, text)
        else:
            self.report(text, "dim")
        self.record(logging.INFO, text)

    def warning(self, message: str) -> None:
        code, text = split_code(message)
        if code:
            # A same-length reference may require a second decode of this track
            if code in self.warnings:
                return
            self.warnings.append(code)
        self.record(logging.WARNING, text)
        self.report(f"warning: {text}", "yellow")

    def debug(self, message: object) -> None:
        text = str(message)
        # Only suggest installing FFmpeg if the decoder tried to run it and could not find it
        if text.startswith("Trying to load '"):
            self.decode_attempted = True
        if self.decode_attempted and text.startswith("ffmpeg is not found in the system!"):
            self.ffmpeg_missing = True
        self.record(logging.DEBUG, text)
        if self.verbose:
            self.report(text, "dim")

    def begin(self, track: Track, index: int, total: int) -> None:
        self.started = time.monotonic()
        self.decode_attempted = False
        self.ffmpeg_missing = False
        self.warnings = []
        if self.progress is not None:
            position = f"Track {index}/{total}" if total > 1 else ""
            self.task = self.progress.add_task("", total=self.stages, completed=0, track=position, stage="")
            self.progress.start()
            self.running = True
        elif total > 1:
            self.report(f"[{index}/{total}] {track.target}")

    def stage(self, number: int, text: str) -> None:
        if self.progress is not None:
            assert self.task is not None
            self.progress.update(
                self.task, completed=number - 1, description=text, stage=f"Stage {number}/{self.stages}"
            )
        else:
            self.report(text)

    def stop(self) -> None:
        # A transient progress line leaves the screen when it stops
        if self.running and self.progress is not None and self.task is not None:
            self.progress.stop()
            self.progress.remove_task(self.task)
            self.running = False
            self.task = None

    def done(self, track: Track, report: Report | None = None, loudness: bool = False) -> None:
        self.stop()
        if self.quiet:
            return
        seconds = time.monotonic() - self.started
        names = ", ".join(str(output.path) for output in track.outputs)
        try:
            detail = f" ({describe_output(track)})"
        except (OSError, RuntimeError, ValueError, TypeError) as error:
            # A missing duration must not stop the rest of the batch
            self.record(logging.WARNING, str(error))
            detail = ""
        measured = loudness_text(report) if loudness else ""
        if measured:
            # The masters were measured before quantization, so it is not a property of one bit depth
            detail = f"{detail[:-1]}, {measured})" if detail else f" ({measured})"
        self.report(f"done in {seconds:.1f} s: {names}{detail}", "green")

    def failure(self, lines: Sequence[str]) -> None:
        self.stop()
        self.record(logging.ERROR, lines[0])
        for line in lines:
            self.print(line, "red")


def report_document(args: argparse.Namespace, config: Config, references: References, tracks: list[dict]) -> dict:
    extension = output_extension(args)
    return {
        "format_version": REPORT_FORMAT_VERSION,
        "matchering_version": __version__,
        "settings": {
            "eq_strength": config.eq_strength,
            "limiter": not args.no_limiter,
            "normalize": args.no_limiter and not args.dont_normalize,
            "bit_depths": [] if extension in CODECS else sorted(set(args.bit or [16])),
            "preview": bool(args.preview),
            # Each track records its actual sample rate separately
            "internal_sample_rate": "auto" if args.sample_rate == "auto" else config.internal_sample_rate,
            "dither": args.dither,
        },
        "references": [str(path) for path in references.paths],
        "weights": {"levels": references.weights_levels, "frequencies": references.weights_frequencies},
        "tracks": tracks,
    }


def write_report(path: Path, document: dict) -> None:
    with open(path, "w", encoding="utf-8", newline="\n") as stream:
        json.dump(document, stream, indent=2, allow_nan=False)
        stream.write("\n")


def run(
    tracks: Sequence[Track],
    references: References,
    args: argparse.Namespace,
    ui: Interface,
    *,
    folder: bool,
    config: Config,
) -> int:
    mastered = skipped = failed = 0
    started = time.monotonic()
    measure = args.report is not None
    entries: list[dict[str, Any]] = []
    interrupted = False
    try:
        for index, track in enumerate(tracks, 1):
            # The report of one track: its measurements only when it was mastered
            entry: dict[str, Any] = {
                "target": str(track.target),
                "outputs": [str(output.path) for output in track.outputs],
                "warnings": [],
            }
            state = state_of(track, args.force) if folder else "run"
            if state == "skip":
                skipped += 1
                ui.report(f"skipped {track.target}: all outputs already exist")
                if measure:
                    entries.append({**entry, "status": "skipped"})
                continue
            if state == "conflict":
                failed += 1
                message = f"some outputs for {track.target} already exist. Use --force to replace them"
                ui.failure([f"error: {message}"])
                if measure:
                    entries.append({**entry, "status": "error", "error": {"code": None, "message": message}})
                continue
            settings = config
            if folder and args.sample_rate == "auto":
                # Probe only tracks that still need mastering
                try:
                    settings = config_of(args, track_rate(track, "auto"))
                except UsageError as error:
                    failed += 1
                    ui.failure([f"error: {error}"])
                    if measure:
                        entries.append({**entry, "status": "error", "error": {"code": None, "message": str(error)}})
                    continue
            if measure:
                entry.update(sample_rate=settings.internal_sample_rate, fft_size=settings.fft_size)
            reference_error = references.analyze_for(settings, folder, ui)
            if reference_error is not None:
                failed += 1
                if measure:
                    entries.append({**entry, "status": "error", "error": reference_error})
                continue
            try:
                ui.begin(track, index, len(tracks))
                report = master(track, references, settings, args, measure=measure)
            except ModuleError as error:
                failed += 1
                lines = describe(error, track, references.paths, ui.ffmpeg_missing, settings)
                if args.verbose:
                    lines.extend(traceback.format_exception(error))
                ui.failure(lines)
                code, text = split_code(str(error))
                entry.update(status="error", error={"code": code, "message": text})
            except Exception as error:
                failed += 1
                ui.failure(unexpected(error, track, args.verbose))
                entry.update(status="error", error={"code": None, "message": f"{type(error).__name__}: {error}"})
            else:
                mastered += 1
                ui.done(track, report if measure else None, loudness=measure)
                if measure:
                    entry.update(status="ok", report=final_report(report, track))
            if measure:
                entry["warnings"] = ui.warnings
                entries.append(entry)
    except KeyboardInterrupt:
        interrupted = True
        ui.failure(["error: interrupted"])
    if measure:
        try:
            with temporary_output(Path(args.report), force=args.force) as temporary:
                write_report(temporary, report_document(args, config, references, entries))
        except (OSError, ValueError) as error:
            ui.failure([f"error: could not write {args.report}: {error}"])
            return EXIT_INTERRUPTED if interrupted else EXIT_ERROR
        except KeyboardInterrupt:
            ui.failure(["error: interrupted"])
            return EXIT_INTERRUPTED
    if interrupted:
        return EXIT_INTERRUPTED
    if folder:
        seconds = time.monotonic() - started
        parts = [f"{mastered} mastered"]
        parts += [f"{count} {word}" for count, word in ((skipped, "skipped"), (failed, "failed")) if count]
        took = f"{seconds:.1f} s" if seconds < 60 else clock(seconds)
        noun = "track" if len(tracks) == 1 else "tracks"
        ui.report(f"{len(tracks)} {noun}: {', '.join(parts)} in {took}")
    # Ask for a star once per successful interactive run
    if mastered and not failed and ui.live:
        ui.report(STAR)
    return EXIT_ERROR if failed else EXIT_OK


def profile_command(argv: Sequence[str], stream: TextIO, live: bool) -> int:
    args = build_profile_parser().parse_args(argv)
    args.preview = False
    ui = Interface(args, stream, live)
    references = [Path(item) for item in args.reference]
    output = Path(args.output)
    try:
        for path in references:
            if not path.is_file():
                raise UsageError(f"the reference is not a file: {path}")
        if not is_profile(output):
            raise UsageError(f"{output} must end with {PROFILE_EXTENSION}")
        if output.is_dir():
            raise UsageError(f"{output} is a folder. Name the profile file")
        if args.log == "":
            raise UsageError("--log needs a file name")
        check_paths([], references, Path(args.log) if args.log else None, extra=[(output, "the profile")])
        if output.exists() and not args.force:
            raise UsageError(f"{output} already exists. Use --force to overwrite it")
        ui.open_log(args.log)
    except (UsageError, OSError) as error:
        ui.print(f"error: {error}", "red")
        return EXIT_USAGE
    ui.record(logging.DEBUG, f"matchering {__version__}")
    try:
        log(info_handler=ui.info, warning_handler=ui.warning, debug_handler=ui.debug, show_codes=True)
        ui.begin(Track(references[0], ()), 1, 1)
        try:
            profile = analyze(
                references,
                Config(internal_sample_rate=args.sample_rate, fft_size="auto") if args.sample_rate else None,
                reference_weights_levels=parse_weights(args.weights_levels, "--weights-levels"),
                reference_weights_frequencies=parse_weights(args.weights_frequencies, "--weights-frequencies"),
            )
            with temporary_output(output, force=args.force) as temporary:
                profile.save(temporary)
        except KeyboardInterrupt:
            ui.failure(["error: interrupted"])
            return EXIT_INTERRUPTED
        except (OSError, ValueError) as error:
            ui.failure([f"error: could not create {output}: {error}"])
            return EXIT_ERROR
        except UsageError as error:
            ui.failure([f"error: {error}"])
            return EXIT_USAGE
        except ModuleError as error:
            ui.failure(describe(error, None, references, ui.ffmpeg_missing))
            return EXIT_ERROR
        ui.stop()
        if not ui.quiet:
            seconds = time.monotonic() - ui.started
            noun = "reference" if len(profile.analyses) == 1 else "references"
            ui.report(f"saved {output} ({len(profile.analyses)} {noun}) in {seconds:.1f} s", "green")
        return EXIT_OK
    finally:
        log()
        ui.close_log()


def main(argv: Sequence[str] | None = None, stream: TextIO | None = None, live: bool | None = None) -> int:
    argv = list(sys.argv[1:]) if argv is None else list(argv)
    if argv and argv[0] == "profile":
        stream = sys.stderr if stream is None else stream
        return profile_command(argv[1:], stream, stream.isatty() if live is None else live)
    args = build_parser().parse_args(argv)
    bits = sorted(set(args.bit or [16]))
    stream = sys.stderr if stream is None else stream
    ui = Interface(args, stream, stream.isatty() if live is None else live)
    folder = Path(args.target).is_dir()
    try:
        paths = reference_paths(args)
        tracks = plan(args, bits, paths)
        # Validate shared options even if every track in an automatic batch will be skipped
        if args.sample_rate is None or (folder and args.sample_rate == "auto"):
            config = config_of(args)
        else:
            config = config_of(args, track_rate(tracks[0], args.sample_rate))
        if args.log == "":
            raise UsageError("--log needs a file name")
        if args.report == "":
            raise UsageError("--report needs a file name")
        references = References(paths, args)
        report = Path(args.report) if args.report else None
        check_paths(tracks, paths, Path(args.log) if args.log else None, [(report, "the report")] if report else [])
        # In a folder existing results are skipped one track at a time
        if report is not None and report.exists() and not args.force:
            raise UsageError(f"{report} already exists. Use --force to overwrite it")
        if not folder and not args.force:
            for output in tracks[0].outputs:
                if output.path.exists():
                    raise UsageError(f"{output.path} already exists. Use --force to overwrite it")
        ui.open_log(args.log)
    except (UsageError, OSError) as error:
        ui.print(f"error: {error}", "red")
        return EXIT_USAGE
    if args.dither and not any(output.subtype in DITHER_BITS for output in tracks[0].results):
        ui.report(DITHER_NOTE)
    ui.record(logging.DEBUG, f"matchering {__version__}")
    try:
        log(info_handler=ui.info, warning_handler=ui.warning, debug_handler=ui.debug, show_codes=True)
        return run(tracks, references, args, ui, folder=folder, config=config)
    finally:
        log()
        ui.close_log()
