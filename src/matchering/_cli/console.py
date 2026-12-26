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

"""Progress, diagnostics, and logging for the command line."""

from __future__ import annotations

import logging
import os
import time
import traceback
from contextlib import contextmanager
from typing import TYPE_CHECKING, TextIO

import soundfile as sf

from .. import Config, Profile, __version__
from ..defaults import FFT_SIZE_BY_RATE
from ..log import Code, ModuleError
from ..log.handlers import temporary_handlers
from . import FFMPEG_HINT, MP3_SAMPLE_RATES
from .files import SUBTYPES, is_profile

if TYPE_CHECKING:
    import argparse
    from collections.abc import Generator, Sequence
    from pathlib import Path

    from rich.console import Console
    from rich.progress import Progress, TaskID

    from ..report import Report
    from .files import Track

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
    Code.ERROR_OUTPUT_EXCEEDS_FULL_SCALE,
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
LIVE_WIDTH = 70
STAR = "Liked the result? Star it: https://github.com/sergree/matchering"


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


def clock(seconds: float) -> str:
    minutes, rest = divmod(int(seconds), 60)
    return f"{minutes}:{rest:02d}"


def describe(
    error: ModuleError,
    track: Track | None,
    references: Sequence[Path],
    ffmpeg_missing: bool,
    config: Config | None = None,
) -> list[str]:
    code = error.code
    line = f"error {code}: {error.message}"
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
    if code == Code.ERROR_OUTPUT_EXCEEDS_FULL_SCALE:
        lines.append("Omit --dont-normalize or choose a .wav output with -b 32.")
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
    """Read the formatted playing time and sample rate in Hz."""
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
    """Format the before and after measurements shared by all bit depths."""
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
        redirect_stdout=False,
        redirect_stderr=False,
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
        self.log_file: logging.FileHandler | None = None
        if live and not args.quiet:
            from rich.console import Console

            self.console = Console(
                file=stream,
                force_terminal=True,
                no_color=args.no_color or bool(os.environ.get("NO_COLOR")),
                highlight=False,
                markup=False,
            )
            if not self.console.is_dumb_terminal and self.console.width >= LIVE_WIDTH:
                self.progress = live_progress(self.console)
            else:
                self.console = None

    def print(self, text: str = "", style: str = "") -> None:
        if self.console is not None:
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
        handler.setFormatter(logging.Formatter("{asctime}: {levelname:>7}: {message}", style="{"))
        self.log_file = handler

    @contextmanager
    def capture(self) -> Generator[None, None, None]:
        try:
            with temporary_handlers(
                info_handler=self.info, warning_handler=self.warning, debug_handler=self.debug, show_codes=True
            ):
                self.record(logging.DEBUG, f"matchering {__version__}")
                yield
        finally:
            if self.log_file is not None:
                self.log_file.close()
                self.log_file = None
            self.stop()

    def record(self, level: int, text: str) -> None:
        if self.log_file is not None:
            self.log_file.handle(logging.LogRecord("matchering.cli", level, __file__, 0, text, (), None))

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
        if self.running and self.progress is not None and self.task is not None:
            self.progress.stop()
            self.progress.remove_task(self.task)
            self.running = False
            self.task = None

    def done(self, track: Track, report: Report | None = None) -> None:
        self.stop()
        if self.quiet:
            return
        seconds = time.monotonic() - self.started
        names = ", ".join(str(output.path) for output in track.outputs)
        try:
            detail = f" ({describe_output(track)})"
        except (OSError, RuntimeError, ValueError, TypeError) as error:
            self.record(logging.WARNING, str(error))
            detail = ""
        measured = loudness_text(report)
        if measured:
            # Loudness is measured before quantization and applies to all bit depths
            detail = f"{detail[:-1]}, {measured})" if detail else f" ({measured})"
        self.report(f"done in {seconds:.1f} s: {names}{detail}", "green")

    def failure(self, lines: Sequence[str]) -> None:
        self.stop()
        self.record(logging.ERROR, lines[0])
        for line in lines:
            self.print(line, "red")
