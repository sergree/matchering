# Resampling benchmark

We compared the NumPy resampler with [5b5bfde](https://github.com/sergree/matchering/commit/5b5bfdea5adaf5455c581c6ecba54857529969e3), which used resampy 0.4.3. Both use the [kaiser_best filter](https://github.com/bmcfee/resampy/blob/0.4.3/resampy/filters.py#L10-L18). Matchering skips this step when both inputs already match the processing rate.

| Stereo audio, 48 to 44.1 kHz | resampy | NumPy | Speedup |
|---|---:|---:|---:|
| Resample 15 minutes in memory | 24.48 s | 3.32 s | 7.4x |
| Master a 60-second track | 2.27 s | 1.12 s | 2.0x |

These are separate tests. The first times `mg.check` on a stereo float64 array, including input validation. Peak process working set during that test fell from 2,043 to 1,372 MiB. The second runs the [target_48k case](../regress/cases.toml) with a 44.1 kHz reference. It includes file I/O and writes one 24-bit WAV without dither or previews.

The [standalone resampler benchmark](../../packages/matchering-resampler/README.md#performance) times the resampling functions directly, without `mg.check`. It uses five runs per library.

## How to repeat the timing

We ran each version in a separate process on an AMD Ryzen AI 7 445 laptop plugged into AC power, with Windows 11, Python 3.12.13, NumPy 2.5.5, SciPy 1.18.1, SoundFile 0.14.0 and statsmodels 0.15.0. Times are medians after warm-up, with three runs for resampling and five for mastering. Other rate pairs and hardware can give different results.

From the repository root, run `python tools/regress/synthetic.py .regress-audio/synthetic` with FFmpeg on your path. Run this snippet once in each environment.

```python
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from timeit import repeat

import matchering as mg
import numpy as np

config = mg.Config(internal_sample_rate=44100)
audio = Path(".regress-audio/synthetic")
samples = np.random.default_rng(42).standard_normal((900 * 48000, 2))


def convert():
    return mg.check(samples, 48000, config, "reference")


mg.check(samples[:48000], 48000, config, "reference")
times = repeat(convert, number=1, repeat=3)
print("Resampling", times, median(times), flush=True)
del samples

with TemporaryDirectory() as folder:
    output = mg.pcm24(Path(folder) / "master.wav", dither=False)

    def master():
        mg.process(audio / "t_elec_48000.wav", audio / "r_elec60_44100.wav", [output], config)

    master()
    times = repeat(master, number=1, repeat=5)
    print("Mastering", times, median(times), flush=True)
```
