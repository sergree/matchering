# Baseline: wall time and peak memory

matchering 2.0.6 from this environment, 2026-12-13. One job per fresh process, default `Config`, one 16-bit result.

- numpy 2.5.5; scipy 1.18.1; soundfile 0.14.0; resampy 0.4.3; statsmodels 0.15.0; psutil 7.2.2
- Windows 11, Python 3.12.13
- Commit is the memory the system promised to the process (peak pagefile use); RSS is what it held in RAM.
- One run per row: compare rows with each other, not with other machines.

| Case | Previews | Through ffmpeg | Wall, s | Peak RSS, GB | Peak commit, GB | Heaviest stage (commit, GB) | Limiter needed |
|---|---|---|---:|---:|---:|---|---|
| normal_electronic | no | no | 7.6 | 1.35 | 2.04 | frequencies (2.04) | yes |
| normal_electronic | yes | no | 8.3 | 1.5 | 2.19 | previews (2.19) | yes |
| normal_rock | no | no | 6.8 | 1.38 | 2.07 | frequencies (2.07) | yes |
| normal_rock | yes | no | 8.7 | 1.5 | 2.19 | previews (2.19) | yes |
| normal_acoustic | no | no | 6.8 | 1.34 | 2.03 | finalizing (2.03) | yes |
| normal_acoustic | yes | no | 7.0 | 1.5 | 2.19 | previews (2.19) | yes |
| loud_reference | no | no | 2.1 | 0.48 | 1.17 | frequencies (1.17) | yes |
| loud_reference | yes | no | 3.0 | 0.48 | 1.17 | frequencies (1.17) | yes |
| target_48k | no | no | 7.6 | 0.52 | 1.19 | frequencies (1.19) | yes |
| target_48k | yes | no | 7.4 | 0.52 | 1.19 | frequencies (1.19) | yes |
| target_96k | no | no | 5.8 | 0.43 | 1.06 | frequencies (1.05) | yes |
| target_96k | yes | no | 4.8 | 0.43 | 1.06 | frequencies (1.05) | yes |
| reference_48k | no | no | 6.9 | 0.52 | 1.19 | frequencies (1.19) | yes |
| reference_48k | yes | no | 5.0 | 0.52 | 1.19 | frequencies (1.19) | yes |
| mono_target | no | no | 1.8 | 0.48 | 1.17 | frequencies (1.17) | yes |
| mono_target | yes | no | 2.3 | 0.48 | 1.17 | frequencies (1.17) | yes |
| mono_reference | no | no | 2.5 | 0.48 | 1.17 | frequencies (1.17) | yes |
| mono_reference | yes | no | 2.3 | 0.48 | 1.17 | frequencies (1.17) | yes |
| mp3_target | no | no | 2.2 | 0.48 | 1.17 | frequencies (1.17) | yes |
| mp3_target | yes | no | 2.6 | 0.48 | 1.17 | frequencies (1.17) | yes |
| mp3_reference | no | no | 2.2 | 0.48 | 1.17 | frequencies (1.17) | yes |
| mp3_reference | yes | no | 3.0 | 0.48 | 1.17 | frequencies (1.17) | yes |
| mp3_ffmpeg | no | yes | 2.3 | 0.48 | 1.17 | frequencies (1.17) | yes |
| mp3_ffmpeg | yes | yes | 2.0 | 0.48 | 1.17 | frequencies (1.17) | yes |
| long_15min | no | no | 16.7 | 4.16 | 4.85 | finalizing (4.85) | yes |
| long_15min | yes | no | 25.7 | 5.4 | 6.1 | previews (6.10) | yes |
| short | no | no | 0.1 | 0.18 | 0.86 | frequencies (0.86) | yes |
| short | yes | no | 0.1 | 0.18 | 0.86 | correcting (0.86) | yes |
| hot_reference | no | no | 1.4 | 0.48 | 1.17 | frequencies (1.17) | yes |
| hot_reference | yes | no | 2.5 | 0.48 | 1.17 | frequencies (1.17) | yes |

## Stages of the longest case

`long_15min` with previews.

| Stage | From, s | To, s | Max RSS, GB | Max commit, GB |
|---|---:|---:|---:|---:|
| startup | 0.0 | 0.0 | 0.17 | 0.83 |
| loading | 0.0 | 1.9 | 1.84 | 2.68 |
| levels | 1.9 | 3.2 | 2.6 | 3.43 |
| frequencies | 3.2 | 13.9 | 3.98 | 4.67 |
| correcting | 13.9 | 15.4 | 3.85 | 4.56 |
| finalizing | 15.4 | 20.4 | 4.16 | 4.85 |
| exporting | 20.4 | 21.8 | 1.95 | 2.64 |
| previews | 21.9 | 25.5 | 5.4 | 6.1 |
| completed | 25.6 | 25.7 | 1.36 | 2.05 |
