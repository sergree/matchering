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

import numpy as np
import pytest

from matchering import Config, check


@pytest.mark.parametrize("dtype", [np.float32, np.int16])
def test_check_resamples_mono_to_float32_stereo(dtype) -> None:
    data = np.zeros((5003, 1), dtype=dtype)
    data[100] = 100
    actual, rate = check(data, 48000, Config(), "reference")
    assert rate == 44100
    assert actual.dtype == np.float32
    assert actual.shape == (len(data) * rate // 48000, 2)
    assert actual.max() > 50
    np.testing.assert_array_equal(actual[:, 0], actual[:, 1])
