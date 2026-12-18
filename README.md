[![Buy Me A Coffee](https://www.buymeacoffee.com/assets/img/custom_images/orange_img.png)](https://t.me/tribute/app?startapp=de85)

# ![Matchering Logo](https://raw.githubusercontent.com/sergree/matchering/master/images/logo.png)

[![License](https://img.shields.io/pypi/l/matchering.svg)](https://pypi.python.org/pypi/matchering/)
[![PyPI Version](https://badge.fury.io/py/matchering.svg)](https://badge.fury.io/py/matchering)
[![PyPI Python Versions](https://img.shields.io/pypi/pyversions/matchering.svg)](https://pypi.python.org/pypi/matchering/)
[![Mentioned in Awesome Python](https://awesome.re/mentioned-badge.svg)](https://github.com/vinta/awesome-python)

## Command line

Pick a mix and a reference. [uv](https://docs.astral.sh/uv/) takes care of the installation.

```console
uvx matchering mix.wav reference.wav master.wav
```

Master a whole album with one reference. This keeps the folder structure, exports 16-bit and 24-bit WAVs, and saves a preview of each track.

```console
uvx matchering mixes/ ref.wav masters/ --recursive -b 16 -b 24 --preview
```

Matchering applies TPDF dither to 16-bit and 24-bit PCM masters by default. This changes the least significant bits of the samples. To turn it off, use `--no-dither` or pass `dither=False` to `pcm16()`, `pcm24()`, or `Result` in Python.

Run `uvx matchering --help` for all options. To install the `matchering` command, use `uv tool install matchering` or `pipx install matchering`.

Format support depends on your version of libsndfile. [FFmpeg](https://www.ffmpeg.org/download.html) can decode additional input formats.

In progress...

TODO: Update:

- Examples
- DOCKER.md
- LOG_CODES.md (move to the docs)
- PRESS.md
- SUPPORTERS.md
- Landing page
- This file
