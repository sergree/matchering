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
#     "matchering-resampler",
#     "numpy==2.5.5",
#     "resampy==0.4.3",
#     "numba==0.68.1",
#     "psutil==7.2.2; sys_platform == 'win32'",
# ]
# [tool.uv.sources]
# matchering-resampler = { path = "../../packages/matchering-resampler" }
# ///

# From the repository root: uv run --python 3.12 tools/measure/bench_resampler.py

import sys
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from importlib.metadata import version
from multiprocessing import get_context
from time import perf_counter

import numpy as np

SOURCE = 48_000
TARGET = 44_100
SECONDS = 15 * 60
TRIALS = 5


def peak_mib() -> float:
    """Peak resident memory for this process, including imports and audio buffers."""
    if sys.platform == "win32":
        import psutil

        return psutil.Process().memory_info().peak_wset / 2**20

    import resource

    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return peak / (2**20 if sys.platform == "darwin" else 1024)


def compare(samples: np.ndarray, reference: np.ndarray) -> None:
    """Compare every sample after recording the last resampy run's time and peak."""
    from matchering_resampler import resample

    difference = resample(samples, SOURCE, TARGET)
    difference -= reference
    error = np.abs(difference, out=difference).max()
    print(f"Max absolute difference: {error:.3g}", flush=True)
    if not np.isfinite(error) or error > 1e-12:
        raise ValueError("The resamplers disagree")


def measure(package: str, verify: bool) -> tuple[float, float]:
    if package == "resampy":
        import resampy  # ty: ignore[import-not-found]

        convert = partial(resampy.resample, axis=0, filter="kaiser_best")
    else:
        from matchering_resampler import resample as convert

    samples = np.random.default_rng(42).standard_normal((SECONDS * SOURCE, 2))
    convert(samples[: 5 * SOURCE], SOURCE, TARGET)
    start = perf_counter()
    output = convert(samples, SOURCE, TARGET)
    elapsed = perf_counter() - start
    peak = peak_mib()
    if output.shape != (SECONDS * TARGET, 2) or output.dtype != np.float64:
        raise ValueError(f"Unexpected output from {package}")
    if verify:
        compare(samples, output)
    return elapsed, peak


if __name__ == "__main__":
    print(f"Python {sys.version.split()[0]}, NumPy {np.__version__}, Numba {version('numba')}", flush=True)
    order = ("matchering-resampler", "resampy")
    results = {name: [] for name in order}
    for trial in range(TRIALS):
        for name in order:
            verify = name == "resampy" and trial == TRIALS - 1
            # A fresh process gives each run its own memory high-water mark
            with ProcessPoolExecutor(max_workers=1, mp_context=get_context("spawn")) as worker:
                seconds, peak = worker.submit(measure, name, verify).result()
            print(f"{trial + 1}/{TRIALS} {name}: {seconds:.3f} s, peak {peak:,.1f} MiB", flush=True)
            results[name].append((seconds, peak))
        order = order[::-1]

    medians = {name: np.median(rows, axis=0) for name, rows in results.items()}
    for name, (seconds, peak) in medians.items():
        print(f"{name} {version(name)}: median {seconds:.2f} s, median peak {peak:,.0f} MiB")
    print(f"Speedup: {medians['resampy'][0] / medians['matchering-resampler'][0]:.1f}x")
