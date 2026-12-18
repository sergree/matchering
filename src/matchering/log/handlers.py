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

from collections.abc import Callable, Generator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import NamedTuple

from .explanations import get_explanation_handler


def _ignore(*args, **kwargs):
    pass


class _Handlers(NamedTuple):
    warning: Callable = _ignore
    info: Callable = _ignore
    debug: Callable = _ignore
    explain: Callable = _ignore


_defaults = _Handlers()
_local: ContextVar[_Handlers] = ContextVar("matchering.log.handlers")


def _make_handlers(
    default_handler=None, warning_handler=None, info_handler=None, debug_handler=None, show_codes: bool = False
) -> _Handlers:
    default = default_handler or _ignore
    return _Handlers(
        warning_handler or default,
        info_handler or default,
        debug_handler or default,
        get_explanation_handler(show_codes=show_codes),
    )


def set_handlers(
    default_handler=None,
    warning_handler=None,
    info_handler=None,
    debug_handler=None,
    show_codes: bool = False,
):
    global _defaults
    _defaults = _make_handlers(default_handler, warning_handler, info_handler, debug_handler, show_codes)


@contextmanager
def temporary_handlers(**kwargs) -> Generator[None, None, None]:
    token = _local.set(_make_handlers(**kwargs))
    try:
        yield
    finally:
        _local.reset(token)


def warning(*args, **kwargs):
    handlers = _local.get(_defaults)
    handlers.warning(handlers.explain(*args, **kwargs))


def info(*args, **kwargs):
    handlers = _local.get(_defaults)
    handlers.info(handlers.explain(*args, **kwargs))


def debug(*args, **kwargs):
    _local.get(_defaults).debug(*args, **kwargs)


def debug_line():
    debug("-" * 40)
