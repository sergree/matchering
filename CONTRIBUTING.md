# Contributing to Matchering

We take backward compatibility seriously. Especially when you can hear it.

## Where to start

- [Report a bug](https://github.com/sergree/matchering/issues/new?template=bug_report.yml) or [request a feature](https://github.com/sergree/matchering/issues/new?template=feature_request.yml).
- For larger changes, open an issue first so we can talk through the approach.
- Questions about using Matchering are welcome in [Issues](https://github.com/sergree/matchering/issues).
- To report a vulnerability, follow the [security policy](SECURITY.md).

## Set up your environment

Install [uv](https://docs.astral.sh/uv/), then run these commands.

```sh
git clone --branch develop https://github.com/sergree/matchering.git
cd matchering
uv sync
```

`uv sync` installs Matchering and both packages under `packages/` in editable mode. Without the installed metadata, importing directly from `src/` can raise `PackageNotFoundError` when Matchering looks up `__version__`.

## Run the checks

```sh
uv run ruff check .
uv run ruff format --check .
uv run ty check
uv run pytest
```

`pytest` skips the FFmpeg tests unless `ffmpeg` is on your `PATH`. To run just those tests, use `uv run pytest -m ffmpeg`.

## Preview the website

The guides live in `docs/`. Edit Python docstrings to update the API reference. The message tables come from the library. Sphinx downloads and caches the link indexes for Python and NumPy.

Building the documentation requires Python 3.13 or later. To preview changes with live reload, run this from the repository root.

```sh
uv run --python 3.13 --locked --group docs sphinx-autobuild --open-browser --watch src --watch packages docs build/docs
```

The Documentation workflow builds the site and runs the Python examples on synthetic audio. To build and check the whole site, run these commands from the repository root.

```sh
uv run --python 3.13 --locked --group docs sphinx-build -nW -d build/doctrees docs build/site/docs
uv run --python 3.13 --locked --group docs sphinx-build -W -b doctest -d build/doctrees docs build/doctest
uv run --python 3.13 --locked --group docs python tools/ci/build_site.py
```

To try the audio player, serve the built site over HTTP. Browsers can block audio requests when you open the HTML file directly.

```sh
python -m http.server 8000 --bind 127.0.0.1 --directory build/site
```

Open [the landing page](http://127.0.0.1:8000/) or [the guides](http://127.0.0.1:8000/docs/). After editing the landing page, rerun the last build command and refresh the page. If you change `landing/analytics.js`, rebuild the guides first. They use the same script.

On a pull request or a push to `develop`, you can also download the `site-preview` artifact and serve the extracted folder instead of `build/site`. Only a push to `master` can publish the site to GitHub Pages. Keep generated files out of Git.

## Check the audio

If you change audio processing, compare your output with Matchering 2.0.6 using the [audio regression tests](tools/regress/README.md). You'll need FFmpeg. The first run may download Python packages.

```sh
uv run python tools/regress/regress.py --quick --resample-tolerance --convolution-tolerance
```

Drop `--quick` to run the full suite before submitting your changes. Keep both tolerance flags when comparing with 2.0.6. The [regression suite](tools/regress/README.md) applies the class B limits below to resampled audio. At the original sample rate it allows only small rounding differences in masters after block convolution. EQ curves and previews must still match exactly.

The regression suite turns off dither to match 2.0.6. The [dither tests](tests/test_dither.py) cover the default 16-bit and 24-bit PCM exports separately.

| Class | What changes | What we check in 2.x |
|---|---|---|
| A | No changes to the math (e.g. memory optimizations or packaging) | Audio samples must match the version before your change bit for bit. |
| B | Different calculations, same intended sound (e.g. a new resampler) | Share the results for maintainer approval. Use `--tolerance` only if the change affects all cases. |
| C | A deliberate change in sound (e.g. a new limiter) | Keep it off by default. Dither is the only exception. The maintainer makes the final call after a blind listening test. |

For class B, all test cases must stay within these limits compared with 2.0.6.

- EQ curves may differ by at most 0.05 dB.
- The RMS level of the difference signal must be below -70 dB relative to the original output. For clips at least four seconds long, this check excludes one second at each end.
- True peak may rise by at most 0.01 dB.

## Keep the API compatible

- Preserve the names exported by [`src/matchering/__init__.py`](src/matchering/__init__.py). Keep existing defaults and positional arguments. Add new parameters at the end and make them optional.
- Other projects import `matchering.stages.main`, `matchering.defaults.Config`, `matchering.defaults.LimiterConfig`, `matchering.log.handlers.set_handlers`, `matchering.log.exceptions.ModuleError`, and `matchering.log.Code`. Keep these imports and calls working.
- Preserve the interfaces of `matchering.dsp`, `matchering.limiter`, `matchering.utils`, and `matchering.stage_helpers.match_levels`.
- Preserve existing [message codes](src/matchering/log/codes.py), [message text](src/matchering/log/explanations.py), and the `ModuleError` format `<4 digits>: <text>`. Add new codes as needed.

## Open a pull request

- Create a branch from `develop`. Push it to your fork and open a pull request against `develop`. Keep each pull request focused on one change.
- Follow [Conventional Commits](https://www.conventionalcommits.org/) for commit messages.
- Include a test for each bug fix or new feature.
- For user-facing changes, add an entry under `Unreleased` in the [changelog](CHANGELOG.md).

You're responsible for the code you submit, including AI-generated code. Be ready to explain what changed, why, and how you tested it.

## Powered by Matchering

If your project uses Matchering, you can add this badge to its README.

[![Powered by Matchering](images/powered-by-matchering.svg)](https://github.com/sergree/matchering)

```markdown
[![Powered by Matchering](https://raw.githubusercontent.com/sergree/matchering/master/images/powered-by-matchering.svg)](https://github.com/sergree/matchering)
```

## License

By contributing, you agree to license your contributions under [GPL-3.0-or-later](LICENSE).
