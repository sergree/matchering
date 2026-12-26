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

# Compare two folders filled by run_case.py: the base against the candidate.
# Exit code 1 on anything wrong: a failed run, a missing or extra file or case on
# either side, a missing or wrong check, differing samples, format, logs or
# intermediates, NaN anywhere. Zero files against zero files is a failure, not a
# pass. With --tolerance a change with slightly different arithmetic may pass: EQ curves move
# at most 0.05 dB, the difference stays below -70 dB, the true peak rises at most 0.01 dBTP.

import argparse
import hashlib
import math
import re
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path

import numpy as np
import soundfile as sf

from common import (
    CONVOLUTION_LINE,
    EQ_MAX_DIFF_DB,
    FIR_LINE,
    NATIVE,
    OUTPUT_CHANNELS,
    OUTPUT_FORMATS,
    OUTPUT_SAMPLERATE,
    OUTPUTS,
    PREVIEWS,
    RESAMPLING_LINE,
    RMS_DIFF_MAX_DB,
    TRIM_SECONDS,
    TRUE_PEAK_MAX_RISE_DB,
    WHOLE_FILE_BELOW_SECONDS,
    Case,
    add_tolerance_options,
    arrays_expected,
    hide_output_paths,
    keep_text,
    read_json,
)
from true_peak import true_peak_rise

SIDE_FILES = {"run.log", "meta.json"}
CODED_LINE = re.compile(r"^\d{4}: ")
TIMING_LINE = re.compile(r"done in \d+\.\d+ seconds")
NUMBERED_REFERENCE = re.compile(r"\bREFERENCE_\d+")
LEGACY_PIECE_COUNT = re.compile(r"The (?:TARGET|REFERENCE) will be didived into [0-9]+ pieces")
FULL_SCALE = {"int16": 32768.0, "int32": 2147483648.0}
# One PCM step, or one float32 step at full scale
ROUNDING_STEP = {"PCM_16": 2**-15, "PCM_24": 2**-23, "FLOAT": 2**-23}
DEFAULT_FIR_LENGTH = 4096
LOSSY_MESSAGES = {
    "TARGET": "3004: Presumably the TARGET audio format is lossy. "
    "It is highly recommended to use lossless audio formats (WAV, FLAC, AIFF)",
    "REFERENCE": "2203: Presumably the REFERENCE audio format is lossy",
}
NEGATIVE_ZERO_RMS = "The RMS coefficient is: -0.0000 dB"


@dataclass
class Report:
    failures: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def fail(self, text: str) -> None:
        self.failures.append(text)

    @property
    def ok(self) -> bool:
        return not self.failures


def load(path: Path) -> tuple[tuple, np.ndarray]:
    """Format facts and samples in their own type: int16, int32 or float, never a rounded float."""
    with sf.SoundFile(str(path)) as handle:
        facts = (handle.format, handle.subtype, handle.samplerate, handle.channels, handle.frames)
        return facts, handle.read(dtype=NATIVE.get(handle.subtype, "float64"), always_2d=True)


def digest(path: Path) -> str:
    with open(path, "rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def require_finite(name: str, sides: tuple[str, ...], arrays: tuple[np.ndarray, ...], report: Report) -> bool:
    """NaN or infinity in any float array of either side is a failure; comparing NaN with a limit is not enough."""
    good = True
    for side, array in zip(sides, arrays, strict=True):
        if array.dtype.kind == "f" and not np.isfinite(array).all():
            report.fail(f"{name}: the {side} holds NaN or infinity")
            good = False
    return good


def trimmed(frames: int, samplerate: int) -> slice:
    """The file without its first and last second. Files under 4 seconds stay whole."""
    edge = samplerate * TRIM_SECONDS
    return slice(edge, frames - edge) if frames >= samplerate * WHOLE_FILE_BELOW_SECONDS else slice(None)


def relative_db(difference: np.ndarray, signal: np.ndarray) -> float:
    """RMS of the difference against the RMS of the signal, in dB. Silence gives a defined answer."""
    loud = float(np.sqrt(np.mean(np.square(difference, dtype=np.float64))))
    reference = float(np.sqrt(np.mean(np.square(signal, dtype=np.float64))))
    if loud == 0.0:
        return -math.inf
    if reference == 0.0:
        return math.inf
    return 20 * math.log10(loud / reference)


def difference(old: np.ndarray, new: np.ndarray, samplerate: int) -> tuple[float, float]:
    """RMS of (new - old) against the RMS of old, in dB: whole file and without the edges."""
    keep = trimmed(len(old), samplerate)
    return relative_db(new - old, old), relative_db(new[keep] - old[keep], old[keep])


def describe(name: str, whole: float, edges: float, peak_rise: float) -> str:
    return (
        f"{name}: difference {whole:.2f} dB, {edges:.2f} dB without the edges, true peak moved by {peak_rise:+.3f} dBTP"
    )


def within_tolerance(name: str, whole: float, edges: float, peak_rise: float, report: Report) -> None:
    detail = describe(name, whole, edges, peak_rise)
    if not edges < RMS_DIFF_MAX_DB:
        report.fail(f"{detail} (the difference must stay below {RMS_DIFF_MAX_DB:g} dB)")
    elif peak_rise > TRUE_PEAK_MAX_RISE_DB:
        report.fail(f"{detail} (allowed up to {TRUE_PEAK_MAX_RISE_DB:g} dB)")
    else:
        report.notes.append("within tolerance: " + detail)


def check_format(name: str, side: str, facts: tuple, report: Report) -> None:
    """A result has one shape with the default Config; two equal wrong results are still wrong."""
    wanted = (OUTPUT_FORMATS[name][0], OUTPUT_FORMATS[name][1], OUTPUT_SAMPLERATE, OUTPUT_CHANNELS)
    if facts[:4] != wanted:
        report.fail(f"{name}: the {side} is {facts[:2]} at {facts[2]} Hz, {facts[3]} channels; expected {wanted}")
    if facts[4] <= 0:
        report.fail(f"{name}: the {side} has {facts[4]} frames")


def check_audio(
    name: str, old: Path, new: Path, tolerance: bool, report: Report, *, convolution_rounding: bool = False
) -> None:
    facts_old, a = load(old)
    facts_new, b = load(new)
    check_format(name, "base", facts_old, report)
    check_format(name, "candidate", facts_new, report)
    if facts_old != facts_new:
        report.fail(f"{name}: format {facts_old} became {facts_new}")
        return
    finite = require_finite(name, ("base", "candidate"), (a, b), report)
    if a.tobytes() == b.tobytes():
        return
    scale = FULL_SCALE.get(a.dtype.name, 1.0)
    x, y = a.astype(np.float64) / scale, b.astype(np.float64) / scale
    if not finite:
        return
    whole, edges = difference(x, y, facts_old[2])
    peak_rise = true_peak_rise(old, new)
    # For short inputs SciPy falls back to a single FFT. Keep those comparisons strict.
    if convolution_rounding and len(a) > 2 * DEFAULT_FIR_LENGTH:
        tolerance = np.max(np.abs(x - y)) <= ROUNDING_STEP.get(facts_old[1], 0.0)
    if not tolerance:
        report.fail(
            f"{name}: {np.count_nonzero(x != y)} samples differ, the loudest by {np.max(np.abs(x - y)):.3e}. "
            + describe(name, whole, edges, peak_rise)
        )
        return
    within_tolerance(name, whole, edges, peak_rise, report)


def check_preview(name: str, old: Path, new: Path, tolerance: bool, report: Report) -> None:
    facts_old, a = load(old)
    facts_new, b = load(new)
    check_format(name, "base", facts_old, report)
    check_format(name, "candidate", facts_new, report)
    if facts_old != facts_new:
        report.fail(f"{name}: the preview is {facts_old} in the base and {facts_new} in the candidate")
        return
    finite = require_finite(name, ("base", "candidate"), (a, b), report)
    if digest(old) == digest(new):
        return
    if not finite:
        return
    whole, edges = difference(a.astype(np.float64), b.astype(np.float64), facts_old[2])
    peak_rise = true_peak_rise(old, new)
    if not tolerance:
        report.fail(f"{name}: the encoded preview differs. " + describe(name, whole, edges, peak_rise))
        return
    within_tolerance(name, whole, edges, peak_rise, report)


def check_array(name: str, old: Path, new: Path, samplerate: int, tolerance: bool, report: Report) -> None:
    a, b = np.load(old, allow_pickle=False), np.load(new, allow_pickle=False)
    if a.dtype != b.dtype or a.shape != b.shape:
        report.fail(f"{name}: {a.dtype}{a.shape} became {b.dtype}{b.shape}")
        return
    finite = require_finite(name, ("base", "candidate"), (a, b), report)
    if a.tobytes() == b.tobytes():
        return
    if not finite:
        return
    if name.startswith("lowess_"):
        # An EQ curve is a ratio: its change is the ratio of the two, in dB
        db = 20 * np.log10(np.maximum(np.abs(b), 1e-12) / np.maximum(np.abs(a), 1e-12))
        worst = float(np.max(np.abs(db)))
        # "At most" includes the limit itself; a billionth of a dB is rounding noise
        if tolerance and worst <= EQ_MAX_DIFF_DB + 1e-9:
            report.notes.append(f"within tolerance: {name} moved by {worst:.4f} dB")
        else:
            allowed = f" (allowed {EQ_MAX_DIFF_DB:g})" if tolerance else ""
            report.fail(f"{name}: the EQ curve moved by {worst:.4f} dB{allowed}")
        return
    whole, edges = difference(a.astype(np.float64), b.astype(np.float64), samplerate)
    if not tolerance:
        report.fail(f"{name}: the array differs. " + describe(name, whole, edges, 0.0))
        return
    within_tolerance(name, whole, edges, 0.0, report)


def log_lines(folder: Path) -> list[str]:
    text = (folder / "run.log").read_text(encoding="utf-8")
    # Where a result was written and how long the convolution took say nothing about the sound
    text = hide_output_paths(text)
    text = TIMING_LINE.sub("done in <t> seconds", text)
    # Debug lines number the references since PR #82 (several references); one reference logs REFERENCE_0
    text = NUMBERED_REFERENCE.sub("REFERENCE", text)
    return text.splitlines()


def expect_lossy_messages(lines: list[str], subtypes: list[str | None]) -> None:
    # 2.0.6 logged these only on the FFmpeg path. Direct reads have adjacent load messages.
    for role, subtype in zip(LOSSY_MESSAGES, subtypes, strict=True):
        if subtype not in ("MPEG_LAYER_III", "VORBIS", "OPUS"):
            continue
        loaded = f"The {role} file is loaded"
        for index in range(1, len(lines)):
            if lines[index] == loaded and lines[index - 1].startswith(f"Loading the {role} file:"):
                lines.insert(index, LOSSY_MESSAGES[role])
                break


def guarded(report: Report, name: str, check: Callable[[], None]) -> None:
    try:
        check()
    except Exception as error:
        # A file the stand cannot read is a failed file, never a crashed stand
        report.fail(f"{name}: cannot read it ({error.__class__.__name__})")


def check_side(
    name: str, side: str, folder: Path, case: Case | None, redact: Callable[[str], str], report: Report
) -> list[str] | None:
    """Everything the log, meta.json and the files of one side must say. Returns the log lines."""
    names = {entry.name for entry in folder.iterdir()} if folder.is_dir() else set()
    if folder.is_dir() and any(entry.is_dir() for entry in folder.iterdir()):
        report.fail(f"{side}: a subfolder where files should be")
    for missing in sorted((set(OUTPUTS) | SIDE_FILES) - names):
        report.fail(f"{side}: {missing} is missing")
    arrays = {entry for entry in names if entry.endswith(".npy")}
    for extra in sorted(names - set(OUTPUTS) - SIDE_FILES - arrays):
        report.fail(f"{side}: {extra} is unexpected")
    if "run.log" not in names or "meta.json" not in names:
        return None
    lines = log_lines(folder)
    meta = read_json(folder / "meta.json")
    if meta is None:
        report.fail(f"{side}: meta.json is broken")
        return lines
    if case is not None and meta.get("case") != name:
        report.fail(f"{side}: meta.json names the case {redact(str(meta.get('case')))}")
    if meta.get("status") != "OK":
        report.fail(f"{side}: the run ended with {redact(str(meta.get('status')))} {redact(str(meta.get('error')))}")
        return lines
    if meta.get("version") == "2.0.6":
        # Fix only the old spelling in memory. The track role and piece count must still match.
        lines = [line.replace("didived", "divided") if LEGACY_PIECE_COUNT.fullmatch(line) else line for line in lines]
        if "input_subtypes" in meta:
            subtypes = meta["input_subtypes"]
            if isinstance(subtypes, list) and len(subtypes) == len(LOSSY_MESSAGES):
                expect_lossy_messages(lines, subtypes)
            else:
                report.fail(f"{side}: expected input subtypes for a target and one reference")
    checks = meta.get("checks")
    if not isinstance(checks, dict) or not checks:
        report.fail(f"{side}: no checks were recorded")
        checks = {}
    for check, value in checks.items():
        if value is not True:
            report.fail(f"{side}: check {check} is {value!r}")
    if case is not None and set(checks) != case.expected_checks():
        report.fail(f"{side}: the checks are {sorted(checks)}, the case asks for {sorted(case.expected_checks())}")
    # Three sources must agree on the intermediates: the log, meta.json and the files themselves
    lowess = sum(FIR_LINE in line for line in lines)
    resampled = sum(RESAMPLING_LINE in line for line in lines)
    if meta.get("lowess_calls") != lowess or meta.get("resample_calls") != resampled:
        report.fail(
            f"{side}: meta.json counts {meta.get('lowess_calls')} LOWESS and {meta.get('resample_calls')} "
            f"resampler calls, the log says {lowess} and {resampled}"
        )
    wanted = arrays_expected(lowess, resampled)
    if arrays != wanted:
        report.fail(f"{side}: the intermediates are {sorted(arrays)}, expected {sorted(wanted)}")
    return lines


def compare_case(
    name: str,
    old: Path,
    new: Path,
    tolerance: bool,
    redact: Callable[[str], str],
    report: Report,
    case: Case | None,
    *,
    convolution_tolerance: bool = False,
) -> None:
    logs = [
        check_side(name, "base", old, case, redact, report),
        check_side(name, "candidate", new, case, redact, report),
    ]
    metas = [
        read_json(folder / "meta.json") or {} if (folder / "meta.json").is_file() else None for folder in (old, new)
    ]
    if (
        metas[0] is not None
        and metas[1] is not None
        and metas[0].get("preview_window") != metas[1].get("preview_window")
    ):
        report.fail(f"preview window {metas[0].get('preview_window')} became {metas[1].get('preview_window')}")
    rounding = (
        convolution_tolerance
        and not tolerance
        and all(lines is not None and CONVOLUTION_LINE in lines for lines in logs)
    )
    check_master = partial(check_audio, convolution_rounding=rounding)
    for name_of_file in OUTPUTS:
        if (old / name_of_file).is_file() and (new / name_of_file).is_file():
            check_file = check_preview if name_of_file in PREVIEWS else check_master
            guarded(
                report,
                name_of_file,
                lambda name_of_file=name_of_file, check_file=check_file: check_file(
                    name_of_file, old / name_of_file, new / name_of_file, tolerance, report
                ),
            )
    # The two sides are compared with each other as well: a change that is consistent on one
    # side only, log and counters included, must not pass, whatever the mode
    arrays_old = {entry.name for entry in old.glob("*.npy")} if old.is_dir() else set()
    arrays_new = {entry.name for entry in new.glob("*.npy")} if new.is_dir() else set()
    for missing in sorted(arrays_old - arrays_new):
        report.fail(f"{missing}: missing in the candidate")
    for missing in sorted(arrays_new - arrays_old):
        report.fail(f"{missing}: missing in the base")
    for name in sorted(arrays_old & arrays_new):
        guarded(
            report,
            name,
            lambda name=name: check_array(name, old / name, new / name, OUTPUT_SAMPLERATE, tolerance, report),
        )
    log_old, log_new = logs
    if log_old is not None and log_new is not None:
        if tolerance:
            log_old = [line for line in log_old if CODED_LINE.match(line)]
            log_new = [line for line in log_new if CODED_LINE.match(line)]
        elif rounding:
            # A correction within rounding error of unity can print either sign of zero
            zero = NEGATIVE_ZERO_RMS.replace("-", "")
            log_old = [zero if line == NEGATIVE_ZERO_RMS else line for line in log_old]
            log_new = [zero if line == NEGATIVE_ZERO_RMS else line for line in log_new]
        if log_old != log_new:
            pair = next(((a, b) for a, b in zip(log_old, log_new, strict=False) if a != b), (None, None))
            report.fail(
                f"the log differs: {len(log_old)} lines became {len(log_new)}"
                if pair[0] is None
                else f"the log differs: {redact(pair[0])!r} became {redact(pair[1])!r}"
            )


def case_dirs(root: Path) -> dict[str, Path]:
    return {entry.name: entry for entry in sorted(root.iterdir()) if entry.is_dir()} if root.is_dir() else {}


def compare(
    old_root: Path,
    new_root: Path,
    tolerance: bool = False,
    redact: Callable[[str], str] = keep_text,
    plan: dict[str, Case] | None = None,
    *,
    resample_tolerance: bool = False,
    convolution_tolerance: bool = False,
) -> tuple[dict[str, Report], Report]:
    """Compare every case that ran on both sides; return a report per case and one for everything else.
    With a plan, every planned case must have run on both sides and nothing else may have run."""
    overall = Report()
    old_cases, new_cases = case_dirs(old_root), case_dirs(new_root)
    for name in sorted(old_cases.keys() - new_cases.keys()):
        overall.fail(f"{name}: missing in the candidate")
    for name in sorted(new_cases.keys() - old_cases.keys()):
        overall.fail(f"{name}: missing in the base")
    ran = old_cases.keys() & new_cases.keys()
    if plan is not None:
        for name in sorted(plan.keys() - ran):
            overall.fail(f"{name}: planned, but did not run on both sides")
        for name in sorted(ran - plan.keys()):
            overall.fail(f"{name}: ran, but is not planned")
        if not plan:
            overall.fail("nothing was planned")
    reports: dict[str, Report] = {}
    for name in sorted(ran):
        reports[name] = Report()
        # check_side verifies the base's captures against both the log and the call count
        allow = tolerance or (resample_tolerance and (old_cases[name] / "resample_01.npy").is_file())
        compare_case(
            name,
            old_cases[name],
            new_cases[name],
            allow,
            redact,
            reports[name],
            plan.get(name) if plan else None,
            convolution_tolerance=convolution_tolerance,
        )
    if not reports:
        overall.fail("no cases to compare: zero against zero is a failure, not a pass")
    return reports, overall


def show(reports: dict[str, Report], overall: Report, redact: Callable[[str], str] = keep_text) -> bool:
    for name, report in reports.items():
        print(f"{'PASS' if report.ok else 'FAIL'}  {name}")
        for failure in report.failures:
            print(f"       {redact(failure)}")
        for note in report.notes:
            print(f"       note: {redact(note)}")
    for failure in overall.failures:
        print(f"FAIL  {redact(failure)}")
    failed = sum(not report.ok for report in reports.values())
    print(f"{len(reports)} cases, {len(reports) - failed} passed, {failed} failed")
    if overall.failures:
        print(f"{len(overall.failures)} error{'s' if len(overall.failures) != 1 else ''} outside the cases")
    return bool(reports) and overall.ok and not failed


def main() -> int:
    parser = argparse.ArgumentParser(description="Compare two runs of the regression stand.")
    parser.add_argument("base", type=Path)
    parser.add_argument("candidate", type=Path)
    add_tolerance_options(parser)
    args = parser.parse_args()
    reports, overall = compare(
        args.base,
        args.candidate,
        args.tolerance,
        resample_tolerance=args.resample_tolerance,
        convolution_tolerance=args.convolution_tolerance,
    )
    return 0 if show(reports, overall) else 1


if __name__ == "__main__":
    sys.exit(main())
