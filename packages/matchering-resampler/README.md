# Matchering Resampler

**High-quality audio resampling. Just NumPy.**

```sh
pip install matchering-resampler
```

```python
import numpy as np
from matchering_resampler import resample

t = np.arange(48_000) / 48_000
tone = np.sin(2 * np.pi * 440 * t)
audio = resample(tone, 48_000, 44_100)
assert audio.shape == (44_100,)
```

Pass mono audio as `(frames,)` or put one channel in each column of a
`(frames, channels)` array. Supply positive, finite rates in Hz. The output
length rounds down to a whole frame. Equal rates return a copy.

Floating-point samples keep their dtype. When the rate changes, integer PCM
becomes `float32` in the original sample units. No normalization or clipping.

[Matchering](https://github.com/sergree/matchering) uses this same blockwise
resampler. It reuses filter coefficients across frames and reads past block
boundaries so the filter sees both sides of each cut. The filter design
comes from [resampy's `kaiser_best`](https://github.com/bmcfee/resampy/blob/0.4.3/resampy/filters.py#L10-L18).

[Benchmark and reproduction steps](https://github.com/sergree/matchering/blob/master/tools/measure/RESAMPLING.md)
