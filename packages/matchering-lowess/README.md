# Matchering LOWESS

**Fast local regression for evenly spaced data. Just NumPy and SciPy.**

## Installation

```sh
pip install matchering-lowess
```

## Quick start

```python
import numpy as np
from matchering_lowess import smooth

x = np.linspace(0, 1, 8193)
noise = np.random.default_rng(42).normal(0, 0.1, x.size)
curve = np.sin(2 * np.pi * x) + noise
trend = smooth(curve, frac=0.0375, delta=0.001)
assert trend.shape == curve.shape
```

Pass one curve at a time. Sample positions run from 0 to 1 at equal intervals.
For irregular observations, use a smoother that accepts explicit coordinates.

## Performance

Each run used three different curves on a grid of 8,193 points with
`frac=0.0375` and `delta=0.001`. Matchering LOWESS reused the first curve's
weights for the second fit. The robust fit recomputed them.

| Metric | statsmodels 0.15.0 | Matchering LOWESS 0.1.0 |
|---|---:|---:|
| First fit | 16.282 ms | **3.537 ms** (4.6x as fast) |
| New curve, same grid | 15.809 ms | **0.237 ms** (66.7x as fast) |
| Robust fit (`it=2`) | 48.847 ms | **29.856 ms** (1.6x as fast) |
| Direct dependencies | 6 (including pandas) | **2** (NumPy, SciPy) |

All 33 curves matched the statsmodels output bit for bit in this test.

We report medians of 11 runs on an AMD Ryzen AI 7 445 with Windows 11 and
Python 3.12.13. Each run started in a fresh process. Timings exclude imports.

Run the [benchmark](https://github.com/sergree/matchering/blob/master/tools/measure/bench_lowess.py)
from the repository root with [uv](https://docs.astral.sh/uv/).

```sh
uv run --python 3.12 tools/measure/bench_lowess.py
```

## How it works

The smoother fits local lines using the
[statsmodels LOWESS algorithm](https://github.com/statsmodels/statsmodels/blob/v0.15.0/statsmodels/nonparametric/_smoothers_lowess.pyx).

- `frac` sets the fraction of finite samples in each local fit, from 0 to 1.
  A fit with too few effective neighbors keeps the original value.
- `it=0` fits once. Try `it=2` to reduce the influence of outliers.
- `delta=0.0` fits at every point. A positive value lets the smoother
  interpolate between fits. Units are fractions of the full x range.

The result is a `float64` array. NaNs and infinities leave gaps in the grid
and drop out of the result. Use `x[np.isfinite(curve)]` to line it up again.

[Matchering](https://github.com/sergree/matchering) smooths two EQ curves
on the same grid. With `it=0`, the smoother can reuse weights on grids with
`2**k + 1` finite samples and no gaps. It caches one grid at a time and
falls back to blocks for large fits.
