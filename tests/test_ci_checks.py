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

# The scripts of tools/ci guard a release. Each one runs here on a good input
# and on the broken inputs it has to refuse: a check that only prints is no check.

import hashlib
import importlib.metadata
import io
import json
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "tools" / "ci"
PYTEST = importlib.metadata.version("pytest")
SUMMARY = "Audio Matching and Mastering Python Library"
METADATA = (
    "Metadata-Version: 2.4\n"
    "Name: matchering\n"
    "Version: {version}\n"
    "Summary: {summary}\n"
    "Requires-Python: >=3.11\n"
    "\n"
    "# Matchering\n"
)


def run(script: str, *args: str, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, str(SCRIPTS / script), *args], cwd=cwd, capture_output=True, text=True)


def make_release(
    folder: Path,
    project: str = "2.1.0",
    wheel: str = "2.1.0",
    sdist: str = "2.1.0",
    inside: str = "2.1.0",
    wheel_summary: str = SUMMARY,
    sdist_summary: str = SUMMARY,
    readme: str | None = None,
    package: str = "matchering",
    omit_marker_in: str | None = None,
) -> Path:
    stem = package.replace("-", "_")
    metadata = METADATA.replace("Name: matchering", f"Name: {package}")
    pyproject = f'[project]\nname = "{package}"\nversion = "{project}"\n'
    if readme is not None:
        pyproject += 'readme = "README.md"\n'
        (folder / "README.md").write_text(readme, encoding="utf-8", newline="")
    (folder / "pyproject.toml").write_text(pyproject, encoding="utf-8")
    dist = folder / "dist"
    dist.mkdir()
    with zipfile.ZipFile(dist / f"{stem}-{wheel}-py3-none-any.whl", "w") as archive:
        archive.writestr(f"{stem}-{wheel}.dist-info/METADATA", metadata.format(version=inside, summary=wheel_summary))
        archive.writestr(f"{stem}/__init__.py", "")
        if omit_marker_in != "wheel":
            archive.writestr(f"{stem}/py.typed", "")
    info = tarfile.TarInfo(f"{stem}-{sdist}/PKG-INFO")
    content = metadata.format(version=inside, summary=sdist_summary).encode()
    info.size = len(content)
    with tarfile.open(dist / f"{stem}-{sdist}.tar.gz", "w:gz") as archive:
        archive.addfile(info, io.BytesIO(content))
        if omit_marker_in != "sdist":
            archive.addfile(tarfile.TarInfo(f"{stem}-{sdist}/src/{stem}/py.typed"))
    return dist


def run_lowest(folder: Path, dependencies: list[str]) -> subprocess.CompletedProcess[str]:
    (folder / "pyproject.toml").write_text(f"[project]\ndependencies = {dependencies!r}\n", encoding="utf-8")
    return run("check_lowest.py", cwd=folder)


@pytest.mark.parametrize(
    ("tag", "kind", "version", "package", "environment"),
    [
        ("2.1.0", "release", "2.1.0", "matchering", "pypi"),
        ("resampler-0.1.1", "release", "0.1.1", "matchering-resampler", "pypi-resampler"),
        ("lowess-0.1.0", "release", "0.1.0", "matchering-lowess", "pypi-lowess"),
        ("testpypi-2.1.0.dev1", "trial", "2.1.0.dev1", "matchering", "testpypi"),
        ("testpypi-2.1.0", "trial", "2.1.0", "matchering", "testpypi"),
        ("testpypi-resampler-0.1.0.dev2", "trial", "0.1.0.dev2", "matchering-resampler", "testpypi-resampler"),
        ("testpypi-lowess-0.1.0", "trial", "0.1.0", "matchering-lowess", "testpypi-lowess"),
    ],
)
def test_tag_kind(tag, kind, version, package, environment):
    result = run("check_tag.py", tag)

    expected = f"kind={kind}\nversion={version}\npackage={package}\nenvironment={environment}\n"
    assert (result.returncode, result.stdout) == (0, expected)


@pytest.mark.parametrize(
    "tag",
    [
        "v2.1.0",
        "2.1.0rc1",
        "2.1",
        "2.1.0.",
        "2.1.0.dev1",
        "resampler-v0.1.0",
        "lowess-0.1.0.dev1",
        "unknown-0.1.0",
        "testpypi-unknown-0.1.0",
        ".".join(chr(digit) for digit in (0x662, 0x661, 0x660)),
        "lowess-0.1.0\npackage=matchering",
        "2.1.0; echo hacked",
        "testpypi-latest",
        "testpypi-v2.1.0",
        "testpypi-2.1.0.dev",
        "testpypi-2.1.0rc1",
        "testpypi-2.1.0a1",
        "testpypi-2.1.0.post1",
    ],
)
def test_other_tags_are_refused(tag):
    result = run("check_tag.py", tag)

    assert (result.returncode, result.stdout) == (1, "")


@pytest.mark.parametrize("package", ["matchering-resampler", "matchering-lowess"])
def test_package_archives_use_their_own_version_and_readme(tmp_path, package):
    folder = tmp_path / "packages" / package
    folder.mkdir(parents=True)
    dist = make_release(folder, package=package, readme="# Matchering\n")
    (tmp_path / "README.md").write_text("Different root README", encoding="utf-8")
    (tmp_path / "CITATION.cff").write_text('version: "9.0.0"', encoding="utf-8")

    result = run("check_dist.py", "--package", package, "--version", "2.1.0", "--citation", str(dist), cwd=tmp_path)
    assert (result.returncode, result.stderr) == (0, "")


@pytest.mark.parametrize("package", ["matchering", "matchering-resampler", "matchering-lowess"])
@pytest.mark.parametrize("missing", ["wheel", "sdist"])
def test_missing_py_typed_names_the_archive_and_path(tmp_path, package, missing):
    folder = tmp_path if package == "matchering" else tmp_path / "packages" / package
    folder.mkdir(parents=True, exist_ok=True)
    dist = make_release(folder, package=package, omit_marker_in=missing)

    result = run("check_dist.py", "--package", package, str(dist), cwd=tmp_path)

    module = package.replace("-", "_")
    if missing == "wheel":
        expected = f"{module}-2.1.0-py3-none-any.whl: no {module}/py.typed"
    else:
        expected = f"{module}-2.1.0.tar.gz: no {module}-2.1.0/src/{module}/py.typed"
    assert (result.returncode, result.stderr) == (1, f"error: {expected}\n")


def test_wrong_package_with_same_version_cannot_ship(tmp_path):
    folder = tmp_path / "packages" / "matchering-lowess"
    folder.mkdir(parents=True)
    make_release(folder, package="matchering-lowess")
    other = make_release(tmp_path)
    result = run("check_dist.py", "--package", "matchering-lowess", str(other), cwd=tmp_path)
    assert result.returncode == 1
    assert "matchering-lowess" in result.stderr


def test_matching_release_passes(tmp_path):
    dist = make_release(tmp_path)
    wheel = dist / "matchering-2.1.0-py3-none-any.whl"
    sdist = dist / "matchering-2.1.0.tar.gz"
    (dist / ".gitignore").write_text("*\n", encoding="utf-8")

    result = run("check_dist.py", "dist", cwd=tmp_path)

    assert (result.returncode, result.stderr) == (0, "")
    assert (
        f"{wheel.name}  {wheel.stat().st_size} bytes  sha256 {hashlib.sha256(wheel.read_bytes()).hexdigest()}"
        in result.stdout
    )
    assert (
        f"{sdist.name}  {sdist.stat().st_size} bytes  sha256 {hashlib.sha256(sdist.read_bytes()).hexdigest()}"
        in result.stdout
    )
    assert "Version: 2.1.0" in result.stdout
    assert "Requires-Python: >=3.11" in result.stdout


@pytest.mark.parametrize(
    ("release", "expected"),
    [
        ({"project": "2.1.0.dev0"}, "matchering-2.1.0-py3-none-any.whl: 2.1.0.dev0 was expected"),
        ({"sdist": "2.1.1"}, "matchering-2.1.1.tar.gz: 2.1.0 was expected"),
        ({"inside": "2.1.1"}, "matchering 2.1.1 inside"),
        ({"sdist_summary": "Another summary"}, "different metadata"),
    ],
)
def test_release_with_another_version_fails(tmp_path, release, expected):
    make_release(tmp_path, **release)

    result = run("check_dist.py", "dist", cwd=tmp_path)

    assert result.returncode == 1
    assert expected in result.stderr


def test_expected_version_must_be_the_one_declared(tmp_path):
    make_release(tmp_path, project="2.1.0.dev0", wheel="2.1.0.dev0", sdist="2.1.0.dev0", inside="2.1.0.dev0")

    refused = run("check_dist.py", "--version", "2.1.0", "dist", cwd=tmp_path)
    accepted = run("check_dist.py", "--version", "2.1.0.dev0", "dist", cwd=tmp_path)

    assert (refused.returncode, "pyproject.toml says 2.1.0.dev0, 2.1.0 was expected" in refused.stderr) == (1, True)
    assert accepted.returncode == 0


@pytest.mark.parametrize("name", ["matchering-2.1.0-py2-none-any.whl", "README.md", "matchering-2.1.0.zip"])
def test_extra_file_in_dist_fails(tmp_path, name):
    dist = make_release(tmp_path)
    (dist / name).write_bytes(b"")

    result = run("check_dist.py", "dist", cwd=tmp_path)

    assert result.returncode == 1
    assert "must hold one wheel and one sdist" in result.stderr


def test_missing_sdist_fails(tmp_path):
    dist = make_release(tmp_path)
    (dist / "matchering-2.1.0.tar.gz").unlink()

    result = run("check_dist.py", "dist", cwd=tmp_path)

    assert (result.returncode, "must hold one wheel and one sdist" in result.stderr) == (1, True)


@pytest.mark.parametrize(
    "citation",
    [
        None,
        'cff-version: 1.2.0\nmessage: "sdf"\nversion: "2.1.1"\n',
        "cff-version: 1.2.0\nmessage: sdf\n",
        'cff-version: 1.2.0\nmessage: "sdf"\nversion: "2.1.0"\nversion: "2.1.1"\n',
        'cff-version: 1.2.0\nmessage: "sdf"\ntitle: "One"\ntitle: "Two"\nversion: "2.1.0"\n',
        'cff-version: 1.2.0\nmessage: "sdf\nversion: "2.1.0"\n',
        'cff-version: 1.2.0\nmessage: "sdf"\nauthors:\n  - family-names: Yu\n    version: "2.1.0"\n',
        "cff-version: 1.2.0\nmessage: sdf\nversion: 2.1\n",
    ],
)
def test_citation_with_another_missing_or_broken_version_fails(tmp_path, citation):
    make_release(tmp_path)
    if citation is not None:
        (tmp_path / "CITATION.cff").write_text(citation, encoding="utf-8")

    result = run("check_dist.py", "--citation", "dist", cwd=tmp_path)

    assert result.returncode == 1
    assert "CITATION.cff" in result.stderr


def test_duplicate_citation_key_names_the_key_and_the_line(tmp_path):
    make_release(tmp_path)
    (tmp_path / "CITATION.cff").write_text(
        'cff-version: 1.2.0\nmessage: "sdf"\nversion: "2.1.0"\nversion: "2.1.0"\n', encoding="utf-8"
    )

    result = run("check_dist.py", "--citation", "dist", cwd=tmp_path)

    assert (result.returncode, "duplicate key 'version' on line 4" in result.stderr) == (1, True)


@pytest.mark.parametrize(
    "citation",
    [
        'cff-version: 1.2.0\nmessage: "sdf"\nversion: "2.1.0"\n',
        "cff-version: 1.2.0\nmessage: 'sdf'\nversion: '2.1.0' # the same as in pyproject.toml\n",
        "# A comment and empty lines are fine.\n\n"
        + 'cff-version: 1.2.0\nmessage: "sdf"\nauthors:\n'
        + '  - given-names: Josiah\n    family-names: Carberry\n    orcid: "https://orcid.org/0000-0002-1825-0097"\n'
        + 'keywords:\n  - audio\nversion: "2.1.0"\n',
    ],
)
def test_citation_with_the_release_version_passes(tmp_path, citation):
    make_release(tmp_path)
    (tmp_path / "CITATION.cff").write_text(citation, encoding="utf-8")

    result = run("check_dist.py", "--version", "2.1.0", "--citation", "dist", cwd=tmp_path)

    assert result.returncode == 0


def test_declared_minimum_passes_when_it_is_installed(tmp_path):
    result = run_lowest(tmp_path, [f"pytest>={PYTEST}"])

    assert (result.returncode, result.stdout, result.stderr) == (
        0,
        f"pytest=={PYTEST}: the declared minimum is installed\n",
        "",
    )


def test_other_version_than_the_declared_minimum_fails(tmp_path):
    result = run_lowest(tmp_path, ["pytest>=0.0.0"])

    assert (result.returncode, result.stderr) == (1, f"pytest: {PYTEST} is installed, 0.0.0 is the declared minimum\n")


def test_minimum_check_uses_checkout_for_workspace_members(tmp_path):
    package = tmp_path / "packages" / "pytest"
    package.mkdir(parents=True)
    (package / "pyproject.toml").write_text(
        f'[project]\nname = "pytest"\nversion = "{PYTEST}"\ndependencies = []\n', encoding="utf-8"
    )
    result = run_lowest(tmp_path, ["pytest>=9.0,<10.0"])
    assert (result.returncode, result.stdout) == (0, f"pytest=={PYTEST}: the workspace version is installed\n")


def test_missing_package_fails_with_a_message(tmp_path):
    result = run_lowest(tmp_path, ["matchering-no-such-package>=1.0"])

    assert (result.returncode, result.stderr) == (1, "matchering-no-such-package: not installed\n")


def test_requirement_of_another_form_fails(tmp_path):
    result = run_lowest(tmp_path, ["pytest~=1.0"])

    assert (result.returncode, result.stderr) == (
        1,
        "pytest~=1.0: expected name>=minimum with an optional ,<upper bound\n",
    )


def test_readme_with_other_line_endings_passes(tmp_path):
    make_release(tmp_path, readme="# Matchering\r\n")

    result = run("check_dist.py", "dist", cwd=tmp_path)

    assert (result.returncode, result.stderr) == (0, "")


def test_readme_that_differs_from_the_one_inside_the_archives_fails(tmp_path):
    make_release(tmp_path, readme="# Another project\n")

    result = run("check_dist.py", "dist", cwd=tmp_path)

    assert (result.returncode, result.stderr) == (
        1,
        "error: matchering-2.1.0-py3-none-any.whl: the README inside differs from README.md\n",
    )


def test_wasm_audio_refuses_native_python_with_assertions_disabled(tmp_path, monkeypatch):
    monkeypatch.setenv("PYTHONOPTIMIZE", "1")
    mix = tmp_path / "mix.wav"
    mix.write_bytes(b"untouched")

    result = run("wasm_audio.py", cwd=tmp_path)

    assert result.returncode != 0
    assert "check_wasm.py" in result.stderr
    assert list(tmp_path.glob("*.wav")) == [mix]
    assert mix.read_bytes() == b"untouched"


@pytest.fixture
def wasm(monkeypatch):
    # The rest of the suite runs from the installed wheels, outside the source tree
    monkeypatch.syspath_prepend(str(SCRIPTS.parents[1]))
    from tools.ci import check_wasm

    return check_wasm


@pytest.mark.parametrize(
    ("project", "requirement", "problem"),
    [
        ("matchering", "rich>=13", None),
        ("matchering", "matchering-lowess>=0.1.0,<0.2.0", None),
        ("matchering", "heavy-dsp>=1", "outside"),
        ("matchering-resampler", "numpy>=3", "numpy==2.4"),
        ("matchering-lowess", "rich>=13", "outside"),
        ("matchering", "matchering-lowess>=0.2.0", "matchering-lowess==0.1.0"),
        ("matchering", "scipy[extra]", "review"),
    ],
)
def test_wasm_checks_each_wheel_against_the_browser_packages(wasm, tmp_path, project, requirement, problem):
    lock = {
        "info": {"python": "3.14.2"},
        "packages": {"numpy": {"version": "2.4"}, "scipy": {"version": "1.18"}, "soundfile": {"version": "0.12.1"}},
    }
    wheels = []
    for name in ("matchering", "matchering-lowess", "matchering-resampler"):
        stem = f"{name.replace('-', '_')}-0.1.0"
        wheel = tmp_path / f"{stem}-py3-none-any.whl"
        headers = f"Name: {name}\nVersion: 0.1.0\nRequires-Python: >=3.11\n"
        if name == project:
            headers += f"Requires-Dist: {requirement}\n"
        with zipfile.ZipFile(wheel, "w") as archive:
            archive.writestr(f"{stem}.dist-info/METADATA", headers)
        wheels.append(wheel)

    if problem is None:
        wasm.check_wheels(wheels, lock)
    else:
        with pytest.raises(wasm.CheckError) as error:
            wasm.check_wheels(wheels, lock)
        assert all(text in str(error.value) for text in (project, requirement, problem))


def test_wasm_rechecks_cached_assets(wasm, tmp_path):
    path = tmp_path / "pyodide.js"
    path.write_bytes(b"engine")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    assert wasm.asset(tmp_path, path.name, digest) == path
    path.write_bytes(b"edited")
    with pytest.raises(wasm.CheckError, match=r"SHA-256 mismatch for pyodide\.js"):
        wasm.asset(tmp_path, path.name, digest)


def test_wasm_budget_includes_transitive_dependencies_once(wasm, tmp_path, monkeypatch):
    packages = {}
    for name in ("a", "b", "shared"):
        (tmp_path / name).write_bytes(b"x")
        packages[name] = {
            "file_name": name,
            "sha256": hashlib.sha256(b"x").hexdigest(),
            "depends": [] if name == "shared" else ["shared"],
        }
    lock = json.dumps({"packages": packages}).encode()
    (tmp_path / "pyodide-lock.json").write_bytes(lock)
    monkeypatch.setattr(wasm, "SHA256", {"pyodide-lock.json": hashlib.sha256(lock).hexdigest()})
    monkeypatch.setattr(wasm, "PACKAGES", ["a", "b"])
    _, files = wasm.runtime(tmp_path)
    assert sorted(path.name for path in files) == ["a", "b", "pyodide-lock.json", "shared"]
    monkeypatch.setattr(wasm, "MAX_BYTES", len(lock) + 3)
    wasm.check_size(files)
    (tmp_path / "shared").write_bytes(b"xx")
    with pytest.raises(wasm.CheckError, match="WebAssembly download"):
        wasm.check_size(files)
