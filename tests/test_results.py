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

import re

import pytest

from matchering import Result, pcm16, pcm24


def test_result_keeps_its_settings() -> None:
    result = Result("out.wav", "PCM_24", use_limiter=False, normalize=False)
    assert (result.file, result.subtype, result.use_limiter, result.normalize) == ("out.wav", "PCM_24", False, False)
    default = Result("out.flac", "PCM_16")
    assert (default.use_limiter, default.normalize, default.dither) == (True, True, True)
    assert not Result("out.flac", "PCM_16", dither=False).dither


def test_pcm16_and_pcm24_are_results() -> None:
    assert vars(pcm16("out.wav")) == vars(Result("out.wav", "PCM_16"))
    assert vars(pcm24("out.wav")) == vars(Result("out.wav", "PCM_24"))


BAD_RESULTS = [
    pytest.param("out", "PCM_16", "the file name has no extension", id="no-extension"),
    pytest.param("out.xyz", "PCM_16", "XYZ is not a supported output format", id="unknown-format"),
    pytest.param("out.wav", "NOPE", "the WAV format does not have the NOPE subtype", id="unknown-subtype"),
]


@pytest.mark.parametrize(("file", "subtype", "reason"), BAD_RESULTS)
def test_a_result_that_cannot_be_saved_is_rejected(file: str, subtype: str, reason: str) -> None:
    with pytest.raises(TypeError, match=re.escape(f"Cannot save the result to '{file}': {reason}")):
        Result(file, subtype)
