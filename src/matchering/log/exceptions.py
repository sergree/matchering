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

    Printing the exception gives the full text, such as
    ``4001: Audio stream error in the TARGET file``.

    Attributes
    ----------
    code : Code
        The identifier to check when handling the error.
    message : str
        The description without the numeric prefix.
    """

    def __init__(self, code: Code):
        self.code = Code(code)
        self.message: str = get_explanation_handler()(self.code)
        super().__init__(get_explanation_handler(show_codes=True)(self.code))
