"""
Matchering Log
~~~~~~~~~~~~~~~~~~~~~

Internal Matchering logging module that can be bound to any text stream.

:copyright: (C) 2016-2027 Sergree
:license: GPLv3, see LICENSE for more details.

"""

from .codes import Code
from .exceptions import ModuleError
from .handlers import debug, debug_line, info, warning
