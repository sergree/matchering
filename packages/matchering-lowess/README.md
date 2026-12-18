# Matchering LOWESS

**Fast local regression for evenly spaced data.**

```sh
pip install matchering-lowess
```

```python
import numpy as np
from matchering_lowess import smooth

x = np.linspace(0, 1, 8193)
noise = np.random.default_rng(42).normal(0, 0.1, x.size)
curve = np.sin(2 * np.pi * x) + noise
trend = smooth(curve, frac=0.1)
```

Pass one series of values. The sample positions are evenly spaced from
0 to 1. For irregular observations, use a smoother that accepts explicit
coordinates.

- `frac` sets the fraction of finite samples in each local fit, from 0 to 1.
  A fit with too few effective neighbors keeps the original value.
- `it=0` fits once. Try `it=2` to reduce the influence of outliers.
- `delta=0.0` fits at every point. A positive value lets the smoother
  interpolate between fits. Units are fractions of the full x range.

The result is a `float64` array. NaNs and infinities leave gaps in the grid
and drop out of the result. Use `x[np.isfinite(curve)]` to line it up again.

[Matchering](https://github.com/sergree/matchering) smooths two EQ curves
on the same grid. For repeated fits with `it=0`, the smoother can reuse
the weights on grids with `2**k + 1` finite samples and no gaps. It caches
one grid at a time and falls back to blocks for large fits.

Built with NumPy and SciPy. The regression follows
[statsmodels LOWESS](https://github.com/statsmodels/statsmodels/blob/v0.15.0/statsmodels/nonparametric/_smoothers_lowess.pyx).
