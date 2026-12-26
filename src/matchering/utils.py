# Matchering - Audio Matching and Mastering Python Library
# Copyright (C) 2016-2027 Sergree
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.

"""File naming, unit conversions, and formatting for log messages."""

import math
import os
import random
import string
from collections.abc import Sequence
from datetime import timedelta

from .results import Result


def get_temp_folder(results: Sequence[Result]) -> str:
    """Return the absolute parent directory of the first output."""
    first_result_file = results[0].file
    return os.path.dirname(os.path.abspath(first_result_file))


def random_str(size: int = 16) -> str:
    """Draw lowercase ASCII letters and digits for a temporary name."""
    return "".join(random.choices(string.ascii_lowercase + string.digits, k=size))


def random_file(prefix: str = "", extension: str = "wav") -> str:
    """Generate a file name without creating a file."""
    prefix = f"{prefix}-" if prefix else prefix
    return f"{prefix}{random_str()}.{extension}"


def __to_db_int(value: float) -> float:
    return 20 * math.log10(value)


def to_db(value: float) -> str:
    """Format a positive amplitude ratio in dB to four decimal places."""
    return f"{__to_db_int(value):.4f} dB"


def ms_to_samples(value: float, sample_rate: int) -> int:
    """Convert milliseconds to a whole sample count, truncating toward zero."""
    return int(sample_rate * value * 1e-3)


def make_odd(value: int) -> int:
    """Round an integer up to the nearest odd integer."""
    return value + 1 if not value & 1 else value


def time_str(length, sample_rate) -> str:
    """Format a frame count as a duration rounded down to whole seconds."""
    return str(timedelta(seconds=length // sample_rate))
