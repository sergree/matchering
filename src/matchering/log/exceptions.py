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

"""Processing errors with human-readable messages."""

from .codes import Code
from .explanations import get_explanation_handler


class ModuleError(Exception):
    """A Matchering error with a four-digit code and a description.

    The message starts with the numeric value of a ``Code`` member, followed
    by a colon and a space. For example, 4001 means the target failed to load.
    """

    def __init__(self, code: Code):
        Exception.__init__(self, get_explanation_handler(show_codes=True)(code))
