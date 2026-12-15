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
) -> Path:
    pyproject = f'[project]\nname = "matchering"\nversion = "{project}"\n'
    if readme is not None:
        pyproject += 'readme = "README.md"\n'
        (folder / "README.md").write_text(readme, encoding="utf-8", newline="")
    (folder / "pyproject.toml").write_text(pyproject, encoding="utf-8")
    dist = folder / "dist"
    dist.mkdir()
    with zipfile.ZipFile(dist / f"matchering-{wheel}-py3-none-any.whl", "w") as archive:
        archive.writestr(
            f"matchering-{wheel}.dist-info/METADATA", METADATA.format(version=inside, summary=wheel_summary)
        )
        archive.writestr("matchering/__init__.py", "")
    info = tarfile.TarInfo(f"matchering-{sdist}/PKG-INFO")
    content = METADATA.format(version=inside, summary=sdist_summary).encode()
    info.size = len(content)
    with tarfile.open(dist / f"matchering-{sdist}.tar.gz", "w:gz") as archive:
        archive.addfile(info, io.BytesIO(content))
    return dist


def run_lowest(folder: Path, dependencies: list[str]) -> subprocess.CompletedProcess[str]:
    (folder / "pyproject.toml").write_text(f"[project]\ndependencies = {dependencies!r}\n", encoding="utf-8")
    return run("check_lowest.py", cwd=folder)


@pytest.mark.parametrize(
    ("tag", "kind", "version"),
    [
        ("v2.1.0", "release", "2.1.0"),
        ("testpypi-2.1.0.dev1", "trial", "2.1.0.dev1"),
        ("testpypi-2.1.0", "trial", "2.1.0"),
    ],
)
def test_tag_kind(tag, kind, version):
    result = run("check_tag.py", tag)

    assert (result.returncode, result.stdout) == (0, f"kind={kind}\nversion={version}\n")


@pytest.mark.parametrize(
    "tag",
    [
        "vtest",
        "v2.1.0rc1",
        "v2.1",
        "vv2.1.0",
        "v2.1.0.",
        "2.1.0",
        "v" + ".".join(chr(digit) for digit in (0x662, 0x661, 0x660)),
        "v2.1.0; echo hacked",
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


def test_missing_package_fails_with_a_message(tmp_path):
    result = run_lowest(tmp_path, ["matchering-no-such-package>=1.0"])

    assert (result.returncode, result.stderr) == (1, "matchering-no-such-package: not installed\n")


def test_requirement_of_another_form_fails(tmp_path):
    result = run_lowest(tmp_path, ["pytest~=1.0"])

    assert (result.returncode, result.stderr) == (1, "pytest~=1.0: only name>=version is understood here\n")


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
