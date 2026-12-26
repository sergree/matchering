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

# The regression stand: the base matchering from PyPI against the working tree,
# with pinned versions of shared dependencies, on the same audio.
# Exit code 1 on any difference. Audio never enters git: synthetic files are
# written by synthetic.py, CC0 is downloaded only on request, own tracks stay local.

import argparse
import hashlib
import http.client
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import tomllib
import urllib.parse
import urllib.request
from collections.abc import Callable
from pathlib import Path

from common import (
    Case,
    StandError,
    add_tolerance_options,
    audio_files,
    display_ids,
    keep_text,
    load_cases,
    own_redactor,
    read_json,
)

try:
    from compare import case_dirs, compare, show
except ImportError as error:
    # The stand builds its own environments, but the comparison itself runs in the Python that starts it
    sys.exit(
        f"ERROR: this Python cannot import {error.name}. Start the stand with a Python that has numpy, "
        "soundfile and scipy, for example:\n"
        "       uv run --with numpy --with soundfile --with scipy python tools/regress/regress.py"
    )

HERE = Path(__file__).resolve().parent
CONSTRAINTS = HERE / "constraints.txt"
CASES = HERE / "cases.toml"
CC_TRACKS = HERE / "cc_tracks.toml"
DEPENDENCIES = ("numpy", "scipy", "soundfile")
DEFAULT_BASE = "matchering==2.0.6"
CC0_FOLDER = "cc0"
CC_TRACK_KEYS = {"id", "title", "url", "license", "license_url", "sha256", "referer"}
# Hosts such as Wikimedia want to know who downloads
USER_AGENT = "Matchering regression stand (https://github.com/sergree/matchering)"
RUNNER_ERROR = ": RUNNER ERROR "
VERSION = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*==[A-Za-z0-9][A-Za-z0-9.+!-]*$")


def run(command: list[str]) -> None:
    result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if result.returncode != 0:
        tail = "\n".join((result.stdout + result.stderr).strip().splitlines()[-10:])
        raise StandError(f"command failed with code {result.returncode}: {Path(command[0]).name} {command[1]}\n{tail}")


class Clock:
    """Prints how long each stage took."""

    def __init__(self) -> None:
        self.last = time.perf_counter()

    def lap(self, label: str) -> None:
        now = time.perf_counter()
        print(f"{label}: {now - self.last:.0f} s", flush=True)
        self.last = now


def venv_python(folder: Path) -> Path:
    return folder / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def make_venv(folder: Path, python: str, requirements: list[str], network: list[str]) -> Path:
    run(["uv", "venv", *network, "--python", python, str(folder)])
    run(
        [
            "uv",
            "pip",
            "install",
            *network,
            "--python",
            str(venv_python(folder)),
            "-c",
            str(CONSTRAINTS),
            *requirements,
            *DEPENDENCIES,
        ]
    )
    return venv_python(folder)


def package_source(repo: Path) -> Path:
    """The folder that holds the package: works for matchering/ and for src/matchering/."""
    for candidate in (repo / "src", repo):
        if (candidate / "matchering" / "__init__.py").is_file():
            return candidate
    raise StandError(f"no matchering package in {repo} (looked into src/ and into the root)")


def install_candidate(python: Path, repo: Path, network: list[str]) -> bool:
    """Once there is a pyproject.toml, the package reads its version from its own metadata.
    An editable install without dependencies gives it that metadata and keeps the working tree live."""
    if not (repo / "pyproject.toml").is_file():
        return False
    projects = [repo, *(p.parent for p in sorted((repo / "packages").glob("*/pyproject.toml")))]
    editable = [arg for path in projects for arg in ("--editable", str(path))]
    run(["uv", "pip", "install", *network, "--python", str(python), "--no-deps", *editable])
    return True


def prepare_cc0(audio: Path) -> tuple[bool, str]:
    """Download and check the CC0 tracks. False and the reason when they cannot be used."""
    entries = tomllib.loads(CC_TRACKS.read_text(encoding="utf-8")).get("track", [])
    if not entries:
        return False, "no tracks listed in cc_tracks.toml"
    for entry in entries:
        wrong = ({"id", "title", "url", "license", "license_url", "sha256"} - set(entry)) | (set(entry) - CC_TRACK_KEYS)
        if wrong:
            raise StandError(f"cc_tracks.toml, track {entry.get('id', '?')}: wrong keys {sorted(wrong)}")
    folder = audio / CC0_FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    for entry in entries:
        name = f"{entry['id']}{Path(urllib.parse.urlparse(entry['url']).path).suffix}"
        path = folder / name
        if path.is_file() and sha256(path) == entry["sha256"]:
            continue
        # Some hosts give the file only to a request that names one of their own pages (ccMixter does)
        headers = {"User-Agent": USER_AGENT}
        if entry.get("referer"):
            headers["Referer"] = entry["referer"]
        request = urllib.request.Request(entry["url"], headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                data = response.read()
        # A connection that drops while the body is read raises an HTTPException, not an OSError
        except (OSError, http.client.HTTPException) as error:
            return False, f"cannot download {entry['id']} ({error.__class__.__name__})"
        if hashlib.sha256(data).hexdigest() != entry["sha256"]:
            return False, f"{entry['id']} is not what cc_tracks.toml expects (sha256 differs)"
        path.write_bytes(data)
    return True, f"{len(entries)} track{'s' if len(entries) != 1 else ''}"


def use_cc0(audio: Path, wanted: bool, required: bool) -> tuple[bool, str]:
    """Download the CC0 tracks when asked. A failure only turns them off, unless they are required."""
    if not wanted:
        return False, "off by default, add --cc0"
    ok, note = prepare_cc0(audio)
    if not ok and required:
        raise StandError(f"CC0 cannot be used: {note}")
    return ok, note


def sha256(path: Path) -> str:
    with open(path, "rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def load_own(folder: Path) -> tuple[list[Case], Callable[[str], str]]:
    """Cases from a local folder. Every audio file must be used, every used file must be there.
    Messages name files by neutral ids, the missing ones included."""
    try:
        cases = load_cases(folder / "cases.toml", folder_names=False)
    except StandError as error:
        raise StandError(f"own: {error}") from None
    present = audio_files(folder)
    mentioned = {Path(file).name for case in cases for file in case.files}
    hide = own_redactor(folder, cases)
    for name in present:
        if name not in mentioned:
            raise StandError(f"own: {hide(name)} lies in the folder but belongs to no case")
    for number, case in enumerate(cases, 1):
        roles = [
            ("the target", case.target),
            *((f"reference {index}", file) for index, file in enumerate(case.references)),
        ]
        for role, file in roles:
            if not (folder / file).is_file():
                raise StandError(f"own, case {number}: {hide(Path(file).name)} ({role}) is missing")
    return cases, hide


def is_cc0(case: Case) -> bool:
    return any(file.startswith(CC0_FOLDER + "/") for file in case.files)


def select(cases: list[Case], quick: bool, cc0_ok: bool) -> list[Case]:
    """What a run executes: without CC0 its cases go. The quick mode takes fast synthetic cases only."""
    return [case for case in cases if not (quick and case.slow) and (not is_cc0(case) or (cc0_ok and not quick))]


def run_side(
    python: Path,
    path: Path | None,
    cases_file: Path,
    audio: Path,
    jobs: list[tuple[int, str]],
    out: Path,
    redact: Callable[[str], str],
    own: Path | None,
    cache: Path,
) -> list[str]:
    """Run every job of one side in one process. Returns what went wrong with jobs that did not finish."""
    # Bytecode goes to a cache folder and not into the working tree
    env = dict(os.environ, PYTHONPYCACHEPREFIX=str(cache), PYTHONUTF8="1")
    env.pop("PYTHONPATH", None)
    if path is not None:
        env["PYTHONPATH"] = str(path)
    listing = out.parent / f"jobs_{out.name}.json"
    listing.parent.mkdir(parents=True, exist_ok=True)
    listing.write_text(json.dumps(jobs), encoding="utf-8")
    command = [
        str(python),
        str(HERE / "run_case.py"),
        "--cases",
        str(cases_file),
        "--audio",
        str(audio),
        "--jobs",
        str(listing),
        "--out",
        str(out),
    ] + (["--own", str(own)] if own else [])
    problems: list[str] = []
    # The lines come as they are printed: a side takes minutes
    with subprocess.Popen(
        command,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
    ) as process:
        assert process.stdout is not None
        for line in process.stdout:
            line = line.rstrip()
            print(f"  {redact(line)}", flush=True)
            if RUNNER_ERROR in line:
                problems.append(redact(line))
        code = process.wait()
    if code != 0 and not problems:
        problems.append(f"the runner on this side exited with code {code}")
    named = {problem.split(":")[0] for problem in problems}
    problems += [
        f"{shown}: did not finish, there is no meta.json"
        for _, shown in jobs
        if not (out / shown / "meta.json").is_file() and shown not in named
    ]
    return problems


def foreign_packages(root: Path, expected: Path, side: str) -> list[str]:
    """A run that imported another matchering proves nothing."""
    problems = []
    for name, folder in case_dirs(root).items():
        package = Path((read_json(folder / "meta.json") or {}).get("package") or ".")
        if not package.is_relative_to(expected):
            problems.append(f"{name}: the {side} run imported matchering from {package}")
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(description="The regression stand of Matchering.")
    parser.add_argument("--base", default=DEFAULT_BASE, help=f"the matchering to compare with (default {DEFAULT_BASE})")
    parser.add_argument("--repo", type=Path, default=HERE.parent.parent, help="the working tree to check")
    parser.add_argument(
        "--audio-dir", type=Path, help="where synthetic and CC0 audio lives (default <repo>/.regress-audio)"
    )
    parser.add_argument("--python", default="3.12", help="Python for both environments")
    parser.add_argument("--own", type=Path, help="a local folder with cases.toml and your own tracks; shown as own_NN")
    add_tolerance_options(parser)
    parser.add_argument("--cc0", action="store_true", help="add the CC0 tracks; this needs the network")
    parser.add_argument(
        "--require-cc0", action="store_true", help="also with --cc0: fail when the tracks cannot be used"
    )
    parser.add_argument("--offline", action="store_true", help="forbid the network: uv may only use its cache")
    parser.add_argument("--quick", action="store_true", help="iterations: only the fast cases, without own tracks")
    parser.add_argument("--keep", action="store_true", help="keep the run folders, the processed own tracks included")
    args = parser.parse_args()
    if not VERSION.match(args.base):
        raise StandError("--base must look like matchering==2.0.6")
    if shutil.which("uv") is None:
        raise StandError("uv is not installed: https://docs.astral.sh/uv/")
    if args.offline and (args.cc0 or args.require_cc0):
        raise StandError("--offline and --cc0 do not go together")
    if args.quick and args.own:
        raise StandError("--quick leaves out your own tracks: run the full stand before a hand-over")
    if args.quick and (args.cc0 or args.require_cc0):
        raise StandError("--quick runs the synthetic cases only: leave out --cc0")
    repo = args.repo.resolve()
    source = package_source(repo)
    audio = (args.audio_dir or repo / ".regress-audio").resolve()
    network = ["--offline"] if args.offline else []
    work = Path(tempfile.mkdtemp(prefix="matchering-regress-"))
    failed = 0
    clock = Clock()
    try:
        print(f"base {args.base} against {source}", flush=True)
        base_python = make_venv(work / "venv-base", args.python, [args.base], network)
        candidate_python = make_venv(work / "venv-candidate", args.python, [], network)
        installed = install_candidate(candidate_python, repo, network)
        clock.lap("environments")
        print("writing the synthetic audio...", flush=True)
        run([str(base_python), str(HERE / "synthetic.py"), str(audio / "synthetic")])
        clock.lap("synthetic audio")
        cc0_ok, cc0_note = use_cc0(audio, args.cc0 or args.require_cc0, args.require_cc0)
        cases = load_cases(CASES)
        active = select(cases, args.quick, cc0_ok)
        if not active:
            raise StandError("nothing to run: every case is left out")
        if not cc0_ok:
            skipped = [case.identifier for case in cases if is_cc0(case)]
            print(f"CC0 is off ({cc0_note})" + (f", skipped: {', '.join(skipped)}" if skipped else ""), flush=True)
        if args.quick:
            print(f"quick mode: {len(active)} of {len(cases)} cases", flush=True)
        sets: list[tuple[str, Path, Path, list[Case], Callable[[str], str], Path | None]] = [
            ("synthetic", CASES, audio, active, keep_text, None)
        ]
        if args.own:
            own_folder = args.own.resolve()
            own_cases, hide = load_own(own_folder)
            print(f"own: {len(own_cases)} cases", flush=True)
            sets.append(("own", own_folder / "cases.toml", own_folder, own_cases, hide, own_folder))
        for label, cases_file, audio_root, planned, redact, own in sets:
            if not planned:
                print(f"{label}: nothing to run", flush=True)
                continue
            jobs = (
                list(enumerate(display_ids(planned, "own" if own else None), 1))
                if own
                else [(index, case.identifier) for index, case in enumerate(cases, 1) if case in active]
            )
            plan = dict(zip([shown for _, shown in jobs], planned, strict=True))
            print(f"{label}: {len(jobs)} cases", flush=True)
            problems: list[str] = []
            for side, python in (("base", base_python), ("candidate", candidate_python)):
                print(f" {side}", flush=True)
                path = None if side == "base" or installed else source
                problems += run_side(
                    python, path, cases_file, audio_root, jobs, work / label / side, redact, own, work / "pycache"
                )
                clock.lap(f"{label}, {side}")
            reports, overall = compare(
                work / label / "base",
                work / label / "candidate",
                args.tolerance,
                redact,
                plan,
                resample_tolerance=args.resample_tolerance,
                convolution_tolerance=args.convolution_tolerance,
            )
            problems += foreign_packages(work / label / "base", work / "venv-base", "base")
            problems += foreign_packages(work / label / "candidate", source, "candidate")
            for problem in problems:
                overall.fail(problem)
            if not show(reports, overall, redact):
                failed += 1
    finally:
        if args.keep:
            print(f"runs kept in {work}. They are local results of every case, your own tracks included.")
        else:
            shutil.rmtree(work, ignore_errors=True)
    return 1 if failed else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except StandError as stand_error:
        print(f"ERROR: {stand_error}")
        sys.exit(2)
