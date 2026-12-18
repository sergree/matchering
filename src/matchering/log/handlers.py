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
from typing import NamedTuple

from .explanations import get_explanation_handler


def _ignore(*args, **kwargs):
    pass


class _Handlers(NamedTuple):
    warning: Callable = _ignore
    info: Callable = _ignore
    debug: Callable = _ignore
    explain: Callable = _ignore


_handlers = _Handlers()


def set_handlers(
    default_handler=None,
    warning_handler=None,
    info_handler=None,
    debug_handler=None,
    show_codes: bool = False,
):
    global _handlers
    default = default_handler or _ignore
    _handlers = _Handlers(
        warning_handler or default,
        info_handler or default,
        debug_handler or default,
        get_explanation_handler(show_codes=show_codes),
    )


@contextmanager
def temporary_handlers(**kwargs) -> Generator[None, None, None]:
    global _handlers
    previous = _handlers
    set_handlers(**kwargs)
    try:
        yield
    finally:
        _handlers = previous


def warning(*args, **kwargs):
    _handlers.warning(_handlers.explain(*args, **kwargs))


def info(*args, **kwargs):
    _handlers.info(_handlers.explain(*args, **kwargs))


def debug(*args, **kwargs):
    _handlers.debug(*args, **kwargs)


def debug_line():
    debug("-" * 40)
