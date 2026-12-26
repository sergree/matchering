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

# One Matchering job with a thread that watches the memory. Prints one JSON
# line: wall time, peak memory, and the peak of every stage.

import argparse
import json
import sys
import threading
import time
from pathlib import Path

import psutil

import matchering as mg

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "regress"))

from common import LIMITER_NOT_NEEDED, LIMITER_STARTED, force_ffmpeg

SAMPLE_SECONDS = 0.05
STAGE_CODES = {str(code) for code in range(2003, 2011)}


def commit_of(info) -> int:
    """Memory the system promised to the process: pagefile use on Windows, virtual size elsewhere."""
    return getattr(info, "pagefile", info.vms)


def main() -> int:
    parser = argparse.ArgumentParser(description="Measure wall time and peak memory of one Matchering job.")
    parser.add_argument("--case", required=True, help="a name for the report")
    parser.add_argument("--target", type=Path, required=True)
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True, help="a folder for the result files")
    parser.add_argument("--preview", action="store_true", help="also make the two previews")
    parser.add_argument(
        "--force-ffmpeg", action="store_true", help="read mp3 through ffmpeg, as the stand's mp3_ffmpeg case"
    )
    parser.add_argument("--expect", action="append", default=[], help="a line the debug log must contain; repeatable")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    undo_ffmpeg = force_ffmpeg() if args.force_ffmpeg else None

    proc = psutil.Process()
    started = time.perf_counter()
    samples: list[tuple[float, int, int, str]] = []
    debug_lines: list[str] = []
    state = {"stage": "startup", "limiter": "unknown"}
    stop = threading.Event()

    def watch() -> None:
        while not stop.is_set():
            info = proc.memory_info()
            samples.append((time.perf_counter() - started, info.rss, commit_of(info), state["stage"]))
            stop.wait(SAMPLE_SECONDS)

    def info(text) -> None:
        text = str(text)
        if text[:4] in STAGE_CODES:
            state["stage"] = text[:4]
        moment, now = time.perf_counter() - started, proc.memory_info()
        samples.append((moment, now.rss, commit_of(now), state["stage"]))

    def debug(text) -> None:
        # The library hands exception objects to the debug handler as well
        text = str(text)
        debug_lines.append(text)
        if LIMITER_STARTED in text:
            state["limiter"] = "yes"
        elif LIMITER_NOT_NEEDED in text:
            state["limiter"] = "no"

    mg.log(info_handler=info, warning_handler=info, debug_handler=debug, show_codes=True)
    watcher = threading.Thread(target=watch, daemon=True)
    watcher.start()
    results = [mg.pcm16(str(args.out / "result.wav"))]
    preview_target = mg.pcm16(str(args.out / "preview_target.flac")) if args.preview else None
    preview_result = mg.pcm16(str(args.out / "preview_result.flac")) if args.preview else None
    error = None
    try:
        mg.process(
            target=str(args.target),
            reference=str(args.reference),
            results=results,
            preview_target=preview_target,
            preview_result=preview_result,
        )
    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}"
    finally:
        if undo_ffmpeg:
            undo_ffmpeg()
    stop.set()
    watcher.join()
    wall = time.perf_counter() - started
    missing = [line for line in args.expect if not any(line in debug for debug in debug_lines)]
    if args.force_ffmpeg and not any("with ffmpeg" in line for line in debug_lines):
        missing.append("the forced way through ffmpeg")
    if missing and error is None:
        error = f"the debug log lacks {missing}"

    stages: dict[str, dict[str, float]] = {}
    for moment, rss, commit, stage in samples:
        peak = stages.setdefault(stage, {"max_rss": 0, "max_commit": 0, "first": moment, "last": moment})
        peak["max_rss"] = max(peak["max_rss"], rss)
        peak["max_commit"] = max(peak["max_commit"], commit)
        peak["last"] = moment
    final = proc.memory_info()
    # Windows reports the peaks itself; elsewhere the highest sample of the watcher is the best known value
    peak_rss = max([sample[1] for sample in samples] + [getattr(final, "peak_wset", 0)])
    peak_commit = max([sample[2] for sample in samples] + [getattr(final, "peak_pagefile", 0)])
    print(
        "RESULT "
        + json.dumps(
            {
                "case": args.case,
                "preview": args.preview,
                "ffmpeg": any("with ffmpeg" in line for line in debug_lines),
                "wall_s": round(wall, 1),
                "error": error,
                "limiter": state["limiter"],
                "version": getattr(mg, "__version__", None),
                "peak_rss_gb": round(peak_rss / 2**30, 2),
                "peak_commit_gb": round(peak_commit / 2**30, 2),
                "peak_source": "os" if hasattr(final, "peak_wset") else "sampler",
                "stages": {
                    code: {
                        "first_s": round(peak["first"], 1),
                        "last_s": round(peak["last"], 1),
                        "max_rss_gb": round(peak["max_rss"] / 2**30, 2),
                        "max_commit_gb": round(peak["max_commit"] / 2**30, 2),
                    }
                    for code, peak in stages.items()
                },
            }
        ),
        flush=True,
    )
    return 1 if error else 0


if __name__ == "__main__":
    raise SystemExit(main())
