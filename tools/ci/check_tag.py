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

# A release starts with a tag. This tells a release tag (vX.Y.Z) from a
# rehearsal tag for TestPyPI (testpypi-X.Y.Z or testpypi-X.Y.Z.devN) and prints
# the version it carries. Any other name stops the run: vtest or v2.1.0rc1
# must never reach a publishing job.

import re
import sys

RELEASE_TAG = re.compile(r"v([0-9]+\.[0-9]+\.[0-9]+)")
TRIAL_TAG = re.compile(r"testpypi-([0-9]+\.[0-9]+\.[0-9]+(?:\.dev[0-9]+)?)")


def classify(tag: str) -> tuple[str, str]:
    for kind, pattern in (("release", RELEASE_TAG), ("trial", TRIAL_TAG)):
        match = pattern.fullmatch(tag)
        if match:
            return kind, match[1]
    raise ValueError(
        f"{tag} is neither a release tag (vX.Y.Z) nor a rehearsal tag (testpypi-X.Y.Z or testpypi-X.Y.Z.devN)"
    )


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: check_tag.py <tag>", file=sys.stderr)
        return 2
    try:
        kind, version = classify(argv[1])
    except ValueError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print(f"kind={kind}")
    print(f"version={version}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
