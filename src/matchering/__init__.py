"""
Matchering
~~~~~~~~~~~~~~~~~~~

Audio Matching and Mastering Python Library

:copyright: (C) 2016-2027 Sergree
:license: GPLv3, see LICENSE for more details.

"""

import importlib.metadata

from .checker import check as check
from .core import analyze as analyze
from .core import process as process
from .defaults import Config as Config
from .defaults import ConfigError as ConfigError
from .defaults import LimiterConfig as LimiterConfig
from .loader import load as load
from .log import Code as Code
from .log import ModuleError as ModuleError
from .log.handlers import set_handlers as log
from .profile import Profile as Profile
from .report import Report as Report
from .results import Result as Result
from .results import pcm16 as pcm16
from .results import pcm24 as pcm24

__version__ = importlib.metadata.version("matchering")
