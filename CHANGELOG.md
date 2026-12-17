# Changelog

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## Unreleased

**Upgrading from 2.0.6?** You'll need Python 3.11 or later (previously 3.8 or later). The CLI now ships with Matchering. If you still use the standalone CLI, [download the latest `mg_cli.py`](https://github.com/sergree/matchering-cli/blob/master/mg_cli.py). Older copies fail on startup because they read package attributes that have been removed.

### Added

- Run `uvx matchering mix.wav reference.wav master.wav` to master a track from the command line. The new CLI accepts the original `mg_cli.py` flags as well as `--no-limiter` and `--dont-normalize`. It supports batch processing, multiple bit depths in one pass, WAV previews, and live progress. Use `--force` to overwrite existing results.
- `process()` now accepts a list of tracks in `reference`. You can still pass a single file path (including a `bytes` path) or a file-like object. ([#82](https://github.com/sergree/matchering/pull/82), [@soundsnep](https://github.com/soundsnep))
- `reference_weights_levels` and `reference_weights_frequencies` let you weight each reference independently for level matching and EQ. Invalid weights raise `ModuleError` with code `4105`.
- `analyze()` turns one or more reference tracks into a reusable `Profile`. Pass it to `process()` or save it as a `.mgprofile` file. The file stores the analysis and weights as JSON, without the audio. In a list, each profile counts as one reference and splits its weight among its tracks.
- `Config(eq_strength=...)` adjusts the matching EQ from `0.0` (off) to `1.0` (full strength, the default). Level matching and limiter settings are independent of EQ strength.
- `process()` now returns a `Report` with gain changes, mid and side EQ curves, peak gain reduction from the limiter, and details for each output. `report.to_dict()` returns a JSON-ready dictionary.
- Set `measure_loudness=True` to measure integrated loudness (LUFS) and true peak (dBTP) before and after mastering. Matchering measures mono input as dual mono and each master before quantization and encoding. Clips under 400 ms can still have a true peak even when loudness is `None`.
- Warning `3005` flags a nearly mono track that the EQ has widened considerably. If you hear more background noise, lower `eq_strength`.
- `matchering profile a.wav b.wav -o mix.mgprofile` saves a reusable profile. Use it in place of a reference track. Repeat `--reference` to add tracks or profiles, set their weights with `--weights-levels` and `--weights-frequencies`, and adjust the EQ with `--eq-strength`.
- `--report report.json` writes one JSON report for a track or an entire batch and adds loudness and true peak to the CLI summary. These measurements are off by default.
- You can import `ConfigError`, `LimiterConfig`, `ModuleError`, and `Code` directly from `matchering`. Existing import paths still work.
- The package includes a `py.typed` marker so type checkers can use its annotations.
- Automated tests, linting, formatting checks, and type checks in GitHub Actions. Audio regression tests compare the output with 2.0.6 bit for bit.

### Changed

- Matchering now requires `resampy>=0.4.3` and `statsmodels>=0.13.3`.
- Matchering now depends on `rich` for interactive CLI output.
- `import matchering` is faster. Matchering loads `statsmodels` and `resampy` on first use.
- Matchering processes long tracks faster and uses less memory. In our [15-minute Windows benchmark](tools/measure/BASELINE.md), peak committed memory fell by 27% without previews and 34% with previews compared with [73fc1a9](https://github.com/sergree/matchering/commit/73fc1a9fe2c1998d38af6344a86670c2fc279b04).
- `Config` and `LimiterConfig` now validate settings even under `python -O`. Failed checks raise `ConfigError` and name the offending field. `ConfigError` inherits from both `ValueError` and `AssertionError`, so existing `except AssertionError` handlers still work.
- `Result` now includes the file name in errors for missing extensions, unsupported formats, and incompatible subtypes.
- The source code now lives in `src/`. Builds use `uv_build` and `pyproject.toml` in place of `setup.py`, `requirements.txt`, and `MANIFEST.in`.
- Package metadata now identifies the license as `GPL-3.0-or-later` using SPDX.

### Removed

- Matchering no longer exports `__title__`, `__author__`, `__credits__`, `__maintainer__`, `__email__`, `__license__`, or `__copyright__`. `matchering.__version__` now comes from the installed package metadata. When working from source, run `uv sync` or `pip install -e .` before importing Matchering.
- The old landing page, `THOUGHTS.md`, `LIMITER_TEST.md`, `DOCKER_LINUX.md`, `DOCKER_MACOS.md`, `DOCKER_WINDOWS.md`, and `DOCKER_UPDATING.md`.

### Fixed

- Matchering creates missing directories for output files and previews. ([#8](https://github.com/sergree/matchering/issues/8))
- Loading a track through FFmpeg no longer fails with `4001` or `4101` when the output directory doesn't exist yet.
- Each `Config` instance now gets its own default limiter settings.
- Matchering rounds preview lengths, analysis steps, and fade durations to whole samples. Fractional values no longer cause a `TypeError`.
- On Windows, Matchering now handles non-ASCII file names passed as bytes.
- If libsndfile can't decode audio from a file-like object, Matchering now raises `ModuleError` with code `4001` (target) or `4101` (reference) instead of `TypeError`.
- Importing Matchering no longer triggers a SciPy deprecation warning.
- Passing `None`, an empty list, or an unsupported reference type now raises `ModuleError` with code `4106`. Missing or invalid profiles raise `4107`. A mismatch in sample rate or FFT size raises `4108`.
- If the mono mix has no usable signal, Matchering now raises `ModuleError` with code `4006` for the target or `4109` for a reference. The same codes apply when EQ is required but the signal falls entirely outside the analysis windows.
- Passing an empty reference list to `stages.main()` now raises `ModuleError` with code `4106` instead of `ZeroDivisionError`.

## 2.0.6 and earlier

See [GitHub Releases](https://github.com/sergree/matchering/releases).
