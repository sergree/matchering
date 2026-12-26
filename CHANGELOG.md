# Changelog

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## 2.1.0 - 2026-12-27

**Upgrading from 2.0.6?** You'll need Python 3.11 or later (previously 3.8 or later). The CLI now ships with Matchering. If you still use the standalone CLI, [download the latest `mg_cli.py`](https://github.com/sergree/matchering-cli/blob/master/mg_cli.py). Older copies fail on startup because they read package attributes that have been removed.

### Added

- [Documentation](https://sergree.github.io/matchering/docs/) for the CLI and all three Python packages, including recipes, API examples and a searchable [message code reference](https://sergree.github.io/matchering/docs/codes.html) that replaces `LOG_CODES.md`.
- Two standalone packages, [Matchering Resampler](packages/matchering-resampler) for audio and [Matchering LOWESS](packages/matchering-lowess) for evenly spaced data. Installing Matchering brings in both.
- Run `uvx matchering mix.wav reference.wav master.wav` to master a track from the command line. The new CLI accepts the original `mg_cli.py` flags as well as `--no-limiter` and `--dont-normalize`. It supports batch processing, multiple bit depths in one pass, WAV previews, and live progress. Use `--force` to overwrite existing results when you specify reference files.
- `uvx matchering mixes/ references/ masters/` masters an album using an equal blend of the tracks in a reference folder. You can also use a reference folder for a single mix. Choose a new output file or a new or empty output folder, even with `--force`.
- `process()` now accepts a list of tracks in `reference`. You can still pass a single file path (including a `bytes` path) or a file-like object. ([#82](https://github.com/sergree/matchering/pull/82), [@soundsnep](https://github.com/soundsnep))
- `reference_weights_levels` and `reference_weights_frequencies` let you weight each reference independently for level matching and EQ. `process()` and `analyze()` convert NumPy scalar weights to Python numbers so a saved profile reproduces the same mix. Invalid weights raise `ModuleError` with code `4105`.
- `analyze()` turns one or more reference tracks into a reusable `Profile`. Pass it to `process()` or save it as a `.mgprofile` file. The file stores the analysis and weights as JSON, without the audio. In a list, each profile counts as one reference and splits its weight among its tracks. Use `profile.validate(config)` to check a profile before processing a batch.
- `Config(eq_strength=...)` adjusts the matching EQ from `0.0` (off) to `1.0` (full strength, the default). Level matching and limiter settings are independent of EQ strength.
- Warning `3005` flags a nearly mono track that the EQ has widened considerably. If you hear more background noise, lower `eq_strength`.
- `process()` now returns a `Report` with gain changes, mid and side EQ curves, peak gain reduction from the limiter, and details for each output. `report.to_dict()` returns a JSON-ready dictionary.
- Set `measure_loudness=True` to measure integrated loudness (LUFS) and true peak (dBTP) before and after mastering. Matchering measures mono input as dual mono and each master before quantization and encoding. Clips under 400 ms can still have a true peak even when loudness is `None`.
- `matchering profile a.wav b.wav -o mix.mgprofile` saves a reusable profile. Use it in place of a reference track. Repeat `--reference` to add tracks or profiles, set their weights with `--weights-levels` and `--weights-frequencies`, and adjust the EQ with `--eq-strength`.
- `--report report.json` writes one JSON report for a track or an entire batch and adds loudness and true peak to the CLI summary. These measurements are off by default.
- `--sample-rate` sets the output sample rate in Hz (default 44100). Use `auto` to match each target, including tracks decoded by FFmpeg. Both modes support 32000, 44100, 48000, 88200, 96000, 176400, and 192000 Hz. MP3 output supports only the first three. Use `matchering profile --sample-rate N` to create a profile at a specific rate. ([matchering-cli#6](https://github.com/sergree/matchering-cli/pull/6), [@mlavrinenko](https://github.com/mlavrinenko))
- `Config(fft_size="auto")` uses 8192 samples at 88.2 and 96 kHz, 16384 at 176.4 and 192 kHz, and 4096 at other rates. This preserves bass resolution at higher sample rates. The CLI selects the FFT size automatically. The Python API still defaults to 4096.
- TPDF dither is on by default for 16-bit and 24-bit PCM output. It changes the least significant bits of the samples. To disable it, use `--no-dither` in the CLI or pass `dither=False` to `Result`, `pcm16()`, or `pcm24()`. Floating-point output, MP3, Ogg Vorbis, and CLI previews are unaffected. ([#27](https://github.com/sergree/matchering/issues/27))
- In `Report.to_dict()` and CLI reports, each result has a `dither` field that shows whether dither was applied. CLI reports also include the actual `sample_rate` and `fft_size` for each processed track.
- You can import `ConfigError`, `LimiterConfig`, `ModuleError`, and `Code` directly from `matchering`. Existing import paths still work.
- `ModuleError` exposes `code` and `message` separately. Its string representation is unchanged.
- The Python API now includes docstrings with examples for mastering, reference profiles, resampling, and LOWESS smoothing.
- The package includes a `py.typed` marker so type checkers can use its annotations.
- Automated tests, linting, formatting checks, and type checks in GitHub Actions. Audio regression tests compare undithered output with 2.0.6 using [documented limits](tools/regress/README.md).

### Changed

- Earlier versions could silently clip peaks above 0 dBFS during integer export. If a master or preview exceeds that limit in a non-floating-point format, error `4203` now stops export before writing any audio for that track. Use a float WAV to preserve those peaks or enable the limiter.
- On the [Matchering website](https://sergree.github.io/matchering/#listen), you can switch between a mix and its master or let the player alternate every six seconds.
- Matchering now resamples audio in blocks using NumPy and the same [`kaiser_best` filter](https://github.com/bmcfee/resampy/blob/0.4.3/resampy/filters.py#L10-L18) as 2.0.6. In our [Windows benchmark](tools/measure/RESAMPLING.md), converting 15 minutes of stereo audio from 48 to 44.1 kHz took 3.32 seconds, down from 24.48. Small rounding differences are possible. Matchering no longer requires `resampy`, `numba`, or `llvmlite`.
- Matchering now smooths EQ curves with NumPy and SciPy. On the default frequency grid, it reuses the LOWESS weights across mid and side and between tracks. Matchering no longer requires `statsmodels` or `pandas`.
- The matching EQ now uses `scipy.interpolate.make_interp_spline` instead of the legacy `interp1d`. EQ curves and output samples matched bit for bit in regression tests.
- The matching EQ now uses overlap-add convolution to process long tracks faster. Rounding can affect the last bit of some samples.
- Matchering computes spectra with a real FFT on nonoverlapping blocks and scans preview windows one at a time. This avoids oversized array views on 32-bit platforms.
- Matchering reuses the target spectra across references, allocates fewer temporary arrays in the limiter, and processes dither and loudness measurements in smaller blocks.
- Matchering now depends on `rich` for interactive CLI output.
- Matchering processes long tracks faster and uses less memory. In our [15-minute Windows benchmark](tools/measure/BASELINE.md), peak committed memory fell by 27% without previews and 34% with previews compared with [73fc1a9](https://github.com/sergree/matchering/commit/73fc1a9fe2c1998d38af6344a86670c2fc279b04).
- `Config` and `LimiterConfig` now validate settings even under `python -O`. Failed checks raise `ConfigError` and name the offending field. `ConfigError` inherits from both `ValueError` and `AssertionError`, so existing `except AssertionError` handlers still work.
- `Result` now includes the file name in errors for missing extensions, unsupported formats, and incompatible subtypes.
- The CLI explains how to resolve sample rate and FFT size mismatches when using a profile (error `4108`).
- Masters now include a short credit in formats that support comments.
- The source code now lives in `src/`. Builds use `uv_build` and `pyproject.toml` in place of `setup.py`, `requirements.txt`, and `MANIFEST.in`.
- Package metadata now identifies the license as `GPL-3.0-or-later` using SPDX.
- Reworked the [Python examples](examples/) into four scripts for exporting masters and previews, processing an album, blending references and comparing EQ strengths. Each script writes to its own folder.

### Removed

- Matchering no longer exports `__title__`, `__author__`, `__credits__`, `__maintainer__`, `__email__`, `__license__`, or `__copyright__`. `matchering.__version__` now comes from the installed package metadata. When working from source, run `uv sync` or `pip install -e .` before importing Matchering.
- `THOUGHTS.md`, `LIMITER_TEST.md`, `DOCKER_LINUX.md`, `DOCKER_MACOS.md`, `DOCKER_WINDOWS.md`, and `DOCKER_UPDATING.md`.

### Fixed

- Matchering can now master a repeating loop even when rounding puts the average level just above the loudest section.
- Matchering rejects non-finite audio samples and checks each master before writing any output. A damaged reference profile that causes numerical overflow now raises error `4107`.
- Very short tracks now report `4003` or `4103` based on their length after resampling. Invalid FFT and limiter window sizes raise `ConfigError`.
- Matchering creates missing directories for output files and previews. ([#8](https://github.com/sergree/matchering/issues/8))
- MP3, Vorbis and Opus files decoded directly by SoundFile now trigger warning `3004` for the mix or informational message `2203` for a reference.
- Loading a track through FFmpeg no longer fails with `4001` or `4101` when the output directory doesn't exist yet. Matchering also cleans up partial WAV files after a decoding error.
- Each `Config` instance now gets its own default limiter settings.
- `Config` now raises `ConfigError` immediately if `lowess_frac` exceeds 1.
- Matchering rounds preview lengths, analysis steps, and fade durations to whole samples. Fractional values no longer cause a `TypeError`.
- On Windows, Matchering now handles non-ASCII file names passed as bytes.
- If libsndfile can't decode audio from a file-like object, Matchering now raises `ModuleError` with code `4001` (target) or `4101` (reference) instead of `TypeError`.
- Importing Matchering no longer triggers a SciPy deprecation warning.
- Passing `None`, an empty list, or an unsupported reference type now raises `ModuleError` with code `4106`. Missing or invalid profiles raise `4107`. A mismatch in sample rate or FFT size raises `4108`.
- If the mono mix has no usable signal, Matchering now raises `ModuleError` with code `4006` for the target or `4109` for a reference. The same codes apply when EQ is required but the signal falls entirely outside the analysis windows.
- Passing an empty reference list to `stages.main()` now raises `ModuleError` with code `4106` instead of `ZeroDivisionError`.

## 2.0.6 and earlier

See [GitHub Releases](https://github.com/sergree/matchering/releases).
