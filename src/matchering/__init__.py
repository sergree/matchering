"""
Matchering
~~~~~~~~~~~~~~~~~~~

Audio Matching and Mastering Python Library

:copyright: (C) 2016-2027 Sergree
:license: GPLv3, see LICENSE for more details.

"""

import importlib.metadata

from .checker import check
from .core import process
from .defaults import Config
from .loader import load
from .log.handlers import set_handlers as log
from .results import Result, pcm16, pcm24

__version__ = importlib.metadata.version("matchering")
