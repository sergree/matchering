# Processing time and peak memory

## Five-minute mix in 2.1.0

On December 26, 2026, we tested a local build of Matchering 2.1.0 on Windows 11 with Python 3.12.13, NumPy 2.5.5, SciPy 1.18.1, SoundFile 0.14.0 and psutil 7.2.2. Each run started in a fresh process and wrote one 16-bit WAV with the default settings.

| Previews | Median time | Peak RAM | Peak commit |
|---|---:|---:|---:|
| Off | 3.2 s | 1.08 GiB | 1.75 GiB |
| On | 3.3 s | 1.19 GiB | 1.89 GiB |

Each row shows the median time and the highest memory peaks across three runs. Peak RAM is the largest working set Windows reported for the process, also called its resident set size (RSS). Commit includes memory Windows has promised to the process even if it is outside RAM.

The mix is the first five minutes of `t_long_44100.wav`. The reference is `r_elec_44100.wav` (3 min 30 s). Both are synthetic stereo tracks at 44.1 kHz. To repeat the measurement, run these commands from the repository root with Matchering and psutil installed.

```sh
python tools/regress/synthetic.py .regress-audio/synthetic
python tools/measure/baseline.py --audio .regress-audio --only long_5min --repeat 3 --out .regress-audio/five-minute.md
```

## Development baseline

This baseline predates the new resampler, LOWESS implementation and convolution optimizations in 2.1.0.

Matchering 2.1.0.dev0, 2026-12-16. Each run uses a fresh process, the default `Config`, and one 16-bit WAV output.

- numpy 2.5.5, scipy 1.18.1, soundfile 0.14.0, resampy 0.4.3, statsmodels 0.15.0, psutil 7.2.2
- Windows 11, Python 3.12.13
- Windows reports peak committed memory (commit) and peak working set (RSS) for each process.
- We sample memory every 50 ms and at stage boundaries. Stage peaks may miss brief spikes.
- Each row shows the median elapsed time and highest memory peaks across 3 runs. Stage timings come from the run closest to the median.
- `long_5min` uses the first five minutes of the target from `long_15min` and the same reference.

| Case | Previews | FFmpeg | Time (s) | Peak RSS (GiB) | Peak commit (GiB) | Stage with highest sampled commit (GiB) | Limiter active |
|---|---|---|---:|---:|---:|---|---|
| normal_electronic | no | no | 3.3 | 1.01 | 1.68 | levels (1.68) | yes |
| normal_electronic | yes | no | 3.2 | 1.01 | 1.69 | frequencies (1.69) | yes |
| normal_rock | no | no | 3.1 | 1.04 | 1.71 | levels (1.71) | yes |
| normal_rock | yes | no | 3.5 | 1.04 | 1.71 | levels (1.69) | yes |
| normal_acoustic | no | no | 3.1 | 0.98 | 1.65 | levels (1.57) | yes |
| normal_acoustic | yes | no | 3.4 | 1.0 | 1.69 | frequencies (1.69) | yes |
| loud_reference | no | no | 1.1 | 0.34 | 1.01 | frequencies (1.00) | yes |
| loud_reference | yes | no | 1.3 | 0.34 | 1.04 | frequencies (1.04) | yes |
| target_48k | no | no | 3.6 | 0.41 | 1.05 | levels (1.04) | yes |
| target_48k | yes | no | 3.7 | 0.41 | 1.08 | frequencies (1.08) | yes |
| target_96k | no | no | 3.2 | 0.35 | 1.0 | levels (0.98) | yes |
| target_96k | yes | no | 3.4 | 0.35 | 1.0 | finalizing (0.97) | yes |
| reference_48k | no | no | 3.5 | 0.41 | 1.05 | levels (1.04) | yes |
| reference_48k | yes | no | 3.8 | 0.41 | 1.08 | frequencies (1.08) | yes |
| mono_target | no | no | 1.2 | 0.34 | 1.01 | levels (1.00) | yes |
| mono_target | yes | no | 1.5 | 0.34 | 1.04 | frequencies (1.04) | yes |
| mono_reference | no | no | 1.3 | 0.34 | 1.01 | levels (1.01) | yes |
| mono_reference | yes | no | 1.4 | 0.34 | 1.04 | frequencies (1.04) | yes |
| mp3_target | no | no | 1.2 | 0.34 | 1.01 | frequencies (1.00) | yes |
| mp3_target | yes | no | 1.5 | 0.34 | 1.04 | frequencies (1.04) | yes |
| mp3_reference | no | no | 1.2 | 0.34 | 1.01 | frequencies (1.00) | yes |
| mp3_reference | yes | no | 1.4 | 0.34 | 1.04 | frequencies (1.04) | yes |
| mp3_ffmpeg | no | yes | 1.2 | 0.34 | 1.01 | frequencies (1.00) | yes |
| mp3_ffmpeg | yes | yes | 1.4 | 0.34 | 1.04 | frequencies (1.04) | yes |
| long_15min | no | no | 9.4 | 2.79 | 3.5 | frequencies (3.50) | yes |
| long_15min | yes | no | 9.5 | 3.39 | 4.09 | frequencies (4.09) | yes |
| short | no | no | 0.4 | 0.13 | 0.82 | frequencies (0.82) | yes |
| short | yes | no | 0.4 | 0.13 | 0.82 | frequencies (0.82) | yes |
| hot_reference | no | no | 1.1 | 0.34 | 1.01 | frequencies (1.00) | yes |
| hot_reference | yes | no | 1.6 | 0.34 | 1.04 | frequencies (1.04) | yes |
| long_5min | no | no | 4.6 | 1.13 | 1.8 | levels (1.80) | yes |
| long_5min | yes | no | 4.7 | 1.21 | 1.91 | frequencies (1.91) | yes |

## Peak commit by stage (GiB)

| Case | Previews enabled | Loading | Levels | Frequencies | Correcting | Finalizing | Exporting | Previews |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| normal_electronic | no | 1.26 | 1.68 | 1.53 | 1.14 | 1.53 | 0.98 | - |
| normal_electronic | yes | 1.26 | 1.68 | 1.69 | 1.29 | 1.69 | 1.14 | 1.22 |
| normal_rock | no | 1.26 | 1.71 | 1.53 | 1.14 | 1.53 | 0.98 | - |
| normal_rock | yes | 1.24 | 1.69 | 1.69 | 1.29 | 1.69 | 1.14 | 1.18 |
| normal_acoustic | no | 1.26 | 1.57 | 1.53 | 1.14 | 1.53 | 0.98 | - |
| normal_acoustic | yes | 1.26 | 1.65 | 1.69 | 1.29 | 1.69 | 1.14 | 1.18 |
| loud_reference | no | 0.89 | 0.88 | 1.00 | 0.88 | 1.00 | 0.86 | - |
| loud_reference | yes | 0.85 | 0.90 | 1.04 | 0.92 | 1.02 | 0.90 | 0.94 |
| target_48k | no | 0.92 | 1.04 | 1.02 | 0.92 | 1.04 | 0.90 | - |
| target_48k | yes | 0.92 | 1.05 | 1.08 | 0.98 | 1.08 | 0.94 | 0.98 |
| target_96k | no | 0.89 | 0.98 | 0.94 | 0.89 | 0.93 | 0.88 | - |
| target_96k | yes | 0.89 | 0.93 | 0.95 | 0.91 | 0.97 | 0.90 | 0.94 |
| reference_48k | no | 0.96 | 1.04 | 1.04 | 0.92 | 1.04 | 0.90 | - |
| reference_48k | yes | 0.96 | 1.01 | 1.08 | 0.98 | 1.06 | 0.94 | 0.98 |
| mono_target | no | 0.76 | 1.00 | 1.00 | 0.88 | 0.98 | 0.86 | - |
| mono_target | yes | 0.76 | 0.98 | 1.04 | 0.92 | 1.04 | 0.90 | 0.94 |
| mono_reference | no | 0.89 | 1.01 | 1.00 | 0.88 | 1.00 | 0.86 | - |
| mono_reference | yes | 0.89 | 1.01 | 1.04 | 0.92 | 1.04 | 0.90 | 0.94 |
| mp3_target | no | 0.92 | 0.98 | 1.00 | 0.88 | 1.00 | 0.86 | - |
| mp3_target | yes | 0.88 | 0.94 | 1.04 | 0.94 | 1.04 | 0.90 | 0.94 |
| mp3_reference | no | 0.92 | 0.98 | 1.00 | 0.88 | 1.00 | 0.86 | - |
| mp3_reference | yes | 0.92 | 0.96 | 1.04 | 0.94 | 1.04 | 0.90 | 0.94 |
| mp3_ffmpeg | no | 0.76 | 0.98 | 1.00 | 0.90 | 1.00 | 0.86 | - |
| mp3_ffmpeg | yes | 0.76 | 0.99 | 1.04 | 0.94 | 1.04 | 0.90 | 0.94 |
| long_15min | no | 2.61 | 3.22 | 3.50 | 2.01 | 3.49 | 1.41 | - |
| long_15min | yes | 2.61 | 3.22 | 4.09 | 2.60 | 4.08 | 2.01 | 2.05 |
| short | no | 0.76 | 0.76 | 0.82 | 0.82 | 0.82 | 0.82 | - |
| short | yes | 0.76 | 0.76 | 0.82 | 0.82 | 0.82 | 0.82 | 0.82 |
| hot_reference | no | 0.92 | 0.98 | 1.00 | 0.90 | 1.00 | 0.86 | - |
| hot_reference | yes | 0.96 | 0.98 | 1.04 | 0.94 | 1.04 | 0.90 | 0.96 |
| long_5min | no | 1.38 | 1.80 | 1.71 | 1.22 | 1.71 | 1.02 | - |
| long_5min | yes | 1.38 | 1.80 | 1.91 | 1.41 | 1.91 | 1.22 | 1.25 |

## Stage timings for the slowest case

`long_15min` with previews.

| Stage | First sample (s) | Last sample (s) | Peak RSS (GiB) | Peak commit (GiB) |
|---|---:|---:|---:|---:|
| startup | 0.0 | 0.0 | 0.1 | 0.76 |
| loading | 0.0 | 0.9 | 1.94 | 2.61 |
| levels | 1.0 | 1.3 | 2.47 | 3.22 |
| frequencies | 1.4 | 6.1 | 3.39 | 4.09 |
| correcting | 6.1 | 6.4 | 1.88 | 2.6 |
| finalizing | 6.5 | 8.9 | 3.37 | 4.08 |
| exporting | 8.9 | 9.1 | 1.31 | 2.01 |
| previews | 9.2 | 9.4 | 1.35 | 2.05 |
| completed | 9.4 | 9.4 | 1.31 | 2.01 |
