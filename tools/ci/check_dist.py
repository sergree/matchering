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

# Checks the archives before anybody publishes them: one wheel and one sdist,
# both containing py.typed and the same metadata. The version must match
# pyproject.toml and --version if given. The README must match the one in
# the checkout. --citation also requires the top-level version of CITATION.cff to
# be the same. Prints the metadata and the hashes, so a release can be looked
# at before the upload is approved. Exit code 1 on any miss.
# Needs PyYAML from the dev group.
#   uv run --no-sync python tools/ci/check_dist.py [--version X.Y.Z] [--citation] dist

import argparse
import hashlib
import sys
import tarfile
import tomllib
import zipfile
from email.parser import Parser
from pathlib import Path

import yaml

PROJECTS = {
    "matchering": Path("."),
    "matchering-resampler": Path("packages/matchering-resampler"),
    "matchering-lowess": Path("packages/matchering-lowess"),
}


class CheckError(Exception):
    pass


class StrictLoader(yaml.SafeLoader):
    # PyYAML silently keeps the last of two equal keys; two "version" keys are a mistake
    def construct_mapping(self, node, deep=False):
        seen = []
        for key_node, _ in node.value:
            key = self.construct_object(key_node, deep=deep)
            if key in seen:
                line = key_node.start_mark.line + 1
                raise CheckError(f"CITATION.cff: duplicate key {key!r} on line {line}")
            seen.append(key)
        return super().construct_mapping(node, deep)


def archives(dist: Path) -> tuple[Path, Path]:
    # uv leaves a .gitignore in dist; hidden files are never uploaded
    inside = sorted(path.name for path in dist.iterdir() if not path.name.startswith("."))
    wheels = [name for name in inside if name.endswith(".whl")]
    sdists = [name for name in inside if name.endswith(".tar.gz")]
    if len(inside) != 2 or len(wheels) != 1 or len(sdists) != 1:
        raise CheckError(f"{dist} must hold one wheel and one sdist, it holds {inside}")
    return dist / wheels[0], dist / sdists[0]


def wheel_metadata(wheel: Path, stem: str, module: str) -> str:
    member = f"{stem}.dist-info/METADATA"
    marker = f"{module}/py.typed"
    with zipfile.ZipFile(wheel) as archive:
        if marker not in archive.namelist():
            raise CheckError(f"{wheel.name}: no {marker}")
        try:
            return archive.read(member).decode("utf-8")
        except KeyError:
            raise CheckError(f"{wheel.name}: no {member}") from None


def sdist_metadata(sdist: Path, stem: str, module: str) -> str:
    member = f"{stem}/PKG-INFO"
    marker = f"{stem}/src/{module}/py.typed"
    with tarfile.open(sdist) as archive:
        if not any(item.name == marker and item.isfile() for item in archive):
            raise CheckError(f"{sdist.name}: no {marker}")
        try:
            content = archive.extractfile(member)
        except KeyError:
            content = None
        if content is None:
            raise CheckError(f"{sdist.name}: no {member}")
        return content.read().decode("utf-8")


def load_project(root: Path) -> dict:
    return tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["project"]


def project_version(project: dict) -> str:
    version = project.get("version")
    if not isinstance(version, str):
        raise CheckError("pyproject.toml: the version of [project] is missing")
    return version


def readme_text(root: Path, project: dict) -> str | None:
    readme = project.get("readme")
    if isinstance(readme, dict):
        readme = readme.get("file")
    if readme is None:
        return None
    if not isinstance(readme, str):
        raise CheckError("pyproject.toml: the readme of [project] is not understood")
    return (root / readme).read_text(encoding="utf-8").replace("\r\n", "\n")


def citation_version() -> str:
    try:
        document = yaml.load(Path("CITATION.cff").read_text(encoding="utf-8"), Loader=StrictLoader)
    except yaml.YAMLError as error:
        raise CheckError(f"CITATION.cff: {' '.join(str(error).split())}") from None
    version = document.get("version") if isinstance(document, dict) else None
    if not isinstance(version, str) or not version:
        raise CheckError("CITATION.cff: no top-level version")
    return version


def checked(metadata: str, archive: str, package: str, expected: str) -> str:
    text = metadata.replace("\r\n", "\n")
    parsed = Parser().parsestr(text)
    if parsed["Name"] != package or parsed["Version"] != expected:
        raise CheckError(f"{archive}: {parsed['Name']} {parsed['Version']} inside, {package} {expected} expected")
    return text


def main() -> int:
    parser = argparse.ArgumentParser(description="Check the wheel and the sdist of a release.")
    parser.add_argument("--package", choices=PROJECTS, default="matchering")
    parser.add_argument("--version", help="the version both archives must carry (default: the one in pyproject.toml)")
    parser.add_argument("--citation", action="store_true", help="also compare the version in CITATION.cff")
    parser.add_argument("dist", type=Path, help="folder with the wheel and the sdist")
    args = parser.parse_args()
    try:
        root = PROJECTS[args.package]
        project = load_project(root)
        if project.get("name") != args.package:
            raise CheckError(f"Expected {args.package} in {root / 'pyproject.toml'}")
        version = project_version(project)
        if args.version is not None and args.version != version:
            raise CheckError(f"pyproject.toml says {version}, {args.version} was expected")
        if args.citation and args.package == "matchering":
            citation = citation_version()
            if citation != version:
                raise CheckError(f"CITATION.cff says {citation}, {version} was expected")
        wheel, sdist = archives(args.dist)
        module = args.package.replace("-", "_")
        stem = f"{module}-{version}"
        if wheel.name != f"{stem}-py3-none-any.whl":
            raise CheckError(f"{wheel.name}: {version} was expected for {args.package} (py3-none-any)")
        if sdist.name != f"{stem}.tar.gz":
            raise CheckError(f"{sdist.name}: {version} was expected for {args.package}")
        wheel_text = checked(wheel_metadata(wheel, stem, module), wheel.name, args.package, version)
        if wheel_text != checked(sdist_metadata(sdist, stem, module), sdist.name, args.package, version):
            raise CheckError("the wheel and the sdist carry different metadata")
        readme = readme_text(root, project)
        if readme is not None and wheel_text.partition("\n\n")[2].rstrip("\n") != readme.rstrip("\n"):
            raise CheckError(f"{wheel.name}: the README inside differs from {project['readme']}")
    except (
        CheckError,
        OSError,
        UnicodeDecodeError,
        tarfile.TarError,
        zipfile.BadZipFile,
        tomllib.TOMLDecodeError,
    ) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    for archive in (wheel, sdist):
        digest = hashlib.sha256(archive.read_bytes()).hexdigest()
        print(f"{archive.name}  {archive.stat().st_size} bytes  sha256 {digest}")
    print()
    print(wheel_text.partition("\n\n")[0])
    return 0


if __name__ == "__main__":
    sys.exit(main())
