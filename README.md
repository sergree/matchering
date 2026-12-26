<p align="center">
  <a href="https://sergree.github.io/matchering/"><img src="https://raw.githubusercontent.com/sergree/matchering/master/images/logo.png" alt="Matchering"></a>
</p>

<p align="center">
  <a href="https://github.com/sergree/matchering/blob/master/LICENSE"><img src="https://img.shields.io/pypi/l/matchering" alt="License"></a>
  <a href="https://pypi.org/project/matchering/"><img src="https://img.shields.io/pypi/v/matchering" alt="PyPI"></a>
  <a href="https://pypi.org/project/matchering/"><img src="https://img.shields.io/pypi/pyversions/matchering" alt="Python versions"></a>
  <a href="https://doi.org/10.5281/zenodo.25668473"><img src="https://zenodo.org/badge/DOI/10.5281/zenodo.25668473.svg" alt="DOI 10.5281/zenodo.25668473"></a>
</p>

Free, open source audio mastering. Pick a [reference track](https://sergree.github.io/matchering/docs/reference.html) with the sound you want. Matchering uses it as a guide for loudness, tonal balance and stereo width.

- **[Master in your browser](https://sergree.github.io/matchering-web/)** with WebAssembly. No install. Your audio stays on your device.
- **[Run locally](https://github.com/sergree/matchering-web#run-locally)** for longer tracks or to master one album with another.
- **[Read the docs](https://sergree.github.io/matchering/docs/)** for the command line and Python API.

In [Benn Jordan's 2024 blind test](https://www.youtube.com/watch?v=wZRV2H4PK0Q&t=1061s), 472 listeners rated seven masters of one song. Only two professional mastering engineers scored higher than Matchering.

## Command line

[Install uv](https://docs.astral.sh/uv/getting-started/installation/), open a terminal in the folder with your tracks and use your own filenames. Put names with spaces in double quotes, like `"my mix.wav"`.

Mix first, reference second, master last. Pick a new name for each master.

```sh
uvx matchering mix.wav reference.wav master.wav
```

### Two albums. One command.

<p align="center">
  <a href="https://sergree.github.io/matchering/#developers"><img src="https://raw.githubusercontent.com/sergree/matchering/master/images/album.svg" alt="Matchering masters five tracks by ONOMARIKO using eight YOASOBI tracks as references."></a>
</p>

```sh
uvx matchering onomariko_album/ yoasobi_album/ masters/
```

Use your own folders and pick a new or empty one for the masters. Here, all eight references count equally for each mix. Five mixes in, five 16-bit WAVs out.

Compare [Wakaru Kana](https://sergree.github.io/matchering/#wakaru-kana) by [ONOMARIKO](https://suno.com/@onomariko) before and after mastering.

### Keep a reference handy

Save a reference profile once. Next time, use it in place of the original audio.

```sh
uvx matchering profile reference.wav -o studio.mgprofile
uvx matchering mix.wav studio.mgprofile studio.wav
```

[Blend references](https://sergree.github.io/matchering/docs/recipes.html#two-references) to take the level from one track and the EQ from another. See the [CLI guide](https://sergree.github.io/matchering/docs/cli.html) or run `uvx matchering --help`.

## Python

Use Python 3.11 or later. Run the example in the folder with your tracks.

```sh
python -m pip install matchering
```

Export 16-bit and 24-bit WAVs in one pass. Choose fresh output names. The Python API overwrites existing files.

```python
import matchering as mg

mg.log(print)

report = mg.process(
    target="mix.wav",
    reference="reference.wav",
    results=[
        mg.pcm16("master-16.wav"),
        mg.pcm24("master-24.wav"),
    ],
)
```

Leave out `mg.log(print)` for a quiet run. [Explore the examples](https://github.com/sergree/matchering/tree/master/examples) or [read the API reference](https://sergree.github.io/matchering/docs/api/mastering.html).

Matchering applies TPDF dither to 16-bit and 24-bit PCM masters by default. This changes the samples' least significant bits. To turn it off, use `--no-dither` or pass `dither=False` to `pcm16()`, `pcm24()` or `Result`.

In our [Windows 11 benchmark](https://github.com/sergree/matchering/blob/master/tools/measure/BASELINE.md), a five-minute mix took 3.2 seconds and used 1.08 GiB of RAM at peak without previews.

## Used by

[Ultimate Vocal Remover](https://github.com/Anjok07/ultimatevocalremovergui), [Songmastr](https://www.songmastr.com/), [MVSEP](https://mvsep.com/en) and [Claude AI Music Skills](https://github.com/bitwize-music-studio/claude-ai-music-skills) use Matchering.

[openDAW](https://github.com/andremichelle/openDAW/tree/main/crates/matchering) and [YuE2-Studio](https://github.com/timoncool/YuE2-Studio) have Rust ports of the algorithm.

Building something with Matchering? [Add a badge](https://github.com/sergree/matchering/blob/master/CONTRIBUTING.md#powered-by-matchering) to your project.

## Citation

If you use Matchering in your research, please cite the version you used. See [CITATION.cff](https://github.com/sergree/matchering/blob/master/CITATION.cff).

[Research](https://sergree.github.io/matchering/docs/research.html) | [Press](https://github.com/sergree/matchering/blob/master/PRESS.md) | [Changelog](https://github.com/sergree/matchering/blob/master/CHANGELOG.md) | [Contributing](https://github.com/sergree/matchering/blob/master/CONTRIBUTING.md)

---

**[Support Matchering on Tribute](https://web.tribute.tg/d/e85)**

[Thank you to our supporters](https://github.com/sergree/matchering/blob/master/SUPPORTERS.md)
