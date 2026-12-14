# -*- coding: utf-8 -*-

"""
Matchering
~~~~~~~~~~~~~~~~~~~

Audio Matching and Mastering Python Library

:copyright: (C) 2016-2022 Sergree
:license: GPLv3, see LICENSE for more details.

"""

import importlib.metadata

from .log.handlers import set_handlers as log
from .results import Result, pcm16, pcm24
from .defaults import Config
from .core import process
from .loader import load
from .checker import check

__version__ = importlib.metadata.version("matchering")
