# Copyright (C) 2016-2027 Sergree
# GPLv3, see LICENSE for more details.

"""Matchering messages, error codes, and log handlers."""

from .codes import Code as Code
from .exceptions import ModuleError as ModuleError
from .handlers import debug, debug_line, info, warning
