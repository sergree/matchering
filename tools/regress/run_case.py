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

# Cases in the current environment, all in one process. Per case it writes a new folder:
#   the result files, run.log, meta.json, and what goes in and out of the
#   library's LOWESS and resampler (lowess_NN_in.npy, lowess_NN_out.npy, resample_NN.npy).
# With --own, names of the own tracks never reach the log, meta.json or the console.

import argparse
import inspect
import json
import re
import sys
import time
from collections.abc import Callable
from pathlib import Path

import numpy as np
import soundfile as sf

import matchering as mg
import matchering.checker
import matchering.dsp
from common import (
    FIR_LINE,
    IDENTIFIER,
    OUTPUTS,
    PREVIEWS,
    RESAMPLING_LINE,
    RESULTS,
    Case,
    StandError,
    force_ffmpeg,
    hide_output_paths,
    keep_text,
    limiter_state,
    load_cases,
    own_redactor,
)

PREVIEW_LINE = re.compile(r"The best part to preview: (\S+ - \S+)")
# A private function of the checker; it resamples when the rates differ
RESAMPLER = "__check_sample_rate"


class Spies:
    """Record what goes in and out of two functions of the library itself. Hooking the
    library and not statsmodels or resampy means a new LOWESS or a new resampler
    inside those functions is still seen, with the same arrays on both sides."""

    def __init__(self) -> None:
        self.lowess: list[tuple[np.ndarray, np.ndarray]] = []
        self.resampled: list[np.ndarray] = []
        self.lowess_hooks = 0
        self.resample_hooks = 0
        self.undo: list[Callable[[], None]] = []

    def _replace(self, attribute: str, original: object, replacement) -> int:
        """Point every module of the library that holds `original` under this name at `replacement`."""
        hooks = 0
        for name, module in list(sys.modules.items()):
            if name.startswith("matchering") and vars(module).get(attribute) is original:
                setattr(module, attribute, replacement)
                self.undo.append(lambda module=module: setattr(module, attribute, original))
                hooks += 1
        return hooks

    def install(self) -> None:
        smooth = matchering.dsp.smooth_lowess

        def lowess(array, *args, **kwargs):
            result = smooth(array, *args, **kwargs)
            self.lowess.append((np.array(array, dtype=np.float64), np.array(result, dtype=np.float64)))
            return result

        original = vars(matchering.checker).get(RESAMPLER)

        def resample(array, sample_rate, required, *args, **kwargs):
            assert original is not None
            result = original(array, sample_rate, required, *args, **kwargs)
            if sample_rate != required:
                self.resampled.append(np.array(result[0], dtype=np.float64, copy=True))
            return result

        self.lowess_hooks = self._replace("smooth_lowess", smooth, lowess)
        self.resample_hooks = self._replace(RESAMPLER, original, resample) if original is not None else 0

    def restore(self) -> None:
        while self.undo:
            self.undo.pop()()

    def save(self, out: Path) -> None:
        for number, (into, out_of) in enumerate(self.lowess, 1):
            np.save(out / f"lowess_{number:02d}_in.npy", into, allow_pickle=False)
            np.save(out / f"lowess_{number:02d}_out.npy", out_of, allow_pickle=False)
        for number, data in enumerate(self.resampled, 1):
            np.save(out / f"resample_{number:02d}.npy", data, allow_pickle=False)


def file_facts(path: Path) -> dict | None:
    if not path.is_file():
        return None
    info = sf.info(str(path))
    return {
        "format": info.format,
        "subtype": info.subtype,
        "samplerate": info.samplerate,
        "channels": info.channels,
        "frames": info.frames,
    }


def input_subtype(path: Path) -> str | None:
    try:
        return sf.info(str(path)).subtype
    except RuntimeError:
        # Only FFmpeg could read this track
        return None


def run_one(case: Case, shown: str, audio: Path, out: Path, hide: Callable[[str], str]) -> None:
    if out.exists() and any(out.iterdir()):
        raise StandError("the output folder is not empty: stale files would pass for results")
    out.mkdir(parents=True, exist_ok=True)

    lines: list[str] = []
    spies = Spies()
    spies.install()
    undo_ffmpeg = force_ffmpeg() if case.force_ffmpeg else None

    def collect(*parts) -> None:
        # The library hands exception objects to the debug handler as well
        # Output paths go first: an own track may be called like a result file, and the stand's own
        # names must survive the hiding of the own ones
        lines.append(hide(hide_output_paths(" ".join(str(part) for part in parts))))

    mg.log(default_handler=collect, show_codes=True)
    # Match the undithered output of 2.0.6, which has no dither argument
    options = {"dither": False} if "dither" in inspect.signature(mg.Result).parameters else {}
    results = [
        mg.Result(str(out / name), subtype, use_limiter=use_limiter, normalize=normalize, **options)
        for name, subtype, use_limiter, normalize in RESULTS
    ]
    reference = [str(audio / name) for name in case.references]
    started = time.perf_counter()
    try:
        mg.process(
            target=str(audio / case.target),
            reference=reference[0] if len(reference) == 1 else reference,
            results=results,
            preview_target=mg.Result(str(out / PREVIEWS[0]), "MPEG_LAYER_III", **options),
            preview_result=mg.Result(str(out / PREVIEWS[1]), "MPEG_LAYER_III", **options),
        )
        status, error = "OK", None
    except Exception as exc:
        status, error = "ERROR", hide(f"{type(exc).__name__}: {exc}")
    finally:
        seconds = round(time.perf_counter() - started, 2)
        if undo_ffmpeg:
            undo_ffmpeg()
        spies.restore()

    text = "\n".join(lines)
    limited = limiter_state(lines)
    checks: dict[str, bool] = {}
    if status == "OK":
        checks["hooks_attached"] = spies.lowess_hooks > 0 and spies.resample_hooks > 0
        if case.limiter_used is not None:
            checks["limiter_used"] = limited is case.limiter_used
        for number, needle in enumerate(case.log_contains, 1):
            checks[f"log_contains_{number}"] = needle in text
        lowess = sum(FIR_LINE in line for line in lines)
        resampled = sum(RESAMPLING_LINE in line for line in lines)
        checks["lowess_seen"] = len(spies.lowess) == lowess and lowess > 0
        checks["resample_seen"] = len(spies.resampled) == resampled
        spies.save(out)
    window = PREVIEW_LINE.search(text)
    meta = {
        "case": shown,
        "status": status,
        "error": error,
        "seconds": seconds,
        "version": getattr(mg, "__version__", None),
        "package": str(Path(mg.__file__).resolve().parent),
        "input_subtypes": [input_subtype(audio / name) for name in case.files] if status == "OK" else [],
        "checks": checks,
        "files": {name: facts for name in OUTPUTS if (facts := file_facts(out / name)) is not None},
        "lowess_calls": len(spies.lowess),
        "resample_calls": len(spies.resampled),
        "limiter_needed": status == "OK" and limited is True,
        "preview_window": window.group(1) if window else None,
    }
    (out / "run.log").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    (out / "meta.json").write_text(json.dumps(meta, indent=1), encoding="utf-8", newline="\n")
    print(hide(f"{shown}: {status}" + (f" ({seconds} s)" if status == "OK" else f" {error}")), flush=True)


def main() -> int:
    # All the cases of one side run in this one process: importing the library costs seconds,
    # and paying it for every case again would be most of the time of a run
    parser = argparse.ArgumentParser(description="Run cases of the regression stand in this environment.")
    parser.add_argument("--cases", type=Path, required=True)
    parser.add_argument("--audio", type=Path, required=True, help="the folder the case paths are relative to")
    parser.add_argument(
        "--jobs", type=Path, required=True, help="a JSON file: pairs of the case number and its name in the report"
    )
    parser.add_argument("--out", type=Path, required=True, help="a new or empty folder; one subfolder per case")
    parser.add_argument("--own", type=Path, help="the folder of private tracks: its path and file names are hidden")
    args = parser.parse_args()
    cases = load_cases(args.cases, folder_names=args.own is None)
    jobs = json.loads(args.jobs.read_text(encoding="utf-8"))
    if (
        not isinstance(jobs, list)
        or not jobs
        or not all(
            isinstance(job, list) and len(job) == 2 and isinstance(job[0], int) and isinstance(job[1], str)
            for job in jobs
        )
    ):
        raise StandError("the jobs file must hold pairs: the number of the case and its name in the report")
    failed = 0
    for index, shown in jobs:
        try:
            if not 1 <= index <= len(cases):
                raise StandError(f"case {index} of {len(cases)} does not exist")
            case = cases[index - 1]
            if not IDENTIFIER.match(shown):
                raise StandError("the name in the report must be one plain folder name")
            run_one(case, shown, args.audio, args.out / shown, own_redactor(args.own, cases) if args.own else keep_text)
        except StandError as error:
            # One case that cannot start must not stop the others
            failed += 1
            print(f"{shown}: RUNNER ERROR {error}", flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except StandError as stand_error:
        print(f"ERROR: {stand_error}")
        sys.exit(2)
