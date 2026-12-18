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

# Only these names may select a project and a publishing environment.
import re
import sys

TAG = re.compile(
    r"(?P<trial>testpypi-)?(?:(?P<component>resampler|lowess)-)?"
    r"(?P<version>[0-9]+\.[0-9]+\.[0-9]+(?P<dev>\.dev[0-9]+)?)"
)


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: check_tag.py TAG", file=sys.stderr)
        return 2
    match = TAG.fullmatch(sys.argv[1])
    if not match or (match["dev"] and not match["trial"]):
        print("Expected [testpypi-][resampler-|lowess-]X.Y.Z, with .devN allowed only on TestPyPI", file=sys.stderr)
        return 1
    suffix = f"-{match['component']}" if match["component"] else ""
    print("kind=trial" if match["trial"] else "kind=release")
    print(f"version={match['version']}")
    print(f"package=matchering{suffix}")
    print(f"environment={'testpypi' if match['trial'] else 'pypi'}{suffix}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
