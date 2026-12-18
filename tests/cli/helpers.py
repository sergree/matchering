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

import io
import re
import shutil
from pathlib import Path

from matchering import cli

ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")


def run_raw(*argv: object, live: bool = False) -> tuple[int, str]:
    out = io.StringIO()
    code = cli.main([str(arg) for arg in argv], stream=out, live=live)
    return code, out.getvalue()


def run(*argv: object, live: bool = False) -> tuple[int, str]:
    code, raw = run_raw(*argv, live=live)
    return code, ANSI.sub("", raw)


def make_folder(folder: Path, names: dict[str, Path]) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    for name, source in names.items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(source, folder / name)
    return folder
