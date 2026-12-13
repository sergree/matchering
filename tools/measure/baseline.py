# -*- coding: utf-8 -*-

"""
Matchering - Audio Matching and Mastering Python Library
Copyright (C) 2016-2022 Sergree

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

# Baseline numbers of the matchering that is installed here: wall time and peak
# memory for every case of the regression stand, with and without previews.
# A case is measured the way the stand runs it, the forced ffmpeg way included.
# Run it in an environment with that matchering and psutil:
#   python tools/measure/baseline.py --audio <folder> [--out tools/measure/BASELINE.md]

import argparse
import importlib.metadata
import json
import platform
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
REGRESS = HERE.parent / "regress"
sys.path.insert(0, str(REGRESS))

from common import Case, StandError, load_cases  # noqa: E402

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
PACKAGES = ("numpy", "scipy", "soundfile", "resampy", "statsmodels", "psutil")


def measure(case: Case, audio: Path, preview: bool) -> dict:
    with tempfile.TemporaryDirectory(prefix="matchering-measure-") as out:
        command = [
            sys.executable,
            str(HERE / "measure.py"),
            "--case",
            case.identifier,
            "--target",
            str(audio / case.target),
            "--reference",
            str(audio / case.references[0]),
            "--out",
            out,
        ]
        command += ["--preview"] if preview else []
        command += ["--force-ffmpeg"] if case.force_ffmpeg else []
        for line in case.log_contains:
            command += ["--expect", line]
        result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace")
    line = next((row for row in result.stdout.splitlines() if row.startswith("RESULT ")), None)
    if line is None:
        raise StandError(
            f"{case.identifier}{' with previews' if preview else ''}: measure.py printed nothing\n"
            f"{result.stderr[-400:]}"
        )
    return json.loads(line[len("RESULT ") :])


def heaviest(stages: dict) -> str:
    code = max(stages, key=lambda code: stages[code]["max_commit_gb"])
    return f"{STAGES.get(code, code)} ({stages[code]['max_commit_gb']:.2f})"


def memory_kind(rows: list[dict]) -> str:
    if all(row["peak_source"] == "os" for row in rows):
        return (
            "Commit is the memory the system promised to the process (peak pagefile use); RSS is what it held in RAM."
        )
    return (
        "Commit is the largest virtual memory size and RSS the largest resident size that the 50 ms watcher "
        "saw: this system reports no peaks of its own."
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Write the baseline of wall time and peak memory.")
    parser.add_argument("--audio", type=Path, required=True, help="the audio folder of the regression stand")
    parser.add_argument("--cases", type=Path, default=REGRESS / "cases.toml")
    parser.add_argument("--out", type=Path, default=HERE / "BASELINE.md")
    parser.add_argument("--only", help="measure just these case ids, separated by commas")
    args = parser.parse_args()
    audio = args.audio.resolve()
    if not (audio / "synthetic").is_dir():
        raise StandError(f"no synthetic audio in {audio}: run tools/regress/regress.py once")
    wanted = set(args.only.split(",")) if args.only else None
    cases = [case for case in load_cases(args.cases) if wanted is None or case.identifier in wanted]
    # The baseline is about length and format, and the synthetic cases cover those; CC0 needs a download
    downloaded = [case for case in cases if any(file.startswith("cc0/") for file in case.files)]
    if downloaded:
        print(f"not measured, CC0: {', '.join(case.identifier for case in downloaded)}", flush=True)
    cases = [case for case in cases if case not in downloaded]
    if not cases:
        raise StandError("no cases to measure")

    rows = []
    for case in cases:
        for preview in (False, True):
            print(f"{case.identifier}{', previews' if preview else ''}...", flush=True)
            rows.append(measure(case, audio, preview))
            print(f"  {rows[-1]['wall_s']} s, {rows[-1]['peak_commit_gb']} GB committed", flush=True)
            if rows[-1]["error"]:
                print(f"  ERROR {rows[-1]['error']}", flush=True)

    def version(name: str) -> str:
        return importlib.metadata.version(name)

    through_ffmpeg = [row for row in rows if row.get("ffmpeg")]
    lines = [
        "# Baseline: wall time and peak memory",
        "",
        f"matchering {rows[0]['version']} from this environment, {date.today().isoformat()}. "
        "One job per fresh process, default `Config`, one 16-bit result.",
        "",
        "- " + "; ".join(f"{name} {version(name)}" for name in PACKAGES),
        f"- {platform.system()} {platform.release()}, Python {platform.python_version()}",
        f"- {memory_kind(rows)}",
        "- One run per row: compare rows with each other, not with other machines.",
        "",
        "| Case | Previews | Through ffmpeg | Wall, s | Peak RSS, GB | Peak commit, GB | "
        "Heaviest stage (commit, GB) | Limiter needed |",
        "|---|---|---|---:|---:|---:|---|---|",
    ]
    for row in rows:
        lines.append(
            f"| {row['case']} | {'yes' if row['preview'] else 'no'} | {'yes' if row.get('ffmpeg') else 'no'} | "
            f"{row['wall_s']} | {row['peak_rss_gb']} | {row['peak_commit_gb']} | "
            f"{heaviest(row['stages'])} | {row['limiter']} |"
        )
    lines += ["", "## Stages of the longest case", ""]
    longest = max(rows, key=lambda row: row["wall_s"])
    lines += [
        f"`{longest['case']}`{' with previews' if longest['preview'] else ''}"
        f"{' through ffmpeg' if longest.get('ffmpeg') else ''}.",
        "",
        "| Stage | From, s | To, s | Max RSS, GB | Max commit, GB |",
        "|---|---:|---:|---:|---:|",
    ]
    for code, peak in longest["stages"].items():
        lines.append(
            f"| {STAGES.get(code, code)} | {peak['first_s']} | {peak['last_s']} | "
            f"{peak['max_rss_gb']} | {peak['max_commit_gb']} |"
        )
    # A half measured table would look like a complete one: on any error the previous file stays
    broken = [f"{row['case']}{', previews' if row['preview'] else ''}: {row['error']}" for row in rows if row["error"]]
    if broken:
        for problem in broken:
            print(f"ERROR {problem}")
        print(f"{args.out.name} left as it was")
        return 1
    args.out.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {args.out}" + (f", {len(through_ffmpeg)} measurements through ffmpeg" if through_ffmpeg else ""))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except StandError as stand_error:
        print(f"ERROR: {stand_error}")
        sys.exit(2)
