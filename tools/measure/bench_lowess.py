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

# /// script
# requires-python = ">=3.12"
# dependencies = [
#     "matchering-lowess",
#     "numpy==2.5.5",
#     "scipy==1.18.1",
#     "statsmodels==0.15.0",
# ]
# [tool.uv.sources]
# matchering-lowess = { path = "../../packages/matchering-lowess" }
# ///

# From the repository root: uv run --python 3.12 tools/measure/bench_lowess.py

import sys
from concurrent.futures import ProcessPoolExecutor
from importlib.metadata import version
from multiprocessing import get_context
from time import perf_counter

import numpy as np
from statsmodels.nonparametric.smoothers_lowess import lowess  # ty: ignore[import-not-found]

from matchering_lowess import smooth

POINTS = 8193
FRAC = 0.0375
DELTA = 0.001
CASES = ("First fit", "New curve on the same grid", "Robust fit (it=2)")


def trial(seed: int) -> tuple[np.ndarray, bool]:
    grid = np.linspace(0, 1, POINTS)
    curves = np.random.default_rng(seed).standard_normal((3, POINTS))

    def baseline(y: np.ndarray, it: int) -> np.ndarray:
        return lowess(y, grid, frac=FRAC, it=it, delta=DELTA, is_sorted=True, return_sorted=False)

    def candidate(y: np.ndarray, it: int) -> np.ndarray:
        return smooth(y, frac=FRAC, it=it, delta=DELTA)

    times = np.empty((2, 3))
    outputs = np.empty((2, 3, POINTS))
    order = (0, 1) if seed % 2 == 0 else (1, 0)
    for row in order:
        fit = (baseline, candidate)[row]
        for col, it in enumerate((0, 0, 2)):
            start = perf_counter()
            result = fit(curves[col], it)
            times[row, col] = (perf_counter() - start) * 1000
            if result.shape != (POINTS,) or result.dtype != np.float64:
                raise ValueError(f"Unexpected output from {fit.__name__}")
            outputs[row, col] = result
            del result

    expected, actual = outputs
    np.testing.assert_allclose(actual, expected, rtol=0, atol=1e-12, equal_nan=False)
    return times, actual.tobytes() == expected.tobytes()


if __name__ == "__main__":
    print(f"Python {sys.version.split()[0]}, NumPy {np.__version__}, SciPy {version('scipy')}")
    print(f"statsmodels {version('statsmodels')} vs matchering-lowess {version('matchering-lowess')}", flush=True)

    # Each first fit starts in a fresh interpreter, with imports outside the timer
    results = []
    for seed in range(11):
        with ProcessPoolExecutor(max_workers=1, mp_context=get_context("spawn")) as worker:
            results.append(worker.submit(trial, seed).result())

    reference, measured = np.median([times for times, _ in results], axis=0)
    for name, old, new in zip(CASES, reference, measured, strict=True):
        print(f"{name}: {old:.3f} ms vs {new:.3f} ms ({old / new:.1f}x)")
    print(f"Bitwise identical trials: {sum(exact for _, exact in results)}/{len(results)}")
