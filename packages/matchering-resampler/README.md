# Matchering Resampler

**High-quality audio resampling. Just NumPy.**

## Installation

```sh
pip install matchering-resampler
```

## Quick start

```python
import numpy as np
from matchering_resampler import resample

t = np.arange(48_000) / 48_000
tone = np.sin(2 * np.pi * 440 * t)
audio = resample(tone, 48_000, 44_100)
assert audio.shape == (44_100,)
```

Pass mono audio as `(frames,)` or put one channel in each column of a
`(frames, channels)` array. Use positive, finite sample rates in Hz.

## Performance

Both libraries resampled the same 15 minutes of stereo white noise (`float64`)
from 48 to 44.1 kHz in memory, using the `kaiser_best` filter design.

| Metric | resampy 0.4.3 | Matchering Resampler 0.1.0 |
|---|---:|---:|
| Time | 20.97 s | **3.32 s** (6.3x as fast) |
| Peak process memory | 1,990 MiB | **1,316 MiB** (34% less) |
| Direct dependencies | 2 (NumPy, Numba) | **1** (NumPy) |

The maximum absolute difference across all 79,380,000 output samples was
`9.33e-15`. Speed depends on the sample rates.

We report medians of five runs per library on an AMD Ryzen AI 7 445 with
Windows 11 and Python 3.12.13. Each run started in a fresh process. We timed
the conversion after a warm-up and measured peak memory over the whole run.

Run the [benchmark](https://github.com/sergree/matchering/blob/master/tools/measure/bench_resampler.py)
from the repository root with [uv](https://docs.astral.sh/uv/).

```sh
uv run --python 3.12 tools/measure/bench_resampler.py
```

## How it works

The resampler reuses filter coefficients across frames. It reads past block
boundaries so the filter sees both sides of each cut. The design comes from
[resampy's `kaiser_best`](https://github.com/bmcfee/resampy/blob/0.4.3/resampy/filters.py#L10-L18).

The output length rounds down to a whole frame. Equal rates return a copy.
Floating-point samples keep their dtype. When the rate changes, integer PCM
becomes `float32` in the original sample units. No normalization or clipping.

[Matchering](https://github.com/sergree/matchering) uses this same resampler.
See the [mastering benchmark](https://github.com/sergree/matchering/blob/master/tools/measure/RESAMPLING.md)
for a test that includes file I/O and audio processing.
