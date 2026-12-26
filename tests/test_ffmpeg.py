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

import io
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

import matchering
from matchering import cli
from matchering._cli import FFMPEG_HINT, references
from matchering.log import Code, ModuleError

SAMPLE_RATE = 44100
TARGET_SAMPLES = 132300


def encode_to_m4a(source: Path, destination: Path) -> None:
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-i", str(source), "-c:a", "aac", "-b:a", "192k", str(destination)],
        check=True,
    )


def read_result(result: Path) -> np.ndarray:
    data, sample_rate = sf.read(result, always_2d=True)
    assert sample_rate == SAMPLE_RATE
    assert data.shape[1] == 2
    assert abs(data.shape[0] - TARGET_SAMPLES) < SAMPLE_RATE // 10
    return data


needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg is not installed")


@pytest.mark.ffmpeg
@needs_ffmpeg
def test_m4a_target_and_a_result_folder_that_does_not_exist(audio, tmp_path, log) -> None:
    target = tmp_path / "target.m4a"
    encode_to_m4a(audio.target, target)
    # libsndfile alone cannot read this file, so the way through ffmpeg is what gets checked here
    with pytest.raises(RuntimeError):
        sf.read(target)
    result = tmp_path / "new folder" / "result.wav"
    matchering.process(str(target), str(audio.reference), [matchering.pcm16(str(result))])
    assert sorted(path.name for path in result.parent.iterdir()) == ["result.wav"]
    assert 0.05 < np.abs(read_result(result)).max() <= 1.0
    assert any("with ffmpeg" in str(item) for item in log.debug)
    assert log.warning == [
        "3004: Presumably the TARGET audio format is lossy. "
        "It is highly recommended to use lossless audio formats (WAV, FLAC, AIFF)"
    ]


@pytest.mark.ffmpeg
@needs_ffmpeg
def test_cli_batch_accepts_a_reference_decoded_by_ffmpeg(audio, tmp_path: Path) -> None:
    folder = tmp_path / "songs"
    folder.mkdir()
    shutil.copyfile(audio.target, folder / "song.wav")
    reference = tmp_path / "ref.m4a"
    encode_to_m4a(audio.reference, reference)
    out = tmp_path / "out"
    assert cli.main([str(folder), str(reference), str(out), "-q"]) == 0
    assert (out / "song.wav").is_file()


@pytest.mark.ffmpeg
@needs_ffmpeg
def test_m4a_reference_and_a_result_folder_that_does_not_exist(audio, tmp_path, log) -> None:
    reference = tmp_path / "reference.m4a"
    encode_to_m4a(audio.reference, reference)
    with pytest.raises(RuntimeError):
        sf.read(reference)
    result = tmp_path / "new folder" / "result.wav"
    matchering.process(str(audio.target), str(reference), [matchering.pcm16(str(result))])
    assert sorted(path.name for path in result.parent.iterdir()) == ["result.wav"]
    assert 0.05 < np.abs(read_result(result)).max() <= 1.0
    assert any("with ffmpeg" in str(item) for item in log.debug)
    assert "2203: Presumably the REFERENCE audio format is lossy" in log.info


@pytest.mark.parametrize(
    ("target", "reference", "code"),
    [
        pytest.param("broken", "reference", Code.ERROR_TARGET_LOADING, id="target"),
        pytest.param("target", "broken", Code.ERROR_REFERENCE_LOADING, id="reference"),
    ],
)
def test_missing_ffmpeg_is_reported(
    audio, tmp_path, log, monkeypatch: pytest.MonkeyPatch, target: str, reference: str, code: Code
) -> None:
    monkeypatch.setenv("PATH", str(tmp_path))
    assert shutil.which("ffmpeg") is None
    with pytest.raises(ModuleError) as caught:
        matchering.process(
            str(getattr(audio, target)),
            str(getattr(audio, reference)),
            [matchering.pcm16(str(tmp_path / "result.wav"))],
        )
    assert str(caught.value).startswith(f"{code.value}: ")
    assert any("ffmpeg is not found in the system" in str(item) for item in log.debug)


@pytest.mark.ffmpeg
@needs_ffmpeg
def test_auto_reads_the_rate_of_a_file_only_ffmpeg_decodes(audio, tmp_path: Path) -> None:
    target = tmp_path / "target.m4a"
    encode_to_m4a(audio.target_48k, target)
    result = tmp_path / "master.wav"
    assert cli.main([str(target), str(audio.reference), str(result), "--sample-rate", "auto", "-q"]) == 0
    assert sf.info(result).samplerate == 48000
    # If both decoders fail, the sample rate is unknown
    assert references.probe_sample_rate(audio.broken) is None


def test_auto_does_not_suggest_installing_a_working_decoder(audio, tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(references, "probe_sample_rate", lambda path: None)
    monkeypatch.setattr(shutil, "which", lambda name: "/bin/ffmpeg")
    stream = io.StringIO()
    result = tmp_path / "master.wav"
    code = cli.main([str(audio.broken), str(audio.reference), str(result), "--sample-rate", "auto"], stream=stream)
    assert code == 2
    assert stream.getvalue() == f"error: could not read the sample rate of {audio.broken}.\n"


@pytest.mark.ffmpeg
@needs_ffmpeg
def test_probe_and_loader_select_the_same_audio_stream(audio, tmp_path: Path) -> None:
    # Use two audio streams with different sample rates
    first, second = tmp_path / "first.m4a", tmp_path / "second.m4a"
    encode_to_m4a(audio.target, first)
    encode_to_m4a(audio.target_48k, second)
    both = tmp_path / "both.m4a"
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-loglevel",
            "error",
            "-i",
            str(first),
            "-i",
            str(second),
            "-map",
            "0:a",
            "-map",
            "1:a",
            "-c",
            "copy",
            "-disposition:a:0",
            "0",
            "-disposition:a:1",
            "default",
            str(both),
        ],
        check=True,
    )
    assert references.probe_sample_rate(both) == matchering.load(str(both), "target", str(tmp_path))[1]


def test_auto_explains_when_ffmpeg_is_missing(audio, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PATH", str(tmp_path))
    assert shutil.which("ffmpeg") is None
    assert references.probe_sample_rate(audio.target) == 44100
    assert references.probe_sample_rate(audio.broken) is None
    target = tmp_path / "broken.m4a"
    target.write_bytes(b"not audio")
    result = tmp_path / "master.wav"
    stream = io.StringIO()
    code = cli.main([str(target), str(audio.reference), str(result), "--sample-rate", "auto", "-q"], stream=stream)
    assert code == 2
    assert stream.getvalue() == f"error: could not read the sample rate of {target}. {FFMPEG_HINT}\n"
    assert not result.exists()


@pytest.mark.parametrize("exit_code", [1, 0], ids=["decode-failed", "unreadable-wav"])
def test_failed_decode_only_removes_its_own_file(audio, tmp_path: Path, monkeypatch, exit_code: int) -> None:
    other = tmp_path / "temp_other.wav"
    other.write_bytes(b"keep")

    def decode(command, **kwargs):
        assert command[:3] == ["ffmpeg", "-nostdin", "-i"]
        Path(command[-1]).write_bytes(b"partial")
        if exit_code:
            raise subprocess.CalledProcessError(exit_code, command)

    monkeypatch.setattr(subprocess, "check_call", decode)
    with pytest.raises(ModuleError if exit_code else RuntimeError):
        matchering.load(audio.broken, "target", str(tmp_path))
    assert list(tmp_path.iterdir()) == [other]
    assert other.read_bytes() == b"keep"
