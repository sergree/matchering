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

# /// script
# requires-python = ">=3.12"
# dependencies = ["packaging==26.4", "playwright==1.66.1"]
# ///

# With Chrome installed and all three wheels in dist:
#   uv run tools/ci/check_wasm.py dist /path/to/pyodide-cache
# Keep the cache outside dist. It contains only files from the pinned Pyodide release.

import argparse
import hashlib
import json
import subprocess
import sys
import zipfile
from email.parser import BytesParser
from pathlib import Path

from packaging.requirements import Requirement
from packaging.specifiers import SpecifierSet
from packaging.utils import canonicalize_name

PYODIDE = "314.0.8"
SHA256 = {
    "pyodide-lock.json": "5dc2fc119108bc148c7457dc86e7675b5c87e1cafd420b9c34c1eaef7b36c010",
    "pyodide.js": "d4e1e0f06c29162eadf0c3f323c746884242b257d1faa94760442a4ac929e9a1",
    "pyodide.asm.mjs": "22514b8be6980e28a02c8b1d6387ce8dfe666fc4edf8d547cff5dce29ff4d972",
    "pyodide.asm.wasm": "e14d49ceca9b4a0e274ea918f3a898de2d3880b6e5573a6cfe1a2267ecc70329",
    "python_stdlib.zip": "2bd3394a145bfbbe5bbc9d9d6ab9136abbb986c6fef6c142b3a2962227aa5c28",
}
PACKAGES = ["numpy", "scipy", "soundfile"]
PROJECTS = {"matchering", "matchering-lowess", "matchering-resampler"}
MAX_BYTES = 32_000_000  # Engine, stdlib, lock, dependencies and three wheels before HTTP compression


class CheckError(Exception):
    pass


def asset(cache: Path, name: str, digest: str) -> Path:
    path = cache / name
    if not path.exists():
        url = f"https://cdn.jsdelivr.net/pyodide/v{PYODIDE}/full/{name}"
        print(f"Downloading {name}", flush=True)
        data = subprocess.check_output(["curl", "-fsSL", "--retry", "2", "--max-time", "60", url])
    else:
        data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise CheckError(f"SHA-256 mismatch for {name}. Check the Pyodide release and clear {cache}.")
    if not path.exists():
        path.write_bytes(data)
    return path


def runtime(cache: Path) -> tuple[dict, list[Path]]:
    cache.mkdir(parents=True, exist_ok=True)
    files = {name: asset(cache, name, digest) for name, digest in SHA256.items()}
    lock = json.loads(files["pyodide-lock.json"].read_bytes())
    pending = PACKAGES.copy()
    while pending:
        package = lock["packages"][pending.pop()]
        name = package["file_name"]
        if name not in files:
            files[name] = asset(cache, name, package["sha256"])
            pending.extend(package["depends"])
    return lock, list(files.values())


def check_wheels(wheels: list[Path], lock: dict) -> None:
    metadata = {}
    for wheel in wheels:
        with zipfile.ZipFile(wheel) as archive:
            [member] = [path for path in archive.namelist() if path.endswith(".dist-info/METADATA")]
            message = BytesParser().parsebytes(archive.read(member), headersonly=True)
        name = canonicalize_name(message["Name"])
        if name not in PROJECTS or name in metadata:
            raise CheckError(f"Unexpected or duplicate wheel: {wheel.name}")
        metadata[name] = message
    if missing := PROJECTS - metadata.keys():
        raise CheckError(f"Missing wheel for {', '.join(sorted(missing))}")

    versions = {name: lock["packages"][name]["version"] for name in PACKAGES}
    versions.update({name: message["Version"] for name, message in metadata.items()})
    python = lock["info"]["python"]
    for project, message in metadata.items():
        required = message["Requires-Python"]
        if python not in SpecifierSet(required):
            raise CheckError(f"{project} requires Python {required}, Pyodide has {python}")
        for raw in message.get_all("Requires-Dist", []):
            requirement = Requirement(raw)
            name = canonicalize_name(requirement.name)
            if requirement.url or requirement.extras or requirement.marker:
                raise CheckError(f"{project}: review {raw} for WebAssembly")
            # Only the CLI uses Rich. The browser test must run without it.
            if project == "matchering" and name == "rich":
                continue
            if name not in versions:
                raise CheckError(f"{project}: {raw} is outside the WebAssembly dependency list")
            if versions[name] not in requirement.specifier:
                raise CheckError(f"{project} requires {raw}, the browser has {name}=={versions[name]}")


def check_size(files: list[Path]) -> None:
    size = 0
    for path in files:
        length = path.stat().st_size
        size += length
        print(f"{length:>10,}  {path.name}")
    print(f"{size:>10,}  total bytes before HTTP compression")
    if size > MAX_BYTES:
        raise CheckError(f"WebAssembly download is {size:,} bytes, limit is {MAX_BYTES:,}")


def run_browser(files: list[Path], wheels: list[Path]) -> None:
    from playwright.sync_api import sync_playwright  # ty: ignore[import-not-found]

    origin = "https://matchering.test/"
    paths = {origin + path.name: path for path in files}
    unexpected = []

    def serve(route):
        url = route.request.url
        if url == origin:
            route.fulfill(content_type="text/html", body='<script src="pyodide.js"></script>')
        elif url in paths:
            route.fulfill(path=paths[url])
        else:
            unexpected.append(url)
            route.abort()

    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome")
        print(f"Chromium {browser.version}, Pyodide {PYODIDE}", flush=True)
        page = browser.new_page(service_workers="block")
        page.route("**/*", serve)
        page.goto(origin)
        page.evaluate(
            """async ([packages, wheels]) => {
                window.py = await loadPyodide({indexURL: location.href});
                await py.loadPackage(packages);
                await py.loadPackage(wheels);
            }""",
            [PACKAGES, [origin + wheel.name for wheel in wheels]],
        )
        paths.clear()
        page.context.set_offline(True)
        code = Path(__file__).with_name("wasm_audio.py").read_text(encoding="utf-8")
        page.evaluate("code => py.runPython(code)", code)
        browser.close()
    if unexpected:
        raise CheckError(f"Unexpected requests: {unexpected}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Master synthetic audio in Chromium using the three built wheels.")
    parser.add_argument("dist", type=Path)
    parser.add_argument("cache", type=Path)
    args = parser.parse_args()
    wheels = sorted(args.dist.glob("*.whl"))
    try:
        lock, files = runtime(args.cache)
        check_wheels(wheels, lock)
        check_size(files + wheels)
        run_browser(files + wheels, wheels)
    except (CheckError, OSError, subprocess.CalledProcessError, zipfile.BadZipFile) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print("WebAssembly passed: 48 kHz input, 16-bit and 24-bit masters, A/B previews and the 8:55 boundary.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
