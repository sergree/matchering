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
import json
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

import matchering
from matchering import cli
from matchering._cli import references as ref_cli

from .helpers import make_folder, run


def test_several_bit_depths_in_one_run_without_duplicates(audio, tmp_path: Path) -> None:
    code, _ = run(audio.target, audio.reference, tmp_path / "master.wav", "-b", "24", "-b", "16", "-b", "16", "-q")
    assert code == 0
    assert sorted(path.name for path in tmp_path.iterdir()) == ["master.16.wav", "master.24.wav"]
    for bit in (16, 24):
        expected = tmp_path / f"library{bit}.wav"
        matchering.process(audio.target, audio.reference, [matchering.Result(expected, f"PCM_{bit}")])
        assert (tmp_path / f"master.{bit}.wav").read_bytes() == expected.read_bytes()


def test_old_flags_change_the_result_like_in_the_library(audio, tmp_path: Path) -> None:
    code, _ = run(
        audio.target, audio.reference, tmp_path / "master.wav", "--no_limiter", "--dont_normalize", "-b", "32", "-q"
    )
    assert code == 0
    expected = tmp_path / "library.wav"
    matchering.process(audio.target, audio.reference, [matchering.Result(expected, "FLOAT", False, False)])
    assert sf.info(tmp_path / "master.wav").subtype == "FLOAT"
    actual, _ = sf.read(tmp_path / "master.wav")
    library, _ = sf.read(expected)
    np.testing.assert_array_equal(actual, library)


def test_formats_follow_the_extension_and_its_rules(audio, tmp_path: Path) -> None:
    code, out = run(audio.target, audio.reference, tmp_path / "a.flac", "-b", "24", "-q")
    assert code == 0
    assert (sf.info(tmp_path / "a.flac").format, sf.info(tmp_path / "a.flac").subtype) == ("FLAC", "PCM_24")
    for name, options, message in (
        ("b.flac", ["-b", "32"], "FLAC does not support 32-bit float. Use -b 16 or -b 24"),
        ("c.mp3", ["-b", "16"], "--bit does not apply to mp3 files"),
        ("d.ogg", ["-b", "16"], "--bit does not apply to ogg files"),
        ("e.xyz", [], "XYZ is not a supported output format"),
        ("noextension", [], "has no extension. Specify the output format with a file extension"),
    ):
        code, out = run(audio.target, audio.reference, tmp_path / name, *options)
        assert code == 2
        assert message in out


def test_mp3_master_has_both_id3_comments(audio, tmp_path: Path) -> None:
    path = tmp_path / "master.mp3"
    assert run(audio.target, audio.reference, path, "-q")[0] == 0
    assert sf.info(path).format == "MP3"
    data = path.read_bytes()
    comment = f"Track mastered with Matchering {matchering.__version__} https://github.com/sergree/matchering"
    assert data.startswith(b"ID3")
    assert b"COMM" in data and comment.encode() in data
    # ID3v1 stores the comment in the 30 bytes just before the genre
    assert data[-128:-125] == b"TAG"
    assert data[-31:-1] == b"Track mastered with Matchering"


def test_folder_format_option(audio, tmp_path: Path) -> None:
    mixes = make_folder(tmp_path / "mixes", {"a.wav": audio.target, "b.flac": audio.target_flac})
    code, _out = run(mixes, audio.reference, tmp_path / "masters", "--format", "flac", "-b", "24", "-q")
    assert code == 0
    assert sorted(path.name for path in (tmp_path / "masters").iterdir()) == ["a.flac", "b.flac"]
    assert sf.info(tmp_path / "masters" / "a.flac").subtype == "PCM_24"


def test_preview_uses_the_highest_requested_bit_depth(audio, tmp_path: Path) -> None:
    code, _ = run(audio.target, audio.reference, tmp_path / "master.wav", "--preview", "-b", "16", "-b", "24", "-q")
    assert code == 0
    preview = tmp_path / "master.preview.wav"
    assert sf.info(preview).subtype == "PCM_24"
    assert sf.info(preview).frames <= 30 * 44100


def test_sample_rate_and_dither_flags_are_parsed() -> None:
    parser = cli.build_parser()
    plain = parser.parse_args(["a.wav", "b.wav", "c.wav"])
    assert plain.sample_rate is None and plain.dither is None
    assert parser.parse_args(["a.wav", "b.wav", "c.wav", "--sample-rate", "48000"]).sample_rate == 48000
    assert parser.parse_args(["a.wav", "b.wav", "c.wav", "--sample-rate", "auto"]).sample_rate == "auto"
    assert parser.parse_args(["a.wav", "b.wav", "c.wav", "--dither"]).dither
    assert not parser.parse_args(["a.wav", "b.wav", "c.wav", "--dither", "--no-dither"]).dither
    with pytest.raises(SystemExit) as stopped:
        parser.parse_args(["a.wav", "b.wav", "c.wav", "--sample-rate", "4410"])
    assert stopped.value.code == 2


def test_a_chosen_sample_rate_gives_the_same_bytes_as_the_library(audio, tmp_path: Path) -> None:
    result = tmp_path / "master.wav"
    code, out = run(audio.target, audio.reference, result, "--sample-rate", "48000")
    assert code == 0
    expected = tmp_path / "library.wav"
    settings = matchering.Config(internal_sample_rate=48000, fft_size="auto")
    matchering.process(str(audio.target), str(audio.reference), [matchering.pcm16(str(expected))], settings)
    assert result.read_bytes() == expected.read_bytes()
    assert out.splitlines()[-1].endswith(f"{result} (0:03, 48000 Hz, 16-bit WAV)")


@pytest.mark.parametrize(("target", "rate"), [("target_48k", 48000), ("target", 44100)])
def test_auto_takes_the_rate_of_the_target(audio, tmp_path: Path, target: str, rate: int) -> None:
    result = tmp_path / "master.wav"
    assert run(getattr(audio, target), audio.reference, result, "--sample-rate", "auto")[0] == 0
    assert sf.info(result).samplerate == rate


@pytest.mark.parametrize("strength", ["2", "nan"])
def test_auto_validates_strength_before_probing_a_batch(
    audio, tmp_path: Path, strength: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = make_folder(tmp_path / "mixes", {"a.wav": audio.target})
    report = tmp_path / "report.json"
    monkeypatch.setattr(ref_cli, "probe_sample_rate", lambda path: pytest.fail(f"probed {path}"))
    assert run(
        folder,
        audio.reference,
        tmp_path / "out",
        "--sample-rate",
        "auto",
        "--eq-strength",
        strength,
        "--report",
        report,
    ) == (
        2,
        "error: --eq-strength must be between 0 and 1\n",
    )
    assert not report.exists()


def test_auto_refuses_a_rate_outside_the_list(audio, tmp_path: Path) -> None:
    odd = tmp_path / "odd.wav"
    data, _ = sf.read(audio.target)
    sf.write(odd, data, 22050, subtype="FLOAT")
    result = tmp_path / "master.wav"
    rates = ", ".join(str(item) for item in cli.SAMPLE_RATES)
    assert run(odd, audio.reference, result, "--sample-rate", "auto") == (
        2,
        f"error: {odd} is at 22050 Hz. Pass --sample-rate to choose one of {rates}\n",
    )
    assert not result.exists()


def test_mp3_takes_only_its_own_sample_rates(audio, tmp_path: Path) -> None:
    if not sf.check_format("MP3", "MPEG_LAYER_III"):
        pytest.skip("this libsndfile cannot write MP3")
    message = "error: MP3 does not support 96000 Hz. Use 32000, 44100 or 48000 Hz with --sample-rate\n"
    result = tmp_path / "master.mp3"
    assert run(audio.target, audio.reference, result, "--sample-rate", "96000") == (2, message)
    assert not result.exists()
    folder = make_folder(tmp_path / "mixes", {"a.wav": audio.target})
    assert run(folder, audio.reference, tmp_path / "out", "--format", "mp3", "--sample-rate", "96000") == (2, message)
    assert not (tmp_path / "out").exists()
    assert run(audio.target, audio.reference, tmp_path / "master.wav", "--sample-rate", "96000")[0] == 0
    # Without the flag the rate is 44100, which MP3 supports
    assert run(audio.target, audio.reference, tmp_path / "default.mp3")[0] == 0


def test_dither_flag_reaches_the_results(audio, tmp_path: Path) -> None:
    default, on, off = tmp_path / "default.wav", tmp_path / "on.wav", tmp_path / "off.wav"
    assert run(audio.target, audio.reference, default)[0] == 0
    code, out = run(audio.target, audio.reference, on, "--dither")
    assert code == 0 and cli.DITHER_NOTE not in out
    assert run(audio.target, audio.reference, off, "--no-dither")[0] == 0
    expected = tmp_path / "library.wav"
    matchering.process(audio.target, audio.reference, [matchering.pcm16(expected, dither=False)])
    assert default.read_bytes() == on.read_bytes() != off.read_bytes()
    assert off.read_bytes() == expected.read_bytes()


def test_dither_in_a_folder(audio, tmp_path: Path) -> None:
    folder = make_folder(tmp_path / "mixes", {"a.wav": audio.target})
    masters, report = tmp_path / "masters", tmp_path / "report.json"
    options = ["--format", "flac", "-b", "24", "--report", report]
    assert run(folder, audio.reference, masters, *options)[0] == 0
    expected = tmp_path / "library.flac"
    matchering.process(str(audio.target), str(audio.reference), [matchering.pcm24(str(expected), dither=True)])
    written = sf.read(masters / "a.flac", dtype="int32", always_2d=True)[0]
    assert np.array_equal(written, sf.read(expected, dtype="int32", always_2d=True)[0])
    document = json.loads(report.read_bytes())
    assert document["settings"]["dither"] is True
    assert document["tracks"][0]["report"]["results"][0]["dither"] is True


def test_cli_previews_are_never_dithered(audio, tmp_path: Path) -> None:
    assert run(audio.target, audio.reference, tmp_path / "a.wav", "--preview")[0] == 0
    assert run(audio.target, audio.reference, tmp_path / "b.wav", "--preview", "--no-dither")[0] == 0
    # This track fits in a preview, so its undithered master is the exact reference
    preview = sf.read(tmp_path / "a.preview.wav")[0]
    assert np.array_equal(preview, sf.read(tmp_path / "b.preview.wav")[0])
    assert np.array_equal(preview, sf.read(tmp_path / "b.wav")[0])
    assert not np.array_equal(preview, sf.read(tmp_path / "a.wav")[0])


@pytest.mark.parametrize(("extension", "subtype"), [("wav", "FLOAT"), ("mp3", "MPEG_LAYER_III"), ("ogg", "VORBIS")])
def test_cli_explains_skipped_dither_only_when_requested(audio, tmp_path: Path, extension: str, subtype: str) -> None:
    if not sf.check_format(extension, subtype):
        pytest.skip(f"this libsndfile cannot write {subtype}")
    bits = ["-b", "32"] if subtype == "FLOAT" else []
    report = tmp_path / "report.json"
    code, out = run(audio.target, audio.reference, tmp_path / f"default.{extension}", *bits, "--report", report)
    assert code == 0 and cli.DITHER_NOTE not in out
    document = json.loads(report.read_bytes())
    assert document["settings"]["dither"] is True
    assert document["tracks"][0]["report"]["results"][0]["dither"] is False
    code, out = run(audio.target, audio.reference, tmp_path / f"explicit.{extension}", *bits, "--dither")
    assert code == 0 and cli.DITHER_NOTE in out


def test_the_probe_decodes_one_frame_through_a_pipe(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    commands: list[list[str]] = []
    buffer = io.BytesIO()
    sf.write(buffer, np.zeros((441, 2)), 88200, format="WAV", subtype="PCM_16")

    class Decoded:
        stdout = buffer.getvalue()

    def fake(command, **kwargs):
        commands.append(command)
        return Decoded()

    monkeypatch.setattr(ref_cli.subprocess, "run", fake)
    odd = tmp_path / "odd.m4a"
    odd.write_bytes(b"not audio")
    assert ref_cli.probe_sample_rate(odd) == 88200
    assert commands == [["ffmpeg", "-nostdin", "-v", "error", "-i", str(odd), "-frames:a", "1", "-f", "wav", "pipe:1"]]
