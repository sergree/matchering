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

"""Route messages to default or context-local handlers."""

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
    """Set the default log handlers for the current Python process.

    Matchering is quiet until you give it a handler. Each call replaces
    the previous settings. Call ``mg.log()`` to silence all three channels.

    Parameters
    ----------
    default_handler : callable, optional
        Fallback for channels without a dedicated handler, such as ``print``.
    warning_handler, info_handler : callable, optional
        Receive warning or progress messages as strings.
    debug_handler : callable, optional
        Receive diagnostic messages, which may include exception objects.
    show_codes : bool, optional
        Prefix warnings and progress messages with their numeric codes.

    Examples
    --------
    Show progress and warnings without the debug log.

    >>> import matchering as mg
    >>> mg.log(info_handler=print, warning_handler=print, show_codes=True)

    After your last call to ``mg.process()``, turn logging off again.

    >>> mg.log()
    """
    global _defaults
    _defaults = _make_handlers(default_handler, warning_handler, info_handler, debug_handler, show_codes)


@contextmanager
def temporary_handlers(**kwargs) -> Generator[None, None, None]:
    """Override the log handlers in this context and restore them on exit."""
    token = _local.set(_make_handlers(**kwargs))
    try:
        yield
    finally:
        _local.reset(token)


def warning(*args, **kwargs):
    """Send a formatted message to the active warning handler."""
    handlers = _local.get(_defaults)
    handlers.warning(handlers.explain(*args, **kwargs))


def info(*args, **kwargs):
    """Send a formatted message to the active progress handler."""
    handlers = _local.get(_defaults)
    handlers.info(handlers.explain(*args, **kwargs))


def debug(*args, **kwargs):
    """Forward the original arguments to the active debug handler."""
    _local.get(_defaults).debug(*args, **kwargs)


def debug_line():
    """Separate processing stages in the debug log."""
    debug("-" * 40)
