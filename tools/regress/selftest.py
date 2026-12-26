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

# The stand checks itself. Every way to fool compare.py must end in a failure,
# and the own folder must refuse anything it cannot account for.
# Run it where matchering can be imported:
#   python tools/regress/selftest.py

import contextlib
import http.client
import io
import json
import shutil
import subprocess
import sys
import tempfile
import tomllib
import urllib.parse
from collections.abc import Callable
from pathlib import Path
from unittest.mock import patch

import numpy as np
import soundfile as sf

import regress
import synthetic
from common import (
    CONVOLUTION_LINE,
    EQ_MAX_DIFF_DB,
    LIMITER_APPLIED,
    LIMITER_NOT_NEEDED,
    LIMITER_STARTED,
    NATIVE,
    TRUE_PEAK_MAX_RISE_DB,
    Case,
    StandError,
    audio_files,
    display_ids,
    keep_text,
    limiter_state,
    load_cases,
)
from compare import LOSSY_MESSAGES, Report, check_array, check_preview, compare, show, within_tolerance
from run_case import Spies

HERE = Path(__file__).resolve().parent
Mutation = Callable[[Path, Path], object]


class Checker:
    def __init__(self) -> None:
        self.failed = 0
        self.total = 0

    def expect(self, name: str, condition: bool, detail: str = "") -> None:
        self.total += 1
        self.failed += not condition
        print(f"{'PASS' if condition else 'FAIL'}  {name}{'' if condition else f': {detail}'}")


def run_case(cases: Path, audio: Path, index: int, out: Path, display: str, own: Path | None = None) -> str:
    """Run one case and return everything it printed, stdout and stderr."""
    root = out.parent
    root.mkdir(parents=True, exist_ok=True)
    listing = root / f"jobs_{display}.json"
    listing.write_text(json.dumps([[index, display]]), encoding="utf-8")
    command = [
        sys.executable,
        str(HERE / "run_case.py"),
        "--cases",
        str(cases),
        "--audio",
        str(audio),
        "--jobs",
        str(listing),
        "--out",
        str(root),
    ] + (["--own", str(own)] if own else [])
    result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if result.returncode != 0:
        raise SystemExit(f"run_case.py failed unexpectedly: {result.stdout} {result.stderr}")
    return result.stdout + result.stderr


def golden(work: Path) -> tuple[Path, Path]:
    cases = load_cases(regress.CASES)
    index = next(number for number, case in enumerate(cases, 1) if case.identifier == "short")
    audio = work / "audio"
    synthetic.generate(audio / "synthetic", {"t_short_44100.wav", "r_short_44100.wav"})
    for side in ("base", "candidate"):
        run_case(regress.CASES, audio, index, work / "golden" / side / "short", "short")
    return work / "golden" / "base", work / "golden" / "candidate"


def rewrite(path: Path, change: Callable[[np.ndarray], np.ndarray], subtype: str | None = None) -> None:
    with sf.SoundFile(str(path)) as handle:
        rate, original = handle.samplerate, handle.subtype
        data = handle.read(dtype=NATIVE[original], always_2d=True)
    sf.write(str(path), change(data), rate, subtype=subtype or original)


def change_array(path: Path, change: Callable[[np.ndarray], np.ndarray]) -> None:
    data = np.load(path, allow_pickle=False)
    np.save(path, change(data), allow_pickle=False)


def edit_meta(path: Path, **changes) -> None:
    meta = json.loads(path.read_text(encoding="utf-8"))
    meta.update(changes)
    path.write_text(json.dumps(meta, indent=1), encoding="utf-8")


def add_log_line(path: Path, line: str) -> None:
    with open(path, "a", encoding="utf-8", newline="\n") as handle:
        handle.write(line + "\n")


def scale(factor: float) -> Callable[[np.ndarray], np.ndarray]:
    return lambda data: (data.astype(np.float64) * factor).astype(data.dtype)


def consistent_loss(_, new: Path) -> None:
    """One LOWESS call less on the candidate, with its log line and its counter: consistent on that side."""
    (new / "lowess_02_in.npy").unlink()
    (new / "lowess_02_out.npy").unlink()
    rewrite_log(new, drop_fir=True)
    edit_meta(new / "meta.json", lowess_calls=1)


def add_resampling(folder: Path) -> None:
    """Record one resampler call in the captures, the log and the counter."""
    np.save(folder / "resample_01.npy", np.zeros((4800, 2)), allow_pickle=False)
    rewrite_log(folder, add_resampling=True)
    edit_meta(folder / "meta.json", resample_calls=1)


def rewrite_log(folder: Path, drop_fir: bool = False, add_resampling: bool = False) -> None:
    lines = (folder / "run.log").read_text(encoding="utf-8").splitlines()
    kept, seen = [], 0
    for line in lines:
        if "FIR for the matching EQ" in line:
            seen += 1
            if drop_fir and seen == 2:
                continue
        kept.append(line)
        if add_resampling and "TARGET audio length" in line:
            kept.append("Resampling TARGET audio from 48000 Hz to 44100 Hz...")
    (folder / "run.log").write_text("\n".join(kept) + "\n", encoding="utf-8", newline="\n")


def no_frames(side: Path) -> None:
    with sf.SoundFile(str(side / "float.wav")) as handle:
        rate = handle.samplerate
    sf.write(str(side / "float.wav"), np.zeros((0, 2), dtype=np.float32), rate, subtype="FLOAT")


def scenarios() -> list[tuple[str, Mutation, bool, bool]]:
    """Name, what to break, tolerance mode, what compare must say (True = pass)."""

    def louder_sample(_, new: Path) -> None:
        def change(data: np.ndarray) -> np.ndarray:
            data[-1, 0] += 1
            return data

        rewrite(new / "pcm16.wav", change)

    def shorter(_, new: Path) -> None:
        rewrite(new / "pcm24.wav", lambda data: data[:-1])

    def curve(factor: float) -> Mutation:
        return lambda _, new: change_array(new / "lowess_02_out.npy", lambda data: data * factor)

    def unreadable(name: str) -> Mutation:
        return lambda _, new: (new / name).write_bytes(b"this is not audio")

    def empty_both(old: Path, new: Path) -> None:
        for folder in (old, new):
            shutil.rmtree(folder)
            folder.mkdir()

    def extra_case(side: Path) -> None:
        shutil.copytree(side, side.parent / "extra_case")

    def both(old: Path, new: Path, action: Callable[[Path], None]) -> None:
        for side in (old, new):
            action(side)

    def drop_curves(side: Path) -> None:
        for path in side.glob("lowess_*.npy"):
            path.unlink()

    def poisoned(name: str, value: float) -> Callable[[Path], None]:
        def action(side: Path) -> None:
            def change(data: np.ndarray) -> np.ndarray:
                data[len(data) // 2 if data.ndim == 2 else 0, ...] = value
                return data

            if name.endswith(".npy"):
                change_array(side / name, change)
            else:
                rewrite(side / name, change)

        return action

    def lossy(old: Path, new: Path, count: int) -> None:
        edit_meta(old / "meta.json", version="2.0.6", input_subtypes=["MPEG_LAYER_III", "PCM_16"])
        path = new / "run.log"
        loaded = "The TARGET file is loaded"
        expected = (LOSSY_MESSAGES["TARGET"] + "\n") * count + loaded
        path.write_text(path.read_text(encoding="utf-8").replace(loaded, expected), encoding="utf-8")

    def pieces(old: Path, new: Path, count: int = 5, version: str = "2.0.6") -> None:
        edit_meta(old / "meta.json", version=version)
        add_log_line(old / "run.log", "The REFERENCE will be didived into 5 pieces")
        add_log_line(new / "run.log", f"The REFERENCE_0 will be divided into {count} pieces")

    def as_float(side: Path) -> None:
        rewrite(side / "pcm16.wav", lambda data: data.astype(np.float32) / 32768.0, subtype="FLOAT")

    return [
        ("identical runs pass", lambda old, new: None, False, True),
        ("2.0.6 misspells divided", pieces, False, True),
        ("different piece count", lambda old, new: pieces(old, new, count=6), False, False),
        ("misspelling outside 2.0.6", lambda old, new: pieces(old, new, version="2.1.0"), False, False),
        ("direct MP3 read adds 3004 once", lambda old, new: lossy(old, new, 1), False, True),
        ("direct MP3 read missing 3004", lambda old, new: lossy(old, new, 0), False, False),
        ("direct MP3 read repeated 3004", lambda old, new: lossy(old, new, 2), True, False),
        ("file missing in the candidate", lambda old, new: (new / "pcm16.wav").unlink(), False, False),
        ("file missing in the base", lambda old, new: (old / "float.wav").unlink(), False, False),
        ("extra file in the candidate", lambda old, new: (new / "stale.wav").write_bytes(b"stale"), False, False),
        ("extra file in the base", lambda old, new: (old / "notes.txt").write_text("x"), False, False),
        (
            "extra file on both sides",
            lambda old, new: [(side / "stale.wav").write_bytes(b"s") for side in (old, new)],
            False,
            False,
        ),
        ("case missing in the candidate", lambda old, new: shutil.rmtree(new), False, False),
        ("case missing in the base", lambda old, new: shutil.rmtree(old), False, False),
        ("extra case in the candidate", lambda old, new: extra_case(new), False, False),
        ("extra case in the base", lambda old, new: extra_case(old), False, False),
        ("case without any file on both sides", empty_both, False, False),
        ("one sample changed by one step", louder_sample, False, False),
        ("one sample changed by one step, tolerance mode", louder_sample, True, True),
        (
            "check False in the candidate",
            lambda old, new: edit_meta(new / "meta.json", checks={"lowess_seen": False}),
            False,
            False,
        ),
        ("no checks recorded", lambda old, new: edit_meta(new / "meta.json", checks={}), False, False),
        (
            "failed run in the candidate",
            lambda old, new: edit_meta(new / "meta.json", status="ERROR", error="ModuleError: 4001"),
            False,
            False,
        ),
        ("log line changed", lambda old, new: add_log_line(new / "run.log", "Something else happened"), False, False),
        (
            "log text changed, tolerance mode",
            lambda old, new: add_log_line(new / "run.log", "Something else happened"),
            True,
            True,
        ),
        (
            "warning added in the candidate",
            lambda old, new: add_log_line(new / "run.log", "3004: Presumably the TARGET audio format is lossy"),
            False,
            False,
        ),
        (
            "warning added in the candidate, tolerance mode",
            lambda old, new: add_log_line(new / "run.log", "3004: Presumably the TARGET audio format is lossy"),
            True,
            False,
        ),
        ("result shorter by one frame", shorter, False, False),
        (
            "preview window changed",
            lambda old, new: edit_meta(new / "meta.json", preview_window="0:00:05 - 0:00:35"),
            False,
            False,
        ),
        (
            "preview bytes changed",
            lambda old, new: (new / "preview_target.mp3").write_bytes(
                b"\x00" + (new / "preview_target.mp3").read_bytes()[1:]
            ),
            False,
            False,
        ),
        ("preview unreadable", unreadable("preview_result.mp3"), False, False),
        ("result unreadable", unreadable("pcm16.wav"), False, False),
        ("intermediate missing in the candidate", lambda old, new: (new / "lowess_01_out.npy").unlink(), False, False),
        ("intermediate changed", curve(1 + 1e-9), False, False),
        ("intermediate changed a hair, tolerance mode", curve(1 + 1e-9), True, True),
        (
            "intermediate extra in the candidate",
            lambda old, new: shutil.copyfile(new / "lowess_01_in.npy", new / "lowess_09_in.npy"),
            False,
            False,
        ),
        ("EQ curve moved by 0.8 dB, tolerance mode", curve(1.1), True, False),
        ("float result a hair different", lambda old, new: rewrite(new / "float.wav", scale(1 + 1e-7)), False, False),
        (
            "float result a hair different, tolerance mode",
            lambda old, new: rewrite(new / "float.wav", scale(1 + 1e-7)),
            True,
            True,
        ),
        (
            "float result half a dB louder, tolerance mode",
            lambda old, new: rewrite(new / "float.wav", scale(10**0.025)),
            True,
            False,
        ),
        ("meta.json missing in the candidate", lambda old, new: (new / "meta.json").unlink(), False, False),
        ("meta.json is a list", lambda old, new: (new / "meta.json").write_text("[]"), False, False),
        (
            "invalid input subtypes in the base",
            lambda old, new: edit_meta(old / "meta.json", version="2.0.6", input_subtypes=None),
            False,
            False,
        ),
        ("meta.json broken", lambda old, new: (new / "meta.json").write_text("{"), False, False),
        ("subfolder inside the case", lambda old, new: (new / "sub").mkdir(), False, False),
        ("run.log missing in the candidate", lambda old, new: (new / "run.log").unlink(), False, False),
        (
            "run.log missing on both sides",
            lambda old, new: both(old, new, lambda side: (side / "run.log").unlink()),
            False,
            False,
        ),
        (
            "meta.json missing on both sides",
            lambda old, new: both(old, new, lambda side: (side / "meta.json").unlink()),
            False,
            False,
        ),
        ("LOWESS arrays missing on both sides", lambda old, new: both(old, new, drop_curves), False, False),
        (
            "alien array on both sides",
            lambda old, new: both(
                old, new, lambda side: np.save(side / "surprise.npy", np.zeros(3), allow_pickle=False)
            ),
            False,
            False,
        ),
        (
            "checks replaced by one arbitrary successful check",
            lambda old, new: edit_meta(new / "meta.json", checks={"anything": True}),
            False,
            False,
        ),
        (
            "checks replaced on both sides",
            lambda old, new: both(old, new, lambda side: edit_meta(side / "meta.json", checks={"anything": True})),
            False,
            False,
        ),
        (
            "a check missing in the candidate",
            lambda old, new: edit_meta(new / "meta.json", checks={"lowess_seen": True}),
            False,
            False,
        ),
        ("PCM16 result stored as FLOAT on both sides", lambda old, new: both(old, new, as_float), False, False),
        ("PCM16 result stored as FLOAT, tolerance mode", lambda old, new: both(old, new, as_float), True, False),
        (
            "NaN in the float result, tolerance mode",
            lambda old, new: poisoned("float.wav", float("nan"))(new),
            True,
            False,
        ),
        (
            "infinity in the float result, tolerance mode",
            lambda old, new: poisoned("float.wav", float("inf"))(new),
            True,
            False,
        ),
        (
            "NaN in an EQ curve, tolerance mode",
            lambda old, new: poisoned("lowess_01_out.npy", float("nan"))(new),
            True,
            False,
        ),
        (
            "NaN in the float result on both sides",
            lambda old, new: both(old, new, poisoned("float.wav", float("nan"))),
            False,
            False,
        ),
        (
            "NaN in an EQ curve on both sides",
            lambda old, new: both(old, new, poisoned("lowess_02_in.npy", float("nan"))),
            False,
            False,
        ),
        ("one LOWESS call less on the candidate, consistent, tolerance mode", consistent_loss, True, False),
        ("one LOWESS call less on the candidate, consistent, strict mode", consistent_loss, False, False),
        (
            "one resampler call more on the candidate, consistent, tolerance mode",
            lambda _, new: add_resampling(new),
            True,
            False,
        ),
        ("both float results without frames", lambda old, new: both(old, new, no_frames), False, False),
        ("both float results without frames, tolerance mode", lambda old, new: both(old, new, no_frames), True, False),
    ]


def preview_rate_checks(work: Path, checker: Checker) -> None:
    """Reject previews with identical samples but different sample rates."""
    data = (np.sin(np.arange(2000) / 7.0) * 8000).astype(np.int16)[:, None].repeat(2, axis=1)
    first, second = work / "rate_44100.wav", work / "rate_48000.wav"
    sf.write(str(first), data, 44100, subtype="PCM_16")
    sf.write(str(second), data, 48000, subtype="PCM_16")
    for tolerance in (False, True):
        report = Report()
        check_preview("preview_target.mp3", first, second, tolerance, report)
        # The message must name both rates: the expected-format line alone does not count
        named = [text for text in report.failures if "44100" in text and "48000" in text]
        name = "preview at another sample rate" + (", tolerance mode" if tolerance else "")
        checker.expect(name, bool(named), "accepted although the sample rates differ")


def resample_tolerance_checks(work: Path, base: Path, candidate: Path, checker: Checker) -> None:
    """The CI mode relaxes only cases where the base actually resampled audio."""
    root = work / "resample_tolerance"
    old = shutil.copytree(base, root / "base")
    new = shutil.copytree(candidate, root / "candidate")
    output = new / "short" / "float.wav"
    rewrite(output, scale(1.000001))
    reports, _ = compare(old, new, resample_tolerance=True)
    checker.expect("native rate still requires a bitwise match", not reports["short"].ok)

    for folder in (old, new):
        add_resampling(folder / "short")
    reports, _ = compare(old, new, resample_tolerance=True)
    checker.expect("a rounding difference after resampling passes", reports["short"].ok, str(reports["short"].failures))
    reports, _ = compare(old, new)
    checker.expect("strict mode still checks resampled audio bit for bit", not reports["short"].ok)
    rewrite(output, scale(1.1))
    reports, _ = compare(old, new, resample_tolerance=True)
    checker.expect("a gain change after resampling fails", not reports["short"].ok)


def convolution_tolerance_checks(work: Path, base: Path, candidate: Path, checker: Checker) -> None:
    root = work / "convolution_tolerance"
    old = shutil.copytree(base, root / "base")
    new = shutil.copytree(candidate, root / "candidate")
    output = new / "short" / "pcm16.wav"

    def passes() -> bool:
        reports, overall = compare(old, new, resample_tolerance=True, convolution_tolerance=True)
        return overall.ok and reports["short"].ok

    def one_step(data: np.ndarray) -> np.ndarray:
        data[-1, 0] += 1
        return data

    rewrite(output, one_step)
    checker.expect("a single FFT still requires a bitwise match", not passes())
    add_log_line(old / "short" / "run.log", "The RMS coefficient is: -0.0000 dB")
    add_log_line(new / "short" / "run.log", "The RMS coefficient is: 0.0000 dB")
    # Extend the recording so that SciPy can split the convolution into blocks
    original = old / "short" / output.name
    rewrite(original, lambda data: np.tile(data, (20, 1)))
    shutil.copyfile(original, output)
    rewrite(output, one_step)
    checker.expect("one step and a signed zero in the RMS log after block convolution pass", passes())
    add_log_line(old / "short" / "run.log", "The RMS coefficient is: 0.0000 dB")
    add_log_line(new / "short" / "run.log", "The RMS coefficient is: 0.0001 dB")
    checker.expect("a nonzero change in the RMS log fails", not passes())
    shutil.copyfile(old / "short" / "run.log", new / "short" / "run.log")
    rewrite(output, one_step)
    checker.expect("two steps fail even when the RMS difference is small", not passes())
    shutil.copyfile(original, output)
    rewrite(output, one_step)

    curve = new / "short" / "lowess_01_out.npy"
    change_array(curve, scale(1.000001))
    checker.expect("convolution does not relax the EQ comparison", not passes())
    shutil.copyfile(old / "short" / curve.name, curve)
    preview = new / "short" / "preview_result.mp3"
    with preview.open("ab") as stream:
        stream.write(b"\x00")
    checker.expect("convolution does not relax the preview comparison", not passes())
    shutil.copyfile(old / "short" / preview.name, preview)
    for folder in (old, new):
        log = folder / "short" / "run.log"
        log.write_text(log.read_text(encoding="utf-8").replace(CONVOLUTION_LINE, ""), encoding="utf-8")
    checker.expect("no convolution means no rounding allowance", not passes())


def compare_checks(work: Path, base: Path, candidate: Path, checker: Checker) -> None:
    # The stand always compares with its plan, so the checks know what each case must contain
    plan = {"short": next(case for case in load_cases(regress.CASES) if case.identifier == "short")}
    for number, (name, mutate, tolerance, must_pass) in enumerate(scenarios()):
        root = work / f"scenario_{number:02d}"
        old, new = root / "base" / "short", root / "candidate" / "short"
        shutil.copytree(base, old.parent)
        shutil.copytree(candidate, new.parent)
        mutate(old, new)
        reports, overall = compare(old.parent, new.parent, tolerance, keep_text, plan)
        problems = overall.failures + [failure for report in reports.values() for failure in report.failures]
        checker.expect(
            name, (not problems) == must_pass, "; ".join(problems)[:160] if problems else "passed although it must fail"
        )
    reports, overall = compare(work / "empty_1", work / "empty_2")
    checker.expect("no cases at all", not overall.ok and not reports)
    reports, overall = compare(base, work / "nowhere")
    checker.expect("candidate folder does not exist", bool(overall.failures))
    for name, expected in (("exit code 0 on identical runs", 0), ("exit code 1 on a difference", 1)):
        root = work / f"cli_{expected}"
        shutil.copytree(base, root / "base")
        shutil.copytree(candidate, root / "candidate")
        if expected:
            (root / "candidate" / "short" / "pcm16.wav").unlink()
        result = subprocess.run(
            [sys.executable, str(HERE / "compare.py"), str(root / "base"), str(root / "candidate")], capture_output=True
        )
        checker.expect(name, result.returncode == expected, f"got {result.returncode}")


def own_checks(work: Path, checker: Checker) -> None:
    audio = work / "own-audio"
    synthetic.generate(audio, {"t_elec60_44100.wav", "r_elec60_44100.wav"})
    evil = "Cyrillic имя's (тест).wav"
    good = '[[case]]\nid = "My Private Name"\ntarget = "a.wav"\nreference = "b.wav"\n'

    def folder(name: str, text: str, files: dict[str, str]) -> Path:
        place = work / f"own-{name}"
        place.mkdir()
        for source, target in files.items():
            shutil.copyfile(audio / source, place / target)
        (place / "cases.toml").write_text(text, encoding="utf-8")
        return place

    def refuses(name: str, place: Path, private: str = "") -> None:
        try:
            regress.load_own(place)
        except StandError as error:
            checker.expect(name, not private or private not in str(error), str(error))
        else:
            checker.expect(name, False, "accepted although it must be refused")

    a_b = {"t_elec60_44100.wav": "a.wav", "r_elec60_44100.wav": "b.wav"}
    place = folder("good", good + '[[case]]\ntarget = "b.wav"\nreference = "a.wav"\n', a_b)
    cases, hide = regress.load_own(place)
    checker.expect("own: a good folder loads", len(cases) == 2 and hide("a.wav") == "own_file_01")
    checker.expect("own: ids from the file are never shown", display_ids(cases, "own") == ["own_01", "own_02"])
    (place / "a.wav.pkf").write_bytes(b"peak file of an audio editor")
    (place / "notes.txt").write_text("not audio")
    checker.expect("own: files that are not audio are ignored", len(regress.load_own(place)[0]) == 2)
    refuses(
        "own: audio file that belongs to no case",
        folder("unused", good, {**a_b, "t_elec60_44100.wav": "Secret Track.wav"}),
        "Secret Track",
    )
    refuses("own: named file is missing", folder("missing", good, {"t_elec60_44100.wav": "a.wav"}), "b.wav")
    refuses("own: broken cases.toml", folder("broken", "[[case]\ntarget = ", a_b))
    refuses("own: no cases", folder("none", "# nothing here\n", a_b))
    refuses("own: path outside the folder", folder("outside", good.replace("a.wav", "../a.wav"), a_b), "../a.wav")
    refuses("own: unknown key", folder("unknown", good + "limiter = true\n", a_b))

    def leaked(place: Path, text: str) -> list[str]:
        # Only whole names count: a bare stem such as "target" also sits inside the library's word TARGET
        names = audio_files(place)
        secrets = [str(place), place.as_posix(), *names, "My Private Name"]
        return [secret for secret in secrets if secret in text]

    broken = folder(
        "error-text",
        f'[[case]]\nid = "My Private Name"\ntarget = "{evil}"\nreference = "b.wav"\n',
        {**a_b, "t_elec60_44100.wav": evil},
    )
    (broken / evil).write_bytes(b"not audio at all")

    first, second = "Песня номер один (мастер).wav", "Песня номер два's FINAL.wav"
    fine = folder(
        "success",
        f'[[case]]\nid = "Secret Id"\ntarget = "{first}"\nreference = "{second}"\n',
        {"t_elec60_44100.wav": first, "r_elec60_44100.wav": second},
    )
    for label, place, status in (("after an error", broken, "ERROR"), ("after a good run", fine, "OK")):
        out = work / f"own-run-{status}" / "own_01"
        console = run_case(place / "cases.toml", place, 1, out, "own_01", own=place)
        meta_text = (out / "meta.json").read_text(encoding="utf-8")
        log_text = (out / "run.log").read_text(encoding="utf-8")
        meta = json.loads(meta_text)
        checker.expect(f"own: {label} the status is {status}", meta["status"] == status, str(meta["status"]))
        checker.expect(f"own: {label} the report says own_01", meta["case"] == "own_01")
        for where, text in (("console", console), ("run.log", log_text), ("meta.json", meta_text)):
            found = leaked(place, text)
            checker.expect(
                f"own: {label} no track name or folder path reaches the {where}",
                not found,
                found[0] if found else "",
            )
    out = work / "own-run-OK" / "own_01"
    (out / "pcm16.wav").write_bytes(b"")
    checker.expect("own: an unreadable result fails the case", not compare(out.parent, out.parent)[0]["own_01"].ok)

    # Hiding target.wav must leave preview_target.mp3 and the word TARGET intact
    plain = folder(
        "plain-names",
        '[[case]]\ntarget = "target.wav"\nreference = "reference.wav"\n',
        {"t_elec60_44100.wav": "target.wav", "r_elec60_44100.wav": "reference.wav"},
    )
    root = work / "own-run-plain"
    console = run_case(plain / "cases.toml", plain, 1, root / "own_01", "own_01", own=plain)
    meta_text = (root / "own_01" / "meta.json").read_text(encoding="utf-8")
    log_text = (root / "own_01" / "run.log").read_text(encoding="utf-8")
    checker.expect("own: tracks called target.wav and reference.wav run", json.loads(meta_text)["status"] == "OK")
    plain_cases, plain_hide = regress.load_own(plain)
    reports, overall = compare(root, root, False, plain_hide, {"own_01": plain_cases[0]})
    checker.expect(
        "own: their logs still name the result files and compare cleanly",
        reports["own_01"].ok and overall.ok,
        "; ".join(reports["own_01"].failures + overall.failures),
    )
    checker.expect(
        "own: the word TARGET and the name preview_target.mp3 survive the hiding",
        "Loading the TARGET file" in log_text and "preview_target.mp3" in log_text,
    )
    for where, text in (("console", console), ("run.log", log_text), ("meta.json", meta_text)):
        found = leaked(plain, text)
        checker.expect(f"own: with usual names nothing reaches the {where}", not found, found[0] if found else "")


def quick_checks(checker: Checker) -> None:
    """The quick mode is for iterations: the fast synthetic cases only; the full run comes before a hand-over."""
    cases = load_cases(regress.CASES)
    slow = {"normal_electronic", "normal_rock", "normal_acoustic", "long_15min"}

    def names(chosen: list[Case]) -> set[str]:
        return {case.identifier for case in chosen}

    cc0_names = {case.identifier for case in cases if case.identifier.startswith("cc0_")}
    checker.expect(
        "quick mode leaves out the slow cases and the CC0 cases",
        names(regress.select(cases, True, False)) == names(cases) - slow - cc0_names,
    )
    checker.expect(
        "the full run takes every synthetic case",
        names(regress.select(cases, False, False)) == names(cases) - cc0_names,
    )
    checker.expect(
        "with --cc0 the full run takes every case", names(regress.select(cases, False, True)) == names(cases)
    )
    cc0_case = Case("cc0_pair", "cc0/a.flac", ("cc0/b.flac",))
    checker.expect(
        "a CC0 case waits for --cc0",
        regress.select([cc0_case], False, False) == [] and regress.select([cc0_case], False, True) == [cc0_case],
    )
    checker.expect("the quick mode is synthetic only", regress.select([cc0_case], True, True) == [])
    # The list and the cases must agree before anything is downloaded
    tracks = tomllib.loads(regress.CC_TRACKS.read_text(encoding="utf-8"))["track"]
    listed = {f"cc0/{track['id']}{Path(urllib.parse.urlparse(track['url']).path).suffix}" for track in tracks}
    used = {file for case in cases if regress.is_cc0(case) for file in case.files}
    checker.expect(
        "every CC0 case file is a listed track and every listed track is used",
        bool(listed) and used == listed and len({track["id"] for track in tracks}) == len(tracks),
        f"listed but unused {sorted(listed - used)}, used but unlisted {sorted(used - listed)}",
    )


def limit_checks(work: Path, checker: Checker) -> None:
    """The limits are strict where the words say "below" and inclusive where they say "at most"."""
    report = Report()
    within_tolerance("x", -70.0, -70.0, 0.0, report)
    checker.expect("a difference of exactly -70 dB fails", bool(report.failures))
    report = Report()
    within_tolerance("x", -70.01, -70.01, 0.0, report)
    checker.expect("a difference just below -70 dB passes", report.ok)
    report = Report()
    within_tolerance("x", -80.0, -80.0, TRUE_PEAK_MAX_RISE_DB, report)
    checker.expect("a true peak rise of exactly the allowed maximum passes", report.ok, "; ".join(report.failures))
    report = Report()
    within_tolerance("x", -80.0, -80.0, TRUE_PEAK_MAX_RISE_DB + 0.001, report)
    checker.expect("a true peak rise just above the allowed maximum fails", bool(report.failures))
    curve = np.linspace(0.5, 2.0, 64)
    old, new = work / "limit_old.npy", work / "limit_new.npy"
    for factor, name, must_pass in (
        (10 ** (EQ_MAX_DIFF_DB / 20), "an EQ curve moved by exactly 0.05 dB passes", True),
        (10 ** (0.06 / 20), "an EQ curve moved by 0.06 dB fails", False),
    ):
        np.save(old, curve, allow_pickle=False)
        np.save(new, curve * factor, allow_pickle=False)
        report = Report()
        check_array("lowess_01_out.npy", old, new, 44100, True, report)
        checker.expect(name, report.ok == must_pass, "; ".join(report.failures))
    printed = io.StringIO()
    with contextlib.redirect_stdout(printed):
        verdict = show({"short": Report()}, Report(failures=["lost: planned, but did not run on both sides"]))
    checker.expect(
        "the summary counts the errors outside the cases",
        verdict is False and "1 error outside the cases" in printed.getvalue(),
        printed.getvalue().strip().splitlines()[-1] if printed.getvalue() else "nothing printed",
    )


def limiter_checks(checker: Checker) -> None:
    bypass = Case("quiet", "target", ("reference",), limiter_used=False)
    checker.expect("bypass requires a recorded check", "limiter_used" in bypass.expected_checks())
    checker.expect("limiter active", limiter_state([LIMITER_STARTED, LIMITER_APPLIED]) is True)
    checker.expect("limiter bypassed", limiter_state([LIMITER_STARTED, LIMITER_NOT_NEEDED]) is False)
    checker.expect("incomplete limiter log", limiter_state([LIMITER_STARTED]) is None)
    checker.expect(
        "contradictory limiter log", limiter_state([LIMITER_STARTED, LIMITER_APPLIED, LIMITER_NOT_NEEDED]) is None
    )


def hook_checks(checker: Checker) -> None:
    """Inspect Matchering's inputs and outputs even when the underlying DSP library changes."""
    import matchering as mg
    import matchering.dsp as dsp
    import matchering.stage_helpers.match_frequencies as match_frequencies

    spies = Spies()
    spies.install()
    try:
        match_frequencies.smooth_lowess(np.arange(8.0), 0.5, 0, 0.0)
        dsp.smooth_lowess(np.arange(8.0), 0.5, 0, 0.0)
        checker.expect("hooks: LOWESS is seen from every module of the library that calls it", len(spies.lowess) == 2)
        stereo = np.linspace(-0.5, 0.5, 4800)[:, None].repeat(2, axis=1)
        resampled, rate = mg.checker.check(stereo, 48000, mg.Config(), "target")
        checker.expect(
            "hooks: the resampler is seen through the library's own function",
            len(spies.resampled) == 1 and spies.resampled[0].shape == resampled.shape and rate == 44100,
        )
        for attribute, value in (("lowess_hooks", 2), ("resample_hooks", 1)):
            checker.expect(
                f"hooks: {attribute} is {value}", getattr(spies, attribute) == value, str(getattr(spies, attribute))
            )
    finally:
        spies.restore()
    smooth = dsp.smooth_lowess
    match_frequencies.smooth_lowess(np.arange(8.0), 0.5, 0, 0.0)
    checker.expect(
        "hooks: everything is back in place afterwards",
        dsp.smooth_lowess is smooth and vars(dsp).get("smooth_lowess") is smooth,
    )


def plan_checks(work: Path, base: Path, candidate: Path, checker: Checker) -> None:
    """Detect missing cases even when both sides skip them."""
    short = next(case for case in load_cases(regress.CASES) if case.identifier == "short")
    _, overall = compare(base, candidate, False, keep_text, {"short": short, "lost": Case("lost", "x", ("y",))})
    checker.expect(
        "a planned case that did not run on either side",
        any("lost" in failure for failure in overall.failures) and not overall.ok,
        "passed although a planned case is missing",
    )
    _, overall = compare(base, candidate, False, keep_text, {"other": short})
    checker.expect("a case that ran but was not planned", not overall.ok, "passed although it was not planned")
    _, overall = compare(base, candidate, False, keep_text, {})
    checker.expect("an empty plan", not overall.ok, "passed although nothing was planned")
    # A runner that crashed leaves no folder; the side must say so instead of staying silent
    out = work / "crashed"
    problems = regress.run_side(
        Path(sys.executable),
        None,
        regress.CASES,
        work / "audio",
        [(99, "nowhere")],
        out,
        keep_text,
        None,
        work / "pycache",
    )
    checker.expect(
        "a job whose runner crashed is reported", len(problems) == 1 and not out.exists(), "; ".join(problems)
    )
    for number, (name, text) in enumerate(
        (
            (
                "ids that differ only in case",
                '[[case]]\nid = "short"\ntarget = "a.wav"\nreference = "b.wav"\n'
                '[[case]]\nid = "SHORT"\ntarget = "c.wav"\nreference = "d.wav"\n',
            ),
            ("an id with a path separator", '[[case]]\nid = "a/b"\ntarget = "a.wav"\nreference = "b.wav"\n'),
            ("an id that climbs up", '[[case]]\nid = ".."\ntarget = "a.wav"\nreference = "b.wav"\n'),
        )
    ):
        path = work / f"ids_{number}.toml"
        path.write_text(text, encoding="utf-8")
        try:
            load_cases(path)
        except StandError:
            checker.expect(f"ids: {name} are refused", True)
        else:
            checker.expect(f"ids: {name} are refused", False, "accepted")


def cc0_checks(work: Path, checker: Checker) -> None:
    source = work / "cc0-source"
    synthetic.generate(source, {"r_elec60_44100.wav"})
    track = source / "r_elec60_44100.wav"
    digest = synthetic.sha256(track)
    audio, listing = work / "cc0-audio", work / "cc_tracks.toml"
    saved = regress.CC_TRACKS
    regress.CC_TRACKS = listing

    def tracks(url: str, sha256: str, extra: str = "") -> tuple[bool, str]:
        listing.write_text(
            f'[[track]]\nid = "cc0_01"\ntitle = "Test"\nurl = "{url}"\nlicense = "CC0-1.0"\n'
            f'license_url = "https://example.org/track"\nsha256 = "{sha256}"\n{extra}',
            encoding="utf-8",
        )
        return regress.prepare_cc0(audio)

    try:
        checker.expect(
            "cc0: a listed track is downloaded and checked", tracks(track.as_uri(), digest) == (True, "1 track")
        )
        cached = audio / "cc0" / "cc0_01.wav"
        checker.expect(
            "cc0: the track lies in the audio folder", cached.is_file() and synthetic.sha256(cached) == digest
        )
        cached.write_bytes(b"a broken copy")
        checker.expect(
            "cc0: a broken copy is downloaded again",
            tracks(track.as_uri(), digest)[0] and synthetic.sha256(cached) == digest,
        )
        checker.expect("cc0: another hash in the list refuses the track", not tracks(track.as_uri(), "0" * 64)[0])
        cached.unlink()
        checker.expect(
            "cc0: a dead link switches CC0 off", not tracks(track.with_name("nowhere.wav").as_uri(), digest)[0]
        )
        seen: list[dict] = []

        def offline(request, timeout):
            seen.append(dict(request.header_items()))
            raise OSError("offline")

        with patch.object(regress.urllib.request, "urlopen", offline):
            tracks(track.as_uri(), digest)
            tracks(track.as_uri(), digest, 'referer = "https://example.org/"\n')
        checker.expect(
            "cc0: no referer unless the track asks for it",
            [headers.get("Referer") for headers in seen] == [None, "https://example.org/"],
        )
        checker.expect(
            "cc0: the stand says who it is", all(headers["User-agent"] == regress.USER_AGENT for headers in seen)
        )

        class BrokenResponse:
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def read(self):
                raise http.client.IncompleteRead(b"half a track", 1000)

        with patch.object(regress.urllib.request, "urlopen", lambda request, timeout: BrokenResponse()):
            cached.unlink(missing_ok=True)
            dropped = tracks(track.as_uri(), digest)
        checker.expect(
            "cc0: a download that drops halfway only turns CC0 off",
            dropped == (False, "cannot download cc0_01 (IncompleteRead)"),
            str(dropped),
        )
        checker.expect("cc0: nothing half downloaded is kept", not cached.exists())
        with patch.object(regress, "prepare_cc0", lambda audio: (False, "cannot download cc0_01 (IncompleteRead)")):
            optional = regress.use_cc0(audio, wanted=True, required=False)
            try:
                regress.use_cc0(audio, wanted=True, required=True)
                refused = False
            except StandError:
                refused = True
            checker.expect("cc0: with --cc0 a failed download lets the stand go on", optional[0] is False)
            checker.expect("cc0: with --require-cc0 a failed download stops the stand", refused)
        listing.write_text("# no tracks\n", encoding="utf-8")
        checker.expect(
            "cc0: an empty list switches CC0 off",
            regress.prepare_cc0(audio) == (False, "no tracks listed in cc_tracks.toml"),
        )
    finally:
        regress.CC_TRACKS = saved
    checker.expect("cc0: cases under cc0/ are recognised", regress.is_cc0(Case("x", "cc0/a.wav", ("synthetic/b.wav",))))


def main() -> int:
    checker = Checker()
    work = Path(tempfile.mkdtemp(prefix="matchering-selftest-"))
    try:
        base, candidate = golden(work)
        reports, overall = compare(base, candidate)
        checker.expect(
            "two runs in one environment are identical",
            overall.ok and all(report.ok for report in reports.values()),
            "; ".join(failure for report in reports.values() for failure in report.failures)[:160],
        )
        compare_checks(work, base, candidate, checker)
        resample_tolerance_checks(work, base, candidate, checker)
        convolution_tolerance_checks(work, base, candidate, checker)
        preview_rate_checks(work, checker)
        own_checks(work, checker)
        cc0_checks(work, checker)
        plan_checks(work, base, candidate, checker)
        limiter_checks(checker)
        hook_checks(checker)
        quick_checks(checker)
        limit_checks(work, checker)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    print(f"{checker.total} checks, {checker.failed} failed")
    return 1 if checker.failed else 0


if __name__ == "__main__":
    sys.exit(main())
