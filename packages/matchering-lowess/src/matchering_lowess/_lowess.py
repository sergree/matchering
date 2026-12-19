# Matchering LOWESS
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
#
# LOWESS regression adapted from statsmodels
# https://github.com/statsmodels/statsmodels/blob/v0.15.0/statsmodels/nonparametric/_smoothers_lowess.pyx
#
# Copyright (C) 2006, Jonathan E. Taylor
# All rights reserved.
#
# Copyright (c) 2006-2008 Scipy Developers.
# All rights reserved.
#
# Copyright (c) 2009-2018 statsmodels Developers.
# All rights reserved.
#
#
# Redistribution and use in source and binary forms, with or without
# modification, are permitted provided that the following conditions are met:
#
#   a. Redistributions of source code must retain the above copyright notice,
#      this list of conditions and the following disclaimer.
#   b. Redistributions in binary form must reproduce the above copyright
#      notice, this list of conditions and the following disclaimer in the
#      documentation and/or other materials provided with the distribution.
#   c. Neither the name of statsmodels nor the names of its contributors
#      may be used to endorse or promote products derived from this software
#      without specific prior written permission.
#
#
# THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS"
# AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE
# IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE
# ARE DISCLAIMED. IN NO EVENT SHALL STATSMODELS OR CONTRIBUTORS BE LIABLE FOR
# ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL
# DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR
# SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER
# CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT
# LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY
# OUT OF THE USE OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH
# DAMAGE.

"""Local linear regression on an evenly spaced grid."""

from dataclasses import dataclass
from functools import lru_cache

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view
from numpy.typing import ArrayLike
from scipy.sparse import csr_matrix

_MAX_CACHE_BYTES = 32 * 1024**2
_BLOCK_ELEMENTS = 32768


@dataclass(frozen=True)
class _Grid:
    sites: np.ndarray
    left: np.ndarray
    fraction: np.ndarray

    def interpolate(self, values: np.ndarray) -> np.ndarray:
        if not self.left.size:
            return values
        fitted = self.fraction * values[self.left + 1] + (1 - self.fraction) * values[self.left]
        fitted[self.sites] = values
        return fitted


def _grid(x: np.ndarray, delta: float) -> _Grid:
    if delta <= 0:
        return _Grid(np.arange(x.size), np.empty(0, dtype=np.intp), np.empty(0))

    # Pick the last point within delta, reserving the endpoint for its own fit
    last = np.searchsorted(x[:-1], x + delta, side="right") - 1
    positions = [0]
    while positions[-1] < x.size - 1:
        i = positions[-1]
        positions.append(max(i + 1, int(last[i])))
    sites = np.array(positions)
    left = np.searchsorted(sites[1:-1], np.arange(x.size))
    start = x[sites[left]]
    return _Grid(sites, left, (x - start) / (x[sites[left + 1]] - start))


def _starts(x: np.ndarray, sites: np.ndarray, k: int) -> np.ndarray:
    # Each midpoint separates two windows of k nearest neighbors. Ties go left.
    return np.searchsorted((x[k:] + x[:-k]) / 2, x[sites])


def _row_sum(products: np.ndarray) -> np.ndarray:
    # statsmodels accumulates from left to right, including on robust passes
    return np.cumsum(products, axis=1, out=products)[:, -1:]


def _tricube(distance: np.ndarray) -> np.ndarray:
    t = 1 - distance * distance * distance
    return t * t * t


def _projection(
    windows: np.ndarray, centers: np.ndarray, robust: np.ndarray | None = None
) -> tuple[np.ndarray, np.ndarray]:
    """Return one row of local linear regression coefficients per fit."""
    radius = np.maximum(centers - windows[:, :1], windows[:, -1:] - centers)
    weights = _tricube(np.abs(windows - centers) / radius)
    if robust is not None:
        weights *= robust
    valid = np.count_nonzero(weights > 1e-12, axis=1) >= 2
    weights /= np.where(valid[:, None], weights.sum(axis=1, keepdims=True), 1.0)
    mean = _row_sum(weights * windows)
    dx = windows - mean
    # Multiplication can round differently from the pow() used by statsmodels
    variance = np.maximum(_row_sum(weights * np.float_power(dx, 2.0)), 1e-12)
    return weights * (1 + (centers - mean) * dx / variance), valid


def _window_means(windows: np.ndarray, weights: np.ndarray) -> np.ndarray:
    # Match the order of addition in _projection. For many windows, accumulate
    # one column at a time to avoid materializing all the products.
    if len(windows) < len(weights):
        return _row_sum(windows * weights).ravel()
    means = np.zeros(len(windows))
    for column, weight in zip(windows.T, weights, strict=True):
        means += column * weight
    return means


def _unique_windows(x: np.ndarray, sites: np.ndarray, starts: np.ndarray, k: int) -> tuple[np.ndarray, np.ndarray]:
    """Group identical projections on a grid with exactly representable spacing."""
    offset = sites - starts
    mid = k // 2
    interior = np.flatnonzero(offset == mid)
    if interior.size > 1:
        # A translation preserves distances but can change the rounding of the weighted mean.
        # Only fits with the same residual shift can share the entire projection.
        weights = _tricube(np.abs(x[:k] - x[mid]) / x[mid])
        weights /= weights.sum()
        start = starts[interior]
        stride = start[1] - start[0]
        if not np.all(np.diff(start) == stride):
            indices = np.arange(len(sites))
            return indices, indices
        windows = sliding_window_view(x, k)[start[0] : start[-1] + 1 : stride]
        means = _window_means(windows, weights)
        _, shifts = np.unique(x[sites[interior]] - means, return_inverse=True)
        offset[interior] = k + shifts.ravel()
    _, representatives, groups = np.unique(offset, return_index=True, return_inverse=True)
    return representatives, groups.ravel()


@lru_cache(maxsize=1)
def _prepare(n: int, k: int, delta: float) -> tuple[_Grid, csr_matrix] | None:
    """Cache only the grid and its linear operator. Mid and side share both."""
    x = np.linspace(0, 1, n)
    grid = _grid(x, delta)
    sites = grid.sites
    # Each CSR entry has a float64 coefficient and an int32 column index
    storage = sites.nbytes + grid.left.nbytes + grid.fraction.nbytes + 4 * (len(sites) + 1)
    if storage + 12 * len(sites) * k > _MAX_CACHE_BYTES:
        return None

    starts = _starts(x, sites, k)
    indices, groups = _unique_windows(x, sites, starts, k)
    windows = sliding_window_view(x, k)
    bank = np.empty((len(indices), k))
    block = max(1, _BLOCK_ELEMENTS // k)
    for i in range(0, len(indices), block):
        rows = indices[i : i + block]
        bank[i : i + block], valid = _projection(windows[starts[rows]], x[sites[rows], None])
        if not valid.all():
            return None

    columns = starts[:, None].astype(np.int32) + np.arange(k, dtype=np.int32)
    pointers = np.arange(len(sites) + 1, dtype=np.int32) * k
    matrix = csr_matrix((bank[groups].ravel(), columns.ravel(), pointers), shape=(len(sites), n))
    return grid, matrix


def _bisquare(errors: np.ndarray) -> np.ndarray:
    scale = 6 * np.median(errors)
    u = np.minimum(errors / scale, 1.0) if scale else (errors > 0).astype(float)
    return (1 - u * u) ** 2


def _smooth_blocks(x: np.ndarray, y: np.ndarray, k: int, it: int, delta: float) -> np.ndarray:
    grid = _grid(x, delta)
    starts = _starts(x, grid.sites, k)
    x_windows = sliding_window_view(x, k)
    y_windows = sliding_window_view(y, k)
    block = max(1, _BLOCK_ELEMENTS // k)
    fitted = y
    for iteration in range(it + 1):
        robust = sliding_window_view(_bisquare(np.abs(y - fitted)), k) if iteration else None
        values = np.empty(len(grid.sites))
        for i in range(0, len(values), block):
            left = starts[i : i + block]
            sites = grid.sites[i : i + block]
            weights, valid = _projection(x_windows[left], x[sites, None], None if robust is None else robust[left])
            # With fewer than two effective neighbors, keep the original sample
            estimates = _row_sum(weights * y_windows[left]).ravel()
            values[i : i + block] = np.where(valid, estimates, y[sites])
        fitted = grid.interpolate(values)
    return fitted


def smooth(array: ArrayLike, frac: float, it: int = 0, delta: float = 0.0) -> np.ndarray:
    """Smooth an evenly spaced curve with locally weighted linear regression.

    Parameters
    ----------
    array : array_like
        One real value per grid point. The grid spans 0 to 1. NaNs and
        infinities leave gaps in the grid and drop out of the result.
    frac : float
        Fraction of finite samples in each fit, from 0 to 1. Larger
        fractions smooth over a wider neighborhood. Each fit considers
        at least two neighbors when available.
    it : int, optional
        Number of extra passes that downweight outliers. Defaults to 0.
    delta : float, optional
        Distance over which to use linear interpolation between fits,
        expressed as a fraction of the full grid span. The default, 0,
        fits every finite point.

    Returns
    -------
    ndarray
        One ``float64`` estimate per finite observation, in input order.
        A fit with fewer than two effective neighbors keeps the original
        observation.

    Raises
    ------
    TypeError
        If the array has a nonnumeric, boolean, or complex dtype.
    ValueError
        If the input is not one-dimensional or a parameter is out of range.

    Notes
    -----
    With ``it=0``, a grid of ``2**k + 1`` finite samples and no gaps can
    reuse the previous fit's weights for another curve of the same size,
    neighborhood, and ``delta``. Large fits run in blocks instead.

    Examples
    --------
    >>> import numpy as np
    >>> from matchering_lowess import smooth
    >>> y = np.array([0., 1., 2., np.nan, 4., 5., 6.])
    >>> trend = smooth(y, frac=0.8)
    >>> np.testing.assert_allclose(trend, y[np.isfinite(y)], atol=1e-12)
    """
    if not 0 <= frac <= 1:
        raise ValueError("frac must be between 0 and 1")
    if not isinstance(it, (int, np.integer)) or it < 0:
        raise ValueError("it must be a nonnegative integer")
    if np.isnan(delta) or delta < 0:
        raise ValueError("delta must be nonnegative")
    y = np.asarray(array)
    if y.ndim != 1:
        raise ValueError("Expected a one-dimensional array")
    if y.dtype.kind not in "iuf":
        raise TypeError("Observations must be real numbers")
    y = np.asarray(y, dtype=np.float64)
    finite = np.isfinite(y)
    n = int(finite.sum())
    if n < 2:
        return y[finite]
    k = min(n, max(2, int(float(frac) * n + 1e-10)))
    delta = float(delta)

    # Only a power-of-two number of intervals gives exact binary spacing
    if it == 0 and n == len(y) and k >= 4 and ((n - 1) & (n - 2)) == 0:
        plan = _prepare(n, k, delta)
        if plan is not None:
            grid, matrix = plan
            return grid.interpolate(matrix @ y)

    x = np.linspace(0, 1, len(y))
    if n != len(y):
        x, y = x[finite], y[finite]
    return _smooth_blocks(x, y, k, int(it), delta)
