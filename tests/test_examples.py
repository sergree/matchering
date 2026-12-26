"""
Matchering - Audio Matching and Mastering Python Library
Copyright (C) 2016-2027 Sergree

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.

This program is distributed in the hope that it will be useful,
but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
GNU General Public License for more details.

You should have received a copy of the GNU General Public License
along with this program.  If not, see <https://www.gnu.org/licenses/>.
"""

import runpy
import shutil
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

import matchering as mg

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


@pytest.fixture
def run_example(tmp_path, monkeypatch, audio):
    monkeypatch.chdir(tmp_path)
    shutil.copyfile(audio.reference, "reference.wav")

    def run(name: str, inputs: dict[str, Path]) -> Path:
        for filename, source in inputs.items():
            path = Path(filename)
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, path)

        script = str(EXAMPLES / f"{name}.py")
        runpy.run_path(script, run_name="__main__")
        output = Path("masters") / name
        with pytest.raises(SystemExit) as stopped:
            runpy.run_path(script, run_name="__main__")
        assert str(output) in str(stopped.value)
        return output

    return run


def test_export(run_example, audio) -> None:
    output = run_example("export", {"mix.wav": audio.target})
    assert sf.info(output / "master-16.wav").subtype == "PCM_16"
    assert sf.info(output / "master-24.wav").subtype == "PCM_24"
    assert sf.info(output / "master.flac").subtype == "PCM_24"
    assert sf.info(output / "session.wav").subtype == "FLOAT"
    assert sf.info(output / "before.flac").frames == sf.info(output / "after.flac").frames > 0


def test_album(run_example, audio) -> None:
    tracks = {"mixes/01.wav": audio.target, "mixes/02.WAV": audio.long_target}
    output = run_example("album", tracks)
    mg.Profile.load(output / "album.mgprofile")
    for filename, source in tracks.items():
        master = sf.info(output / Path(filename).name)
        assert master.subtype == "PCM_24"
        assert master.frames == sf.info(source).frames


def test_multiple_references(run_example, audio) -> None:
    output = run_example("multiple_references", {"mix.wav": audio.target, "tone.wav": audio.other_reference})
    split, _ = sf.read(output / "split.wav")
    blend, _ = sf.read(output / "blend.wav")
    assert not np.allclose(split, blend)


def test_compare_eq(run_example, audio, capsys) -> None:
    output = run_example("compare_eq", {"mix.wav": audio.target})
    lines = capsys.readouterr().out.splitlines()
    versions = []
    for strength, line in zip((0.0, 0.5, 1.0), lines, strict=True):
        master = output / f"eq-{strength}.wav"
        samples, _ = sf.read(master)
        assert all(not np.allclose(samples, other) for other in versions)
        versions.append(samples)
        assert str(master) in line and "LUFS" in line and "dBTP" in line
        assert "n/a" not in line
