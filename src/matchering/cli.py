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
import logging
import os
import sys
import tempfile
import time
import traceback
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, TextIO

import soundfile as sf

from . import Config, Result, __version__, log, process
from .log.codes import Code
from .log.exceptions import ModuleError

if TYPE_CHECKING:
    from collections.abc import Sequence

    from rich.console import Console
    from rich.progress import Progress, TaskID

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
}
LENGTH_ERRORS = {Code.ERROR_TARGET_LENGTH_IS_EXCEEDED, Code.ERROR_REFERENCE_LENGTH_LENGTH_IS_EXCEEDED}
LOADING_ERRORS = {Code.ERROR_TARGET_LOADING, Code.ERROR_REFERENCE_LOADING}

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


class UsageError(Exception):
    pass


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
        "  matchering mixes/ reference.wav masters/ --recursive -b 16 -b 24 --preview",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("target", help="the track to master, or a folder of tracks")
    parser.add_argument("reference", help="the track whose sound you want to match")
    parser.add_argument("result", help="output file for one track, or output folder for a batch")
    parser.add_argument(
        "-b",
        "--bit",
        type=int,
        choices=(16, 24, 32),
        action="append",
        help="output bit depth (default: 16). Use 32 for float. Repeat to export multiple bit depths",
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


def length(path: Path) -> str:
    info = sf.info(path)
    return clock(info.frames / info.samplerate)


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


def plan_folder(args: argparse.Namespace, bits: Sequence[int], target: Path, reference: Path) -> list[Track]:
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
    reference_key = file_key(reference)
    paths = target.rglob("*") if args.recursive else target.iterdir()
    tracks = []
    for path in sorted(paths, key=lambda item: [part.casefold() for part in item.relative_to(target).parts]):
        relative = path.relative_to(target)
        if any(part.startswith(".") for part in relative.parts):
            continue
        if not (path.is_file() and path.suffix.lower() in TRACK_EXTENSIONS):
            continue
        # The reference and everything already in the results folder are not tracks to master
        if is_inside(key(path), folder_key) or file_key(path) == reference_key:
            continue
        results, note = make_outputs(folder / relative.parent, relative.stem, extension, bits, subtypes, preview)
        tracks.append(Track(path, results, note))
    if not tracks:
        raise UsageError(f"no tracks found in {target}")
    return tracks


def plan(args: argparse.Namespace, bits: Sequence[int]) -> tuple[Path, list[Track]]:
    target = Path(args.target)
    reference = Path(args.reference)
    if not target.exists():
        raise UsageError(f"the target does not exist: {target}")
    if not reference.is_file():
        raise UsageError(f"the reference is not a file: {reference}")
    if target.is_dir():
        return reference, plan_folder(args, bits, target, reference)
    return reference, [plan_file(args, bits, target)]


def file_key(path: Path) -> str | tuple[int, int]:
    # Two hard links can have different real paths but share the same file ID
    try:
        info = path.stat()
    except FileNotFoundError:
        return key(path)
    return (info.st_dev, info.st_ino) if info.st_ino else key(path)


def check_paths(tracks: Sequence[Track], reference: Path, log_path: Path | None) -> None:
    sources = {file_key(reference)} | {file_key(track.target) for track in tracks}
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


def master(track: Track, reference: Path, args: argparse.Namespace) -> None:
    # Each run owns a private directory on the same filesystem as its outputs
    folder = track.results[0].path.parent
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder, prefix=".matchering-") as directory:
        temporaries = {output: Path(directory) / output.path.name for output in track.outputs}
        process(
            target=track.target,
            reference=reference,
            results=[
                Result(temporaries[output], output.subtype, not args.no_limiter, not args.dont_normalize)
                for output in track.results
            ],
            preview_result=Result(temporaries[track.preview], track.preview.subtype) if track.preview else None,
        )
        for output, temporary in temporaries.items():
            publish(temporary, output.path, force=args.force)


def describe(error: ModuleError, track: Track, reference: Path, ffmpeg_missing: bool) -> list[str]:
    code, text = split_code(str(error))
    line = f"error {code}: {text}"
    path = track.target if code in TARGET_ERRORS else reference
    lines = [f"{line}: {path}" if code in TARGET_ERRORS or code in REFERENCE_ERRORS else line]
    if code in LENGTH_ERRORS:
        limit = Config().max_length
        lines.append(f"the limit is {limit / 60:g} minutes" if limit >= 60 else f"the limit is {limit:g} seconds")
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


def describe_output(track: Track) -> str:
    first = track.results[0]
    detail = length(first.path)
    if len(track.results) == 1 and first.subtype in SUBTYPES.values():
        depth = next(bit for bit, subtype in SUBTYPES.items() if subtype == first.subtype)
        bits = "32-bit float" if depth == 32 else f"{depth}-bit"
        detail = f"{detail}, {bits} {first.path.suffix[1:].upper()}"
    return detail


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
        text = split_code(message)[1]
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

    def done(self, track: Track) -> None:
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
        self.report(f"done in {seconds:.1f} s: {names}{detail}", "green")

    def failure(self, lines: Sequence[str]) -> None:
        self.stop()
        self.record(logging.ERROR, lines[0])
        for line in lines:
            self.print(line, "red")


def run(tracks: Sequence[Track], reference: Path, args: argparse.Namespace, ui: Interface, *, folder: bool) -> int:
    mastered = skipped = failed = 0
    started = time.monotonic()
    try:
        for index, track in enumerate(tracks, 1):
            state = state_of(track, args.force) if folder else "run"
            if state == "skip":
                skipped += 1
                ui.report(f"skipped {track.target}: all outputs already exist")
                continue
            if state == "conflict":
                failed += 1
                ui.failure([f"error: some outputs for {track.target} already exist. Use --force to replace them"])
                continue
            try:
                ui.begin(track, index, len(tracks))
                master(track, reference, args)
            except ModuleError as error:
                failed += 1
                lines = describe(error, track, reference, ui.ffmpeg_missing)
                if args.verbose:
                    lines.extend(traceback.format_exception(error))
                ui.failure(lines)
            except Exception as error:
                failed += 1
                ui.failure(unexpected(error, track, args.verbose))
            else:
                mastered += 1
                ui.done(track)
    except KeyboardInterrupt:
        ui.failure(["error: interrupted"])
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


def main(argv: Sequence[str] | None = None, stream: TextIO | None = None, live: bool | None = None) -> int:
    args = build_parser().parse_args(argv)
    bits = sorted(set(args.bit or [16]))
    stream = sys.stderr if stream is None else stream
    ui = Interface(args, stream, stream.isatty() if live is None else live)
    folder = Path(args.target).is_dir()
    try:
        reference, tracks = plan(args, bits)
        if args.log == "":
            raise UsageError("--log needs a file name")
        check_paths(tracks, reference, Path(args.log) if args.log else None)
        # In a folder existing results are skipped one track at a time
        if not folder and not args.force:
            for output in tracks[0].outputs:
                if output.path.exists():
                    raise UsageError(f"{output.path} already exists. Use --force to overwrite it")
        ui.open_log(args.log)
    except (UsageError, OSError) as error:
        ui.print(f"error: {error}", "red")
        return EXIT_USAGE
    ui.record(logging.DEBUG, f"matchering {__version__}")
    try:
        log(info_handler=ui.info, warning_handler=ui.warning, debug_handler=ui.debug, show_codes=True)
        return run(tracks, reference, args, ui, folder=folder)
    finally:
        log()
        ui.close_log()
