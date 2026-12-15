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

# Runs where the dependencies were installed with their lowest allowed
# versions (uv sync --resolution lowest-direct): every dependency must have
# been installed at exactly its declared minimum. A different version means the
# minimum was not installed there; look why before touching pyproject.toml.

import importlib.metadata
import re
import sys
import tomllib
from pathlib import Path

REQUIREMENT = re.compile(r"([A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?)>=([0-9][A-Za-z0-9.+!-]*)")


def main() -> int:
    dependencies = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))["project"]["dependencies"]
    problems = 0
    for requirement in dependencies:
        match = REQUIREMENT.fullmatch(requirement)
        if match is None:
            print(f"{requirement}: only name>=version is understood here", file=sys.stderr)
            problems += 1
            continue
        name, minimum = match[1], match[2]
        try:
            installed = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            print(f"{name}: not installed", file=sys.stderr)
            problems += 1
            continue
        if installed == minimum:
            print(f"{name}=={installed}: the declared minimum is installed")
        else:
            print(f"{name}: {installed} is installed, {minimum} is the declared minimum", file=sys.stderr)
            problems += 1
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
