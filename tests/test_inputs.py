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
import os
import sys
from pathlib import Path
from typing import Any, BinaryIO, TypeAlias

import numpy as np
import pytest
import soundfile as sf

import matchering
from matchering.log import Code, ModuleError

# The union the library annotates its inputs with: a bytes value is a file name, audio in memory goes through a file object
FileInput: TypeAlias = str | os.PathLike[str] | bytes | BinaryIO

LIST_KINDS = ("list-of-strings", "list-of-paths", "list-of-bytes", "list-of-bytesio", "mixed-list")
BROKEN_AUDIO = b"this is not audio" * 100


def audio_input(kind: str, path: Path) -> FileInput:
    match kind:
        case "string":
            return str(path)
        case "path":
            return path
        case "bytes":
            return os.fsencode(path)
        case "bytesio":
            return io.BytesIO(path.read_bytes())
    raise AssertionError(kind)


def process_to(target: FileInput, reference: FileInput | list[FileInput], result: Path) -> np.ndarray:
    matchering.process(target, reference, [matchering.pcm16(str(result))])
    data, _ = sf.read(result, always_2d=True)
    return data


ALTERNATIVE_INPUTS = [
    pytest.param("path", "target", id="path"),
    pytest.param("bytes", "target", id="bytes"),
    pytest.param("bytesio", "target", id="bytesio-wav"),
    pytest.param("bytesio", "target_flac", id="bytesio-flac"),
    pytest.param("bytesio", "target_mp3", id="bytesio-mp3"),
]


@pytest.mark.parametrize(("kind", "source"), ALTERNATIVE_INPUTS)
def test_target_inputs(audio, tmp_path, kind: str, source: str) -> None:
    path: Path = getattr(audio, source)
    actual = process_to(audio_input(kind, path), str(audio.reference), tmp_path / "actual.wav")
    expected = process_to(str(path), str(audio.reference), tmp_path / "expected.wav")
    assert np.array_equal(actual, expected)


@pytest.mark.parametrize(("kind", "source"), [pytest.param("string", "target", id="string"), *ALTERNATIVE_INPUTS])
def test_load_accepts_every_input_kind(audio, tmp_path, kind: str, source: str) -> None:
    path: Path = getattr(audio, source)
    sound, sample_rate = matchering.load(audio_input(kind, path), "target", str(tmp_path))
    expected, expected_rate = sf.read(path, always_2d=True)
    assert sample_rate == expected_rate
    assert np.array_equal(sound, expected)


def test_lossy_messages_follow_the_audio_not_the_extension(audio, tmp_path, log, monkeypatch) -> None:
    monkeypatch.setenv("PATH", str(tmp_path))
    mp3 = tmp_path / "mix.wav"
    wav = tmp_path / "ref.mp3"
    mp3.write_bytes(audio.target_mp3.read_bytes())
    wav.write_bytes(audio.reference.read_bytes())

    matchering.process(mp3, wav, [matchering.pcm16(tmp_path / "master.wav")])
    assert [line[:4] for line in log.warning] == ["3004"]
    assert not any(line.startswith("2203:") for line in log.info)

    log.warning.clear()
    matchering.process(wav, mp3, [matchering.pcm16(tmp_path / "other.wav")])
    assert not log.warning
    assert sum(line.startswith("2203:") for line in log.info) == 1


@pytest.mark.parametrize(
    ("format_", "subtype", "lossy"),
    [
        ("MP3", "MPEG_LAYER_III", True),
        ("OGG", "VORBIS", True),
        ("OGG", "OPUS", True),
        ("WAV", "PCM_16", False),
        ("AIFF", "PCM_24", False),
        ("FLAC", "PCM_24", False),
    ],
)
def test_lossy_messages_for_file_objects(audio, log, format_: str, subtype: str, lossy: bool) -> None:
    if not sf.check_format(format_, subtype):
        pytest.skip(f"libsndfile cannot encode {subtype}")
    stream = io.BytesIO()
    # libsndfile 1.1.0 on Windows cannot read back its own three-second Opus file
    samples, rate = sf.read(audio.target_48k, frames=8192)
    sf.write(stream, samples, rate, format=format_, subtype=subtype)
    stream.seek(0)
    matchering.load(stream, "target", "")
    stream.seek(0)
    matchering.load(stream, "reference", "")
    assert [line[:4] for line in log.warning] == (["3004"] if lossy else [])
    assert [line[:4] for line in log.info] == (["2203"] if lossy else [])


def test_nonfinite_reference_is_rejected_even_without_eq(audio, tmp_path) -> None:
    reference = tmp_path / "nonfinite.wav"
    samples, rate = sf.read(audio.long_reference)
    samples[-1, 0] = -np.inf
    sf.write(reference, samples, rate, subtype="FLOAT")
    master = tmp_path / "master.wav"
    with pytest.raises(ModuleError, match=r"^4101: "):
        matchering.process(audio.target, reference, [matchering.pcm16(master)], matchering.Config(eq_strength=0))
    assert not master.exists()


REFERENCE_INPUTS = [
    pytest.param("string", id="string"),
    pytest.param("path", id="path"),
    pytest.param("bytes", id="bytes"),
    pytest.param("bytesio", id="bytesio-wav"),
    pytest.param("bytesio-mp3", id="bytesio-mp3"),
    pytest.param("list-of-strings", id="list-of-strings"),
    pytest.param("list-of-paths", id="list-of-paths"),
    pytest.param("list-of-bytes", id="list-of-bytes"),
    pytest.param("list-of-bytesio", id="list-of-bytesio"),
    pytest.param("mixed-list", id="mixed-list"),
]


def reference_input(kind: str, audio) -> FileInput | list[FileInput]:
    first, second = audio.reference, audio.other_reference
    match kind:
        case "string":
            return str(first)
        case "path":
            return first
        case "bytes":
            return os.fsencode(first)
        case "bytesio":
            return io.BytesIO(first.read_bytes())
        case "bytesio-mp3":
            return io.BytesIO(audio.target_mp3.read_bytes())
        case "list-of-strings":
            return [str(first), str(second)]
        case "list-of-paths":
            return [first, second]
        case "list-of-bytes":
            return [os.fsencode(first), os.fsencode(second)]
        case "list-of-bytesio":
            return [io.BytesIO(first.read_bytes()), io.BytesIO(second.read_bytes())]
        case "mixed-list":
            return [str(first), second]
    raise AssertionError(kind)


@pytest.mark.parametrize("kind", REFERENCE_INPUTS)
def test_reference_inputs(audio, tmp_path, kind: str) -> None:
    single = audio.target_mp3 if kind == "bytesio-mp3" else audio.reference
    references: list[FileInput] = [str(single)]
    if kind in LIST_KINDS:
        references.append(str(audio.other_reference))
    actual = process_to(str(audio.target), reference_input(kind, audio), tmp_path / "actual.wav")
    expected = process_to(str(audio.target), references, tmp_path / "expected.wav")
    assert np.array_equal(actual, expected)


def test_bytes_path_with_non_ascii_characters(audio, tmp_path) -> None:
    target = (
        tmp_path / "\u043c\u043e\u044f \u043c\u0443\u0437\u044b\u043a\u0430" / "\u0442\u0440\u0435\u043a.wav"
    )  # my music / track
    reference = target.with_name("\u0440\u0435\u0444\u0435\u0440\u0435\u043d\u0441.wav")  # reference
    target.parent.mkdir()
    for source, destination in ((audio.target, target), (audio.reference, reference)):
        destination.write_bytes(source.read_bytes())
    sound, sample_rate = matchering.load(os.fsencode(target), "target", str(tmp_path))
    expected, expected_rate = sf.read(target, always_2d=True)
    assert sample_rate == expected_rate
    assert np.array_equal(sound, expected)
    actual = process_to(os.fsencode(target), os.fsencode(reference), tmp_path / "actual.wav")
    expected_result = process_to(str(target), str(reference), tmp_path / "expected.wav")
    assert np.array_equal(actual, expected_result)


def name_in_windows_code_page() -> bytes:
    """A file name that the active Windows code page can write and UTF-8 cannot decode."""
    for letter in ("\u044f", "\xe9"):  # Cyrillic ya, Latin e acute
        try:
            encoded = f"track-{letter}.wav".encode("mbcs")
        except UnicodeEncodeError:
            continue
        try:
            encoded.decode("utf-8")
        except UnicodeDecodeError:
            return encoded
    pytest.skip("the active Windows code page has no letter outside UTF-8")


@pytest.mark.skipif(sys.platform != "win32", reason="a Windows code page is needed")
def test_bytes_path_in_the_windows_code_page(audio, tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    name = name_in_windows_code_page()
    target = tmp_path / name.decode("mbcs")
    reference = tmp_path / "reference.wav"
    for source, destination in ((audio.target, target), (audio.reference, reference)):
        destination.write_bytes(source.read_bytes())
    monkeypatch.chdir(tmp_path)
    sound, _ = matchering.load(name, "target", str(tmp_path))
    assert np.array_equal(sound, sf.read(target, always_2d=True)[0])
    from_system_bytes, _ = matchering.load(os.fsencode(target), "target", str(tmp_path))
    assert np.array_equal(from_system_bytes, sound)
    profile_name = name.removesuffix(b".wav") + b".mgprofile"
    matchering.analyze(reference).save(profile_name.decode("mbcs"))
    from_profile = process_to(name, profile_name, tmp_path / "profile.wav")
    actual = process_to(name, b"reference.wav", tmp_path / "actual.wav")
    assert np.array_equal(from_profile, actual)
    expected = process_to(str(target), str(reference), tmp_path / "expected.wav")
    assert np.array_equal(actual, expected)


@pytest.mark.skipif(sys.platform != "linux", reason="Linux keeps any bytes in a file name")
def test_bytes_path_that_utf8_cannot_decode(audio, tmp_path) -> None:
    data, sample_rate = sf.read(audio.target, always_2d=True)
    raw_path = os.fsencode(str(tmp_path)) + b"/in-\xff.wav"
    with open(raw_path, "wb") as raw_file:
        sf.write(raw_file, data, sample_rate, subtype="FLOAT")
    sound, loaded_rate = matchering.load(raw_path, "target", str(tmp_path))
    assert loaded_rate == sample_rate
    assert np.array_equal(sound, data)


@pytest.mark.parametrize(
    ("target", "reference", "code"),
    [
        pytest.param("buffer", "string", Code.ERROR_TARGET_LOADING, id="target"),
        pytest.param("string", "buffer", Code.ERROR_REFERENCE_LOADING, id="reference"),
        pytest.param("string", "list-with-buffer", Code.ERROR_REFERENCE_LOADING, id="reference-in-list"),
    ],
)
def test_broken_audio_in_memory_is_reported(audio, tmp_path, target: str, reference: str, code: Code) -> None:
    target_input: FileInput = io.BytesIO(BROKEN_AUDIO) if target == "buffer" else str(audio.target)
    reference_input: FileInput | list[FileInput]
    if reference == "buffer":
        reference_input = io.BytesIO(BROKEN_AUDIO)
    elif reference == "list-with-buffer":
        reference_input = [io.BytesIO(BROKEN_AUDIO)]
    else:
        reference_input = str(audio.reference)
    result = tmp_path / "result.wav"
    with pytest.raises(ModuleError) as caught:
        process_to(target_input, reference_input, result)
    assert str(caught.value).startswith(f"{code.value}: ")
    assert not result.exists()


REJECTED_REFERENCES = [
    pytest.param(None, id="None"),
    pytest.param(42, id="int"),
    pytest.param(("reference.wav",), id="tuple"),
]


@pytest.mark.parametrize("value", REJECTED_REFERENCES)
def test_other_reference_values_are_rejected(audio, tmp_path, value: Any) -> None:
    result = tmp_path / "result.wav"
    with pytest.raises(ModuleError) as caught:
        matchering.process(str(audio.target), value, [matchering.pcm16(str(result))])
    assert str(caught.value).startswith(f"{Code.ERROR_REFERENCE_IS_MISSING.value}: ")
    assert not result.exists()
