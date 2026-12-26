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

"""Shared definitions for the Matchering CLI."""

from __future__ import annotations

FFMPEG_HINT = "Matchering could not find FFmpeg. Install it and add it to PATH to decode this file. https://www.ffmpeg.org/download.html"
MP3_SAMPLE_RATES = (32000, 44100, 48000)


class UsageError(Exception):
    pass
