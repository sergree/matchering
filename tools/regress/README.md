# Regression stand

The regression suite runs the working tree and a released version of Matchering on the same audio in separate environments. Both use the same versions of shared dependencies. Only the 2.0.6 environment needs `resampy` and `statsmodels`. The suite disables dither for comparison with 2.0.6. The [dither tests](../../tests/test_dither.py) check the default PCM exports separately.

## Run

```
python tools/regress/regress.py --resample-tolerance --convolution-tolerance
```

Keep `uv` and `ffmpeg` on `PATH`. If your Python environment lacks NumPy, SoundFile or SciPy, let `uv` supply them for this run.

```
uv run --with numpy --with soundfile --with scipy python tools/regress/regress.py --resample-tolerance --convolution-tolerance
```

A run downloads no audio. `uv` itself may fetch packages on the first run and keeps them in its cache; with `--offline` nothing touches the network and `uv` only uses its cache. The first run also writes about 0.5 GB of synthetic audio into `.regress-audio/`.

The last lines say it all: `15 cases, 15 passed, 0 failed` (`21 cases` with `--cc0`), and the errors outside the cases when there are any. Exit code is 0 or 1; 2 when the stand cannot start at all (bad arguments, no `uv`).

While you work, `--quick` runs only the fast synthetic cases (11 of 15, about 3 minutes) and takes neither own tracks nor `--cc0`. Run the full stand once before you hand a change over.

All the cases of one side run in a single process, so the import of the library is paid once. The working tree is put on `PYTHONPATH`. For a checkout with a `pyproject.toml`, the stand installs Matchering and its local workspace packages in editable mode. It skips dependency resolution so both sides use the same pinned audio libraries.

## What one case checks

CI compares undithered output with 2.0.6. The order of floating-point operations has changed in two places.

- If the base resampled audio, `--resample-tolerance` applies the limits below to the audio and EQ curves. The suite checks the base run's intermediate files, log and call count. Coded messages and the preview window must still match exactly.
- Otherwise, `--convolution-tolerance` allows rounding in WAV masters only when both logs show EQ convolution and the track exceeds twice the default filter length (8,192 frames). The same RMS and true peak limits apply. Each sample may move by at most one PCM step or, for FLOAT, one float32 step at full scale. Both MP3 previews and EQ curves must match exactly. In the debug log, the RMS correction may read `-0.0000 dB` or `0.0000 dB` for the same rounded gain.

Every case requests 16-bit and 24-bit PCM masters, two floating-point masters without limiting (one normalized), and previews of the target and the result. Each file must have the expected format and at least one frame. Strict mode also checks the following.

- Samples match bit for bit, in the same format, with no NaN or infinity anywhere.
- Previews come from the same window and match byte for byte.
- EQ curves and resampler output match exactly. The number of captured arrays agrees with the log.
- Logs match except for timings, paths and the numbering of references. For MP3, Vorbis and Opus read directly by SoundFile, the comparison adds one expected message to the 2.0.6 log in memory (3004 for a target, 2203 for a reference). FFmpeg already produced these messages in 2.0.6.
- Both runs succeed and pass every check specified for the case.

Anything else fails: a planned case that did not run on both sides, a runner that crashed, a missing or extra file or case on either side, a run that imported another matchering. Zero files against zero files is a failure.

## Options

| Option | Meaning |
|---|---|
| `--base matchering==2.0.6` | the release to compare with |
| `--audio-dir <folder>` | where the synthetic and CC0 audio lives (default `.regress-audio/` in the repository) |
| `--own <folder>` | your own tracks: audio and `cases.toml` in that folder, shown as `own_01`...; their path and names never reach the console, `run.log` or `meta.json` |
| `--resample-tolerance` | Apply the limits below only if the base resampled audio. |
| `--convolution-tolerance` | Allow rounding in masters after EQ convolution. Without any tolerance flags, all cases are strict. |
| `--tolerance` | Apply limits to every case. EQ may change by up to 0.05 dB and true peak may rise by up to 0.01 dB. The relative RMS difference must stay below -70 dB. |
| `--cc0` | add the CC0 tracks into `<audio folder>/cc0/`; off by default, and the only thing in a run that downloads audio |
| `--require-cc0` | with `--cc0`: fail when the tracks cannot be downloaded |
| `--offline` | forbid the network: `uv` may only use its cache. Not together with `--cc0` |
| `--quick` | for iterations: only the synthetic cases not marked `slow`, about 3 minutes; not together with `--own` or `--cc0` |
| `--python 3.12` | Python for both environments |
| `--keep` | keep the run folders to look at them. They hold local results of every case, your own tracks included |

## Audio

- **Synthetic** is the base. `synthetic.py` writes the same files on every run and on every machine; `synthetic.toml` in this folder holds the hashes and the stand stops when a file differs from them. The two mp3 hashes are informational: their bytes depend on the encoder build. Covers three genres, a loud reference, 48 and 96 kHz, mono, mp3, 15 minutes and a very short file.
- **CC0** adds real music, only with `--cc0`: nine tracks, six pairs. `cc_tracks.toml` lists each track with a link, its licence, the page that states it and a hash. A dead link or no network only skips the CC0 cases, with a note in the output.
- **Own** tracks are yours alone: the folder stays on your machine, nothing of it reaches git, CI or the output. Every audio file of the folder has to belong to a case, and every file named in a case has to be there.

## Files

| File | Role |
|---|---|
| `regress.py` | builds the environments, prepares the audio, runs and compares everything |
| `cases.toml` | the cases: target, reference, expectations |
| `run_case.py` | the cases of one side in one process of its environment (`--cases`, `--audio`, `--jobs`, `--out`) |
| `compare.py` | two run folders against each other; exit code 1 on anything wrong |
| `synthetic.py`, `synthetic.toml` | the generator and the hashes of its files |
| `cc_tracks.toml`, `constraints.txt` | CC0 tracks; version constraints for both environments |
| `true_peak.py` | true peak meter, 4x oversampling |
| `common.py` | cases, expected files, thresholds |
| `selftest.py` | the stand checks itself: every way to fool `compare.py` must fail |

## Changing the synthetic audio

Only on purpose. Edit `synthetic.py`, then run this where numpy, scipy and soundfile are installed, and commit both files together:

```
python tools/regress/synthetic.py <folder> --write-manifest
```

## Self test

```
python tools/regress/selftest.py
```

Run it where matchering can be imported. It needs about half a minute.
