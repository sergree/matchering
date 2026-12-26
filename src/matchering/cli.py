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

"""Command-line mastering and reference profile creation."""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
import time
import traceback
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal, TextIO

from . import Config, ConfigError, Result, __version__, analyze, process
from ._cli import UsageError
from ._cli.console import STAR, Interface, clock, describe, unexpected
from ._cli.files import (
    CODECS,
    FOLDER_FORMATS,
    Track,
    check_paths,
    folder_references,
    is_profile,
    output_extension,
    plan,
    publish,
    reference_paths,
    should_skip,
    temporary_output,
)
from ._cli.references import SAMPLE_RATES, References, parse_weights, track_rate
from .log import ModuleError
from .log.handlers import temporary_handlers
from .profile import PROFILE_EXTENSION
from .saver import DITHER_BITS

if TYPE_CHECKING:
    from collections.abc import Sequence

    from .report import Report

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_USAGE = 2
EXIT_INTERRUPTED = 130
REPORT_FORMAT_VERSION = 1
DITHER_NOTE = "Dither applies only to 16-bit and 24-bit PCM. Skipping it for this output."


def sample_rate(text: str) -> int | Literal["auto"]:
    """Parse a supported rate in Hz or the per-track ``auto`` setting."""
    if text == "auto":
        return "auto"
    if text.isdigit() and int(text) in SAMPLE_RATES:
        return int(text)
    raise argparse.ArgumentTypeError("must be auto or one of " + ", ".join(str(rate) for rate in SAMPLE_RATES))


def add_weights(parser: argparse.ArgumentParser) -> None:
    """Register separate weights for level and EQ matching."""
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


def add_console_options(parser: argparse.ArgumentParser) -> None:
    """Add the display options shared by both commands."""
    parser.add_argument("-q", "--quiet", action="store_true", help="show errors only")
    parser.add_argument("-v", "--verbose", action="store_true", help="show the full log and tracebacks")
    parser.add_argument("--no-color", action="store_true", help="disable color")


def add_log(parser: argparse.ArgumentParser) -> None:
    """Add the option to append diagnostics to a file."""
    parser.add_argument("--log", metavar="FILE", help="append the full log to FILE")


def build_parser() -> argparse.ArgumentParser:
    """Build the parser for single-track and batch mastering."""
    parser = argparse.ArgumentParser(
        prog="matchering",
        description="Master one mix or a whole folder. Each mix uses the same reference or blend of references.",
        epilog="examples:\n"
        "  matchering song.wav reference.wav master.wav\n"
        "  matchering mixes/ references/ masters/\n"
        "  matchering mixes/ reference.wav masters/ --recursive -b 16 -b 24 --preview\n"
        "  matchering profile a.wav b.wav -o mix.mgprofile --weights-levels 70,30\n"
        "  matchering song.wav mix.mgprofile master.wav --eq-strength 0.7 --report report.json\n"
        "  matchering song.wav reference.wav master.wav --sample-rate auto --no-dither",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("target", help="the mix to master, or a folder of mixes")
    parser.add_argument(
        "reference",
        help="the track, profile or folder whose sound you want to match. "
        "All tracks at the top level of the folder have equal weight",
    )
    parser.add_argument(
        "result",
        help="where to save the masters. With a reference folder, use a new file for one mix "
        "or an empty or new folder for a batch",
    )
    parser.add_argument(
        "--reference",
        dest="more_references",
        metavar="FILE",
        action="append",
        default=[],
        help="add another track or profile when listing reference files individually. Repeat as needed",
    )
    add_weights(parser)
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
        help="apply TPDF dither to 16-bit and 24-bit PCM masters (on by default)",
    )
    add_log(parser)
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
        help="skip normalization with --no-limiter. Use WAV with -b 32 for peaks above 0 dBFS",
    )
    parser.add_argument("--dont_normalize", dest="dont_normalize", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--preview", action="store_true", help="save a WAV preview of up to 30 seconds")
    parser.add_argument(
        "--recursive",
        action="store_true",
        help="include subfolders of mixes and preserve their structure",
    )
    parser.add_argument(
        "--format",
        choices=FOLDER_FORMATS,
        help="output format for a batch (default: wav)",
    )
    parser.add_argument(
        "--force", action="store_true", help="overwrite existing results only with explicit reference files"
    )
    add_console_options(parser)
    parser.add_argument("--version", action="version", version=f"matchering {__version__}")
    return parser


def build_profile_parser() -> argparse.ArgumentParser:
    """Build the parser for ``matchering profile``."""
    parser = argparse.ArgumentParser(
        prog="matchering profile",
        description="Create a reusable profile from one or more reference tracks.",
        epilog="example:\n  matchering profile a.wav b.wav -o mix.mgprofile --weights-levels 70,30",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("reference", nargs="+", help="one or more reference tracks")
    parser.add_argument("-o", "--output", required=True, metavar="FILE", help="output file ending in .mgprofile")
    add_weights(parser)
    parser.add_argument(
        "--sample-rate",
        type=int,
        choices=SAMPLE_RATES,
        metavar="N",
        help="set the sample rate for the profile in Hz (default: 44100)",
    )
    add_log(parser)
    add_console_options(parser)
    parser.add_argument("--force", action="store_true", help="overwrite an existing profile")
    return parser


def config_of(args: argparse.Namespace, sample_rate: int | None = None) -> Config:
    """Apply CLI overrides and choose the FFT size for the requested rate."""
    settings: dict[str, Any] = {}
    if sample_rate is not None:
        settings.update(internal_sample_rate=sample_rate, fft_size="auto")
    if args.eq_strength is not None:
        settings["eq_strength"] = args.eq_strength
    try:
        return Config(**settings)
    except ConfigError:
        raise UsageError("--eq-strength must be between 0 and 1") from None


def master(
    track: Track,
    references: References,
    config: Config,
    args: argparse.Namespace,
    *,
    measure: bool,
) -> Report:
    # Each run owns a private directory on the same filesystem as its outputs
    """Render a track in a private directory before publishing its outputs."""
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
    """Replace temporary names with published output paths in a copy of the report."""
    data = report.to_dict()
    names = {output.path.name: str(output.path) for output in track.outputs}
    for item in data["results"]:
        item["file"] = names.get(Path(item["file"]).name, item["file"])
    return data


def report_document(args: argparse.Namespace, config: Config, references: References, tracks: list[dict]) -> dict:
    """Assemble one versioned report for the entire run, including failed tracks."""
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
            "internal_sample_rate": "auto" if args.sample_rate == "auto" else config.internal_sample_rate,
            "dither": args.dither,
        },
        "references": [str(path) for path in references.paths],
        "weights": {"levels": references.weights_levels, "frequencies": references.weights_frequencies},
        "tracks": tracks,
    }


def write_report(path: Path, document: dict) -> None:
    """Write a UTF-8 report and reject non-finite JSON numbers."""
    with open(path, "w", encoding="utf-8", newline="\n") as stream:
        json.dump(document, stream, indent=2, allow_nan=False)
        stream.write("\n")


@dataclass
class TrackOutcome:
    """Status and diagnostics for one track, including any partial results."""

    status: Literal["ok", "skipped", "error"]
    config: Config | None = None
    warnings: list[int] = field(default_factory=list)
    error: dict[str, Any] | None = None
    report: Report | None = None

    def to_dict(self, track: Track) -> dict[str, Any]:
        """Combine the outcome with planned paths for the JSON report."""
        entry: dict[str, Any] = {
            "target": str(track.target),
            "outputs": [str(output.path) for output in track.outputs],
            "warnings": self.warnings,
        }
        if self.config is not None:
            entry.update(sample_rate=self.config.internal_sample_rate, fft_size=self.config.fft_size)
        entry["status"] = self.status
        if self.error is not None:
            entry["error"] = self.error
        if self.report is not None:
            entry["report"] = final_report(self.report, track)
        return entry


def run_track(
    track: Track,
    references: References,
    args: argparse.Namespace,
    ui: Interface,
    config: Config,
    *,
    folder: bool,
    index: int,
    total: int,
) -> TrackOutcome:
    """Process or skip one track, recording failures so a batch can continue."""
    if folder:
        try:
            if should_skip(track, args):
                ui.report(f"skipped {track.target}: all outputs already exist")
                return TrackOutcome("skipped")
            if args.sample_rate == "auto":
                config = config_of(args, track_rate(track, "auto"))
        except UsageError as error:
            ui.failure([f"error: {error}"])
            return TrackOutcome("error", error={"code": None, "message": str(error)})

    reference_error = references.analyze_for(config, folder, ui)
    if reference_error is not None:
        return TrackOutcome("error", config, error=reference_error)

    measure = args.report is not None
    try:
        ui.begin(track, index, total)
        report = master(track, references, config, args, measure=measure)
    except ModuleError as error:
        lines = describe(error, track, references.paths, ui.ffmpeg_missing, config)
        if args.verbose:
            lines.extend(traceback.format_exception(error))
        ui.failure(lines)
        return TrackOutcome("error", config, ui.warnings, error={"code": error.code.value, "message": error.message})
    except Exception as error:
        ui.failure(unexpected(error, track, args.verbose))
        return TrackOutcome(
            "error", config, ui.warnings, error={"code": None, "message": f"{type(error).__name__}: {error}"}
        )

    ui.done(track, report if measure else None)
    return TrackOutcome("ok", config, ui.warnings, report=report if measure else None)


def run(
    tracks: Sequence[Track],
    references: References,
    args: argparse.Namespace,
    ui: Interface,
    *,
    folder: bool,
    config: Config,
) -> int:
    """Run the queue and preserve completed report entries on interruption."""
    counts: Counter[str] = Counter()
    started = time.monotonic()
    entries: list[dict[str, Any]] = []
    interrupted = False
    try:
        for index, track in enumerate(tracks, 1):
            outcome = run_track(track, references, args, ui, config, folder=folder, index=index, total=len(tracks))
            counts[outcome.status] += 1
            if args.report is not None:
                entries.append(outcome.to_dict(track))
    except KeyboardInterrupt:
        interrupted = True
        ui.failure(["error: interrupted"])

    if args.report is not None:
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

    mastered, skipped, failed = counts["ok"], counts["skipped"], counts["error"]
    if folder:
        seconds = time.monotonic() - started
        parts = [f"{mastered} mastered"]
        parts += [f"{count} {word}" for count, word in ((skipped, "skipped"), (failed, "failed")) if count]
        took = f"{seconds:.1f} s" if seconds < 60 else clock(seconds)
        noun = "track" if len(tracks) == 1 else "tracks"
        ui.report(f"{len(tracks)} {noun}: {', '.join(parts)} in {took}")
    if mastered and not failed and ui.live:
        ui.report(STAR)
    return EXIT_ERROR if failed else EXIT_OK


def profile_command(argv: Sequence[str], stream: TextIO, live: bool) -> int:
    """Validate paths and build a reusable profile from the supplied tracks."""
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
    with ui.capture():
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


def main(argv: Sequence[str] | None = None, stream: TextIO | None = None, live: bool | None = None) -> int:
    """Run the mastering or profile command and return its exit status."""
    argv = list(sys.argv[1:]) if argv is None else list(argv)
    if argv and argv[0] == "profile":
        stream = sys.stderr if stream is None else stream
        return profile_command(argv[1:], stream, stream.isatty() if live is None else live)
    args = build_parser().parse_args(argv)
    bits = sorted(set(args.bit or [16]))
    stream = sys.stderr if stream is None else stream
    ui = Interface(args, stream, stream.isatty() if live is None else live)
    try:
        if not args.target or not args.reference or not args.result:
            raise UsageError("the mix, reference and output paths cannot be empty")
        folder = Path(args.target).is_dir()
        args.reference_folder = Path(args.reference).is_dir()
        if args.reference_folder:
            paths = folder_references(args, batch=folder)
            # Keep the no-overwrite check at write time too, in case another run finishes first.
            args.force = False
        else:
            paths = reference_paths(args)
        tracks = plan(args, bits, paths)
        rate = None
        if args.sample_rate is not None and not (folder and args.sample_rate == "auto"):
            rate = track_rate(tracks[0], args.sample_rate)
        # Config can log before we have checked that --log is safe to open
        setup_messages: list[object] = []
        with temporary_handlers(debug_handler=setup_messages.append):
            config = config_of(args, rate)
        if args.log == "":
            raise UsageError("--log needs a file name")
        if args.report == "":
            raise UsageError("--report needs a file name")
        references = References(paths, args)
        report = Path(args.report) if args.report else None
        check_paths(tracks, paths, Path(args.log) if args.log else None, [(report, "the report")] if report else [])
        if not args.force:
            hint = (
                "Choose a new file when using a reference folder"
                if args.reference_folder
                else "Use --force to overwrite it"
            )
            if report is not None and report.exists():
                raise UsageError(f"{report} already exists. {hint}")
            if not folder:
                for output in tracks[0].outputs:
                    if output.path.exists():
                        raise UsageError(f"{output.path} already exists. {hint}")
        ui.open_log(args.log)
    except (UsageError, OSError) as error:
        ui.print(f"error: {error}", "red")
        return EXIT_USAGE
    with ui.capture():
        for message in setup_messages:
            ui.debug(message)
        if args.reference_folder:
            mixes = "1 mix" if len(tracks) == 1 else f"{len(tracks)} mixes"
            refs = "1 reference" if len(paths) == 1 else f"{len(paths)} references"
            ui.report(f"{mixes} ({args.target}), {refs} ({args.reference})")
        if args.dither is None:
            args.dither = True
        elif args.dither and not any(output.subtype in DITHER_BITS for output in tracks[0].results):
            ui.report(DITHER_NOTE)
        return run(tracks, references, args, ui, folder=folder, config=config)
