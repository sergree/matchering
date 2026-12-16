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

# Benchmark the installed version of Matchering on the synthetic regression
# cases and a five-minute excerpt, with and without previews. The mp3_ffmpeg
# case forces FFmpeg decoding. Install soundfile and psutil before running.
#   python tools/measure/baseline.py --audio <folder> [--repeat 5] [--out tools/measure/BASELINE.md]

import argparse
import importlib.metadata
import json
import platform
import statistics
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from datetime import date
from pathlib import Path

import soundfile as sf

HERE = Path(__file__).resolve().parent
REGRESS = HERE.parent / "regress"
sys.path.insert(0, str(REGRESS))

from common import StandError, load_cases  # noqa: E402

STAGES = {
    "startup": "startup",
    "2003": "loading",
    "2004": "levels",
    "2005": "frequencies",
    "2006": "correcting",
    "2007": "finalizing",
    "2008": "exporting",
    "2009": "previews",
    "2010": "completed",
}
COLUMNS = ("2003", "2004", "2005", "2006", "2007", "2008", "2009")
PACKAGES = ("numpy", "scipy", "soundfile", "resampy", "statsmodels", "psutil")
LONG_CASE = "long_15min"
FIVE_MINUTES = "long_5min"


def measure(
    name: str,
    target: Path,
    reference: Path,
    preview: bool,
    repeat: int,
    expect: Sequence[str] = (),
    force_ffmpeg: bool = False,
) -> dict:
    label = f"{name}{' with previews' if preview else ''}"
    with tempfile.TemporaryDirectory(prefix="matchering-measure-") as out:
        command = [
            sys.executable,
            str(HERE / "measure.py"),
            "--case",
            name,
            "--target",
            str(target),
            "--reference",
            str(reference),
            "--out",
            out,
        ]
        command += ["--preview"] if preview else []
        command += ["--force-ffmpeg"] if force_ffmpeg else []
        for line in expect:
            command += ["--expect", line]
        runs = []
        for _ in range(repeat):
            result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace")
            line = next((row for row in result.stdout.splitlines() if row.startswith("RESULT ")), None)
            if line is None:
                raise StandError(f"{label}: measure.py printed nothing\n{result.stderr[-400:]}")
            run = json.loads(line[len("RESULT ") :])
            if run["error"] or result.returncode:
                reason = run["error"] or f"measure.py exited with status {result.returncode}"
                raise StandError(f"{label}, run {len(runs) + 1} of {repeat}: {reason}")
            runs.append(run)
            print(f"  {run['wall_s']} s, {run['peak_commit_gb']} GiB committed", flush=True)
    # Use the run closest to the median for stage timings and all runs for memory peaks.
    median = statistics.median(run["wall_s"] for run in runs)
    middle = min(runs, key=lambda row: abs(row["wall_s"] - median))
    row = dict(middle)
    row["wall_s"] = median
    row["peak_rss_gb"] = max(run["peak_rss_gb"] for run in runs)
    row["peak_commit_gb"] = max(run["peak_commit_gb"] for run in runs)
    row["stages"] = {
        code: peak
        | {
            "max_rss_gb": max(run["stages"].get(code, peak)["max_rss_gb"] for run in runs),
            "max_commit_gb": max(run["stages"].get(code, peak)["max_commit_gb"] for run in runs),
        }
        for code, peak in middle["stages"].items()
    }
    return row


def cut_five_minutes(source: Path, target: Path) -> Path:
    data, sample_rate = sf.read(source, frames=5 * 60 * 44100, always_2d=True, dtype="int16")
    sf.write(target, data, sample_rate, subtype="PCM_16")
    return target


def heaviest(stages: dict) -> str:
    code = max(stages, key=lambda code: stages[code]["max_commit_gb"])
    return f"{STAGES.get(code, code)} ({stages[code]['max_commit_gb']:.2f})"


def memory_kind(rows: list[dict]) -> str:
    if all(row["peak_source"] == "os" for row in rows):
        return "Windows reports peak committed memory (commit) and peak working set (RSS) for each process."
    return (
        "This system reports no process peaks. We sample resident memory (RSS) and virtual memory "
        "(shown in the commit column) every 50 ms."
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Measure elapsed time and peak memory use.")
    parser.add_argument("--audio", type=Path, required=True, help="directory containing the regression test audio")
    parser.add_argument("--cases", type=Path, default=REGRESS / "cases.toml")
    parser.add_argument("--out", type=Path, default=HERE / "BASELINE.md")
    parser.add_argument("--only", help="comma-separated case IDs to measure")
    parser.add_argument(
        "--repeat",
        type=int,
        default=1,
        help="number of runs per case and preview setting",
    )
    args = parser.parse_args()
    if args.repeat < 1:
        raise StandError("--repeat must be 1 or more")
    audio = args.audio.resolve()
    if not (audio / "synthetic").is_dir():
        raise StandError(f"no synthetic audio in {audio}: run tools/regress/regress.py once")
    every = load_cases(args.cases)
    wanted = set(args.only.split(",")) if args.only else None
    cases = [case for case in every if wanted is None or case.identifier in wanted]
    long_case = next((case for case in every if case.identifier == LONG_CASE), None)
    five_minutes = long_case is not None and (wanted is None or FIVE_MINUTES in wanted)
    # Synthetic tracks cover the durations and formats we need. Skip cases that require a download.
    downloaded = [case for case in cases if any(file.startswith("cc0/") for file in case.files)]
    if downloaded:
        print(f"not measured, CC0: {', '.join(case.identifier for case in downloaded)}", flush=True)
    cases = [case for case in cases if case not in downloaded]
    if not cases and not five_minutes:
        raise StandError("no cases to measure")

    rows = []
    for case in cases:
        for preview in (False, True):
            print(f"{case.identifier}{', previews' if preview else ''}...", flush=True)
            rows.append(
                measure(
                    case.identifier,
                    audio / case.target,
                    audio / case.references[0],
                    preview,
                    args.repeat,
                    case.log_contains,
                    case.force_ffmpeg,
                )
            )
    if five_minutes:
        # The regression suite has four- and fifteen-minute targets. Add a five-minute case.
        with tempfile.TemporaryDirectory(prefix="matchering-five-") as folder:
            target = cut_five_minutes(audio / long_case.target, Path(folder) / "t_5min_44100.wav")
            for preview in (False, True):
                print(f"{FIVE_MINUTES}{', previews' if preview else ''}...", flush=True)
                rows.append(measure(FIVE_MINUTES, target, audio / long_case.references[0], preview, args.repeat))

    def version(name: str) -> str:
        return importlib.metadata.version(name)

    through_ffmpeg = [row for row in rows if row.get("ffmpeg")]
    lines = [
        "# Processing time and peak memory",
        "",
        f"Matchering {rows[0]['version']}, {date.today().isoformat()}. "
        "Each run uses a fresh process, the default `Config`, and one 16-bit WAV output.",
        "",
        "- " + ", ".join(f"{name} {version(name)}" for name in PACKAGES),
        f"- {platform.system()} {platform.release()}, Python {platform.python_version()}",
        f"- {memory_kind(rows)}",
        "- We sample memory every 50 ms and at stage boundaries. Stage peaks may miss brief spikes.",
        (
            f"- Each row shows the median elapsed time and highest memory peaks across {args.repeat} runs. "
            "Stage timings come from the run closest to the median."
            if args.repeat > 1
            else "- Each row represents one run."
        ),
    ]
    if five_minutes:
        lines.append(
            f"- `{FIVE_MINUTES}` uses the first five minutes of the target from `{LONG_CASE}` and the same reference."
        )
    lines += [
        "",
        "| Case | Previews | FFmpeg | Time (s) | Peak RSS (GiB) | Peak commit (GiB) | "
        "Stage with highest sampled commit (GiB) | Limiter active |",
        "|---|---|---|---:|---:|---:|---|---|",
    ]
    lines.extend(
        f"| {row['case']} | {'yes' if row['preview'] else 'no'} | {'yes' if row.get('ffmpeg') else 'no'} | "
        f"{row['wall_s']} | {row['peak_rss_gb']} | {row['peak_commit_gb']} | "
        f"{heaviest(row['stages'])} | {row['limiter']} |"
        for row in rows
    )
    lines += ["", "## Peak commit by stage (GiB)", ""]
    lines.append("| Case | Previews enabled | " + " | ".join(STAGES[code].capitalize() for code in COLUMNS) + " |")
    lines.append("|---|---|" + "---:|" * len(COLUMNS))
    for row in rows:
        cells = [f"{row['stages'][code]['max_commit_gb']:.2f}" if code in row["stages"] else "-" for code in COLUMNS]
        lines.append(f"| {row['case']} | {'yes' if row['preview'] else 'no'} | " + " | ".join(cells) + " |")
    lines += ["", "## Stage timings for the slowest case", ""]
    longest = max(rows, key=lambda row: row["wall_s"])
    lines += [
        f"`{longest['case']}`{' with previews' if longest['preview'] else ''}"
        f"{' using FFmpeg' if longest.get('ffmpeg') else ''}.",
        "",
        "| Stage | First sample (s) | Last sample (s) | Peak RSS (GiB) | Peak commit (GiB) |",
        "|---|---:|---:|---:|---:|",
    ]
    for code, peak in longest["stages"].items():
        lines.append(
            f"| {STAGES.get(code, code)} | {peak['first_s']} | {peak['last_s']} | "
            f"{peak['max_rss_gb']} | {peak['max_commit_gb']} |"
        )
    args.out.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {args.out}" + (f", {len(through_ffmpeg)} measurements through ffmpeg" if through_ffmpeg else ""))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except StandError as stand_error:
        print(f"ERROR: {stand_error}")
        sys.exit(2)
