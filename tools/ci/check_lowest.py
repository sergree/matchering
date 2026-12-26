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

# uv resolves external dependencies at their minimums. Local workspace
# packages always come from the checkout, even after a patch release.

import importlib.metadata
import re
import sys
import tomllib
from pathlib import Path

REQUIREMENT = re.compile(r"([A-Za-z0-9._-]+)>=([0-9][A-Za-z0-9.+!-]*)(?:,<[0-9][A-Za-z0-9.+!-]*)?")


def main() -> int:
    paths = [Path("pyproject.toml"), *sorted(Path("packages").glob("*/pyproject.toml"))]
    projects = [tomllib.loads(p.read_text(encoding="utf-8"))["project"] for p in paths]
    local = {p["name"]: p["version"] for p in projects[1:]}
    problems = 0
    for requirement in dict.fromkeys(dep for p in projects for dep in p["dependencies"]):
        match = REQUIREMENT.fullmatch(requirement)
        if match is None:
            print(f"{requirement}: expected name>=minimum with an optional ,<upper bound", file=sys.stderr)
            problems += 1
            continue
        name, minimum = match[1], match[2]
        expected = local.get(name, minimum)
        source = "workspace version" if name in local else "declared minimum"
        try:
            installed = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            print(f"{name}: not installed", file=sys.stderr)
            problems += 1
            continue
        if installed == expected:
            print(f"{name}=={installed}: the {source} is installed")
        else:
            print(f"{name}: {installed} is installed, {expected} is the {source}", file=sys.stderr)
            problems += 1
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
