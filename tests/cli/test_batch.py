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

import json
import re
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pytest
import soundfile as sf

import matchering
from matchering import cli
from matchering._cli import references as ref_cli

from .helpers import make_folder, run


def test_folder_without_tracks_is_an_argument_error(tmp_path: Path, audio) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()
    assert run(empty, audio.reference, tmp_path / "masters") == (2, f"error: no tracks found in {empty}\n")
    make_folder(tmp_path / "notes", {"readme.txt": audio.broken})
    assert run(tmp_path / "notes", audio.reference, tmp_path / "masters", "-q")[0] == 2


def test_folder_skips_complete_results_and_reports_incomplete_ones(audio, tmp_path: Path) -> None:
    mixes = make_folder(tmp_path / "mixes", {"a.wav": audio.target, "b.wav": audio.target_flac})
    masters = tmp_path / "masters"
    code, out = run(mixes, audio.reference, masters, "-b", "16", "-b", "24")
    assert code == 0
    assert sorted(path.name for path in masters.iterdir()) == ["a.16.wav", "a.24.wav", "b.16.wav", "b.24.wav"]
    assert re.fullmatch(r"2 tracks: 2 mastered in [\d.]+ s", out.splitlines()[-1])
    code, out = run(mixes, audio.reference, masters, "-b", "16", "-b", "24")
    assert code == 0
    assert [line for line in out.splitlines() if line.startswith("skipped")] == [
        f"skipped {mixes / 'a.wav'}: all outputs already exist",
        f"skipped {mixes / 'b.wav'}: all outputs already exist",
    ]
    assert out.splitlines()[-1].startswith("2 tracks: 0 mastered, 2 skipped")
    (masters / "b.24.wav").unlink()
    code, out = run(mixes, audio.reference, masters, "-b", "16", "-b", "24")
    assert code == 1
    assert out.splitlines()[-2].startswith(f"error: some outputs for {mixes / 'b.wav'} already exist. Use --force")
    assert not (masters / "b.24.wav").exists()
    assert run(mixes, audio.reference, masters, "-b", "16", "-b", "24", "--force", "-q") == (0, "")
    assert (masters / "b.24.wav").exists()


def test_reference_and_results_inside_the_track_folder_are_not_tracks(audio, tmp_path: Path) -> None:
    reference = make_folder(
        tmp_path / "mixes", {"reference.wav": audio.reference, "a.wav": audio.target, "b/c.wav": audio.target_flac}
    )
    masters = reference / "masters"
    for options in ([], ["--recursive"], [], ["--recursive"]):
        code, _ = run(reference, reference / "reference.wav", masters, "-q", *options)
        assert code == 0
    assert sorted(path.relative_to(masters).as_posix() for path in masters.rglob("*.wav")) == ["a.wav", "b/c.wav"]


def test_recursive_takes_subfolders_and_keeps_them(audio, tmp_path: Path) -> None:
    mixes = make_folder(
        tmp_path / "mixes", {"a/x.wav": audio.target, "y.wav": audio.target_flac, "a/not/flat.mp3": audio.target_mp3}
    )
    masters = tmp_path / "masters"
    code, _ = run(mixes, audio.reference, masters, "-q")
    assert code == 0
    assert [path.relative_to(masters).as_posix() for path in masters.rglob("*.wav")] == ["y.wav"]
    code, _ = run(mixes, audio.reference, masters, "--recursive", "-q")
    assert code == 0
    assert sorted(path.relative_to(masters).as_posix() for path in masters.rglob("*.wav")) == [
        "a/not/flat.wav",
        "a/x.wav",
        "y.wav",
    ]


def test_error_in_the_middle_of_the_folder_does_not_stop_the_rest(audio, tmp_path: Path) -> None:
    mixes = make_folder(tmp_path / "mixes", {"a.wav": audio.target, "b.wav": audio.broken, "c.wav": audio.target_flac})
    masters = tmp_path / "masters"
    code, out = run(mixes, audio.reference, masters)
    assert code == 1
    assert sorted(path.name for path in masters.iterdir()) == ["a.wav", "c.wav"]
    lines = out.splitlines()
    assert lines[0] == f"[1/3] {mixes / 'a.wav'}"
    assert f"[2/3] {mixes / 'b.wav'}" in lines
    assert f"error 4001: Audio stream error in the TARGET file: {mixes / 'b.wav'}" in lines
    assert f"[3/3] {mixes / 'c.wav'}" in lines
    assert re.fullmatch(r"3 tracks: 2 mastered, 1 failed in \d+\.\d s", lines[-1])


def test_a_folder_is_not_a_completed_output(audio, tmp_path: Path) -> None:
    mixes = make_folder(tmp_path / "tracks", {"take.wav": audio.target})
    (tmp_path / "out" / "take.wav").mkdir(parents=True)
    code, out = run(mixes, audio.reference, tmp_path / "out")
    assert code == 2 and "folder" in out


def test_nonfinite_track_does_not_replace_a_master_or_stop_the_batch(audio, tmp_path: Path) -> None:
    tracks = make_folder(tmp_path / "tracks", {"b.wav": audio.target})
    data, rate = sf.read(audio.target_48k)
    data[-1, 1] = np.nan
    sf.write(tracks / "a.wav", data, rate, subtype="FLOAT")
    masters = make_folder(tmp_path / "masters", {"a.wav": audio.short})

    code, text = run(tracks, audio.reference, masters, "--force", "--eq-strength", "0")

    assert code == 1 and "error 4001:" in text
    assert (masters / "a.wav").read_bytes() == audio.short.read_bytes()
    assert (masters / "b.wav").exists()


def test_hidden_files_and_folders_are_not_tracks(audio, tmp_path: Path) -> None:
    mixes = make_folder(
        tmp_path / "mixes", {"a.wav": audio.target, ".hidden.wav": audio.target_flac, ".trash/b.wav": audio.target_mp3}
    )
    masters = tmp_path / "masters"
    code, _ = run(mixes, audio.reference, masters, "--recursive", "-q")
    assert code == 0
    assert [path.relative_to(masters).as_posix() for path in masters.rglob("*.*")] == ["a.wav"]


def test_every_reference_stays_out_of_the_track_list(audio, tmp_path: Path) -> None:
    folder = tmp_path / "mixes"
    folder.mkdir()
    data, sample_rate = sf.read(audio.target, always_2d=True)
    sf.write(folder / "track.wav", data, sample_rate, subtype="FLOAT")
    sf.write(folder / "r1.wav", data * 0.5, sample_rate, subtype="FLOAT")
    sf.write(folder / "r2.wav", data * 0.25, sample_rate, subtype="FLOAT")
    masters = tmp_path / "masters"
    report = tmp_path / "report.json"
    code, out = run(folder, folder / "r1.wav", masters, "--reference", folder / "r2.wav", "--report", report)
    assert code == 0
    # The analysis of the references is not shown: the one loading line belongs to the track
    assert out.splitlines().count("Loading and analysis") == 1
    assert out.splitlines()[-1].startswith("1 track: 1 mastered in")
    assert sorted(path.name for path in masters.iterdir()) == ["track.wav"]
    document = json.loads(report.read_text(encoding="utf-8"))
    assert document["references"] == [str(folder / "r1.wav"), str(folder / "r2.wav")]


def test_references_are_analyzed_once_for_a_folder(audio, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    folder = make_folder(tmp_path / "mixes", {"a.wav": audio.target, "b.wav": audio.long_target})
    analyzed: list[str] = []
    real = ref_cli.analyze

    def spy(source, *args, **kwargs):
        analyzed.append(str(source))
        return real(source, *args, **kwargs)

    monkeypatch.setattr(ref_cli, "analyze", spy)
    given: list[object] = []
    real_process = cli.process

    def spy_process(*args, **kwargs):
        given.append(kwargs["reference"])
        return real_process(*args, **kwargs)

    monkeypatch.setattr(cli, "process", spy_process)
    masters = tmp_path / "masters"
    assert run(folder, audio.reference, masters, "--reference", audio.other_reference)[0] == 0
    # Two tracks, one analysis of every reference: the tracks get the ready profiles
    assert sorted(analyzed) == sorted([str(audio.reference), str(audio.other_reference)])
    assert len(given) == 2
    assert all(isinstance(item, list) and all(isinstance(one, matchering.Profile) for one in item) for item in given)
    for name in ("a.wav", "b.wav"):
        matchering.process(
            str(folder / name),
            [str(audio.reference), str(audio.other_reference)],
            [matchering.pcm16(str(tmp_path / "library.wav"))],
        )
        assert (masters / name).read_bytes() == (tmp_path / "library.wav").read_bytes()


def test_batch_with_cached_references_matches_single_runs(audio, tmp_path: Path) -> None:
    folder = make_folder(tmp_path / "mixes", {"a.wav": audio.target, "b.wav": audio.long_target})
    mix = tmp_path / "mix.mgprofile"
    run(
        "profile",
        audio.reference,
        audio.long_reference,
        "-o",
        mix,
        "--weights-levels",
        "70,30",
        "--weights-frequencies",
        "40,60",
        "-q",
    )
    masters = tmp_path / "masters"
    code, _ = run(
        folder,
        audio.other_reference,
        masters,
        "--reference",
        mix,
        "--weights-levels",
        "70,30",
        "--weights-frequencies",
        "60,40",
        "--report",
        tmp_path / "report.json",
    )
    assert code == 0
    for name, target in (("a.wav", audio.target), ("b.wav", audio.long_target)):
        matchering.process(
            str(target),
            [str(audio.other_reference), mix],
            [matchering.pcm16(str(tmp_path / "library.wav"))],
            reference_weights_levels=[70, 30],
            reference_weights_frequencies=[60, 40],
        )
        assert (masters / name).read_bytes() == (tmp_path / "library.wav").read_bytes()
    document = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))
    assert document["weights"] == {"levels": [70.0, 30.0], "frequencies": [60.0, 40.0]}
    assert [track["status"] for track in document["tracks"]] == ["ok", "ok"]


@pytest.mark.parametrize("cut", [0, 7], ids=["whole_ratio", "fractional_ratio"])
def test_batch_preserves_equality_after_resampling(audio, tmp_path: Path, cut: int) -> None:
    folder = tmp_path / "in"
    folder.mkdir()
    data, rate = sf.read(audio.target_48k)
    # Trimming seven frames makes the resampler round down to a whole frame
    data = data[: len(data) - cut]
    sf.write(folder / "song.wav", data, rate, subtype=sf.info(audio.target_48k).subtype)
    checked, new_rate = matchering.check(data, rate, matchering.Config(), "reference")
    reference = tmp_path / "resampled.wav"
    sf.write(reference, checked, new_rate, subtype="DOUBLE")
    report = tmp_path / "report.json"
    code, _ = run(folder, reference, tmp_path / "out", "--report", report)
    assert code == 1
    record = json.loads(report.read_bytes())["tracks"][0]
    assert record["error"]["code"] == 4005
    assert not (tmp_path / "out" / "song.wav").exists()


def test_auto_in_a_folder_masters_every_track_at_its_own_rate(
    audio, track_at, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    high = track_at("high", 96000, 3.0, 220.0, 0.3, 1)
    # 44.1 kHz, then 96, then 44.1 again, then 48: the references are analyzed once per rate
    folder = make_folder(
        tmp_path / "mixes",
        {"a.wav": audio.target, "b.wav": high, "c.wav": audio.long_target, "d.wav": audio.target_48k},
    )
    analyzed: list[int] = []
    real = ref_cli.analyze

    def spy(source, config, *args, **kwargs):
        analyzed.append(config.internal_sample_rate)
        return real(source, config, *args, **kwargs)

    monkeypatch.setattr(ref_cli, "analyze", spy)
    masters = tmp_path / "masters"
    report = tmp_path / "report.json"
    assert run(folder, audio.reference, masters, "--sample-rate", "auto", "--report", report)[0] == 0
    assert analyzed == [44100, 96000, 48000]
    names = ("a.wav", "b.wav", "c.wav", "d.wav")
    assert [sf.info(masters / name).samplerate for name in names] == [44100, 96000, 44100, 48000]
    # A batch at another rate gives the same bytes as one track through the library
    tracks = (("a.wav", audio.target, 44100), ("b.wav", high, 96000), ("d.wav", audio.target_48k, 48000))
    for name, target, rate in tracks:
        expected = tmp_path / "library.wav"
        settings = matchering.Config(internal_sample_rate=rate, fft_size="auto")
        matchering.process(str(target), str(audio.reference), [matchering.pcm16(str(expected))], settings)
        assert (masters / name).read_bytes() == expected.read_bytes()
    document = json.loads(report.read_bytes())
    assert document["settings"]["internal_sample_rate"] == "auto"
    assert [(t["sample_rate"], t["fft_size"]) for t in document["tracks"]] == [
        (44100, 4096),
        (96000, 8192),
        (44100, 4096),
        (48000, 4096),
    ]


def test_auto_folder_still_catches_a_copy_of_the_reference(audio, tmp_path: Path) -> None:
    folder = make_folder(tmp_path / "mixes", {"song.wav": audio.reference_48k})
    report = tmp_path / "report.json"
    assert run(folder, audio.reference_48k, tmp_path / "masters", "--sample-rate", "auto", "--report", report)[0] == 1
    tracks = json.loads(report.read_bytes())["tracks"]
    assert tracks[0]["error"]["code"] == 4005
    assert (tracks[0]["sample_rate"], tracks[0]["fft_size"]) == (48000, 4096)
    assert not (tmp_path / "masters" / "song.wav").exists()


def test_auto_never_looks_at_a_finished_track(audio, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    folder = make_folder(tmp_path / "mixes", {"a.wav": audio.target, "b.wav": audio.long_target})
    args = folder, audio.reference, tmp_path / "masters", "--sample-rate", "auto"
    with (
        patch.object(ref_cli, "probe_sample_rate", wraps=ref_cli.probe_sample_rate) as probe,
        patch.object(ref_cli, "analyze", wraps=ref_cli.analyze) as analyze,
    ):
        assert run(*args)[0] == 0
        assert probe.call_count == 2
        analyze.assert_called_once()
        probe.reset_mock()
        analyze.reset_mock()
        assert run(*args)[0] == 0
        probe.assert_not_called()
        analyze.assert_not_called()


def test_one_unsupported_file_does_not_stop_the_folder(audio, tmp_path: Path) -> None:
    odd = tmp_path / "odd.wav"
    data, _ = sf.read(audio.target)
    sf.write(odd, data, 22050, subtype="FLOAT")
    folder = make_folder(tmp_path / "mixes", {"a.wav": audio.target, "b.wav": odd, "c.wav": audio.long_target})
    report = tmp_path / "report.json"
    masters = tmp_path / "masters"
    code, out = run(folder, audio.reference, masters, "--sample-rate", "auto", "--report", report)
    assert code == 1
    rates = ", ".join(str(item) for item in cli.SAMPLE_RATES)
    message = f"{folder / 'b.wav'} is at 22050 Hz. Pass --sample-rate to choose one of {rates}"
    assert f"error: {message}" in out
    assert sorted(path.name for path in masters.iterdir()) == ["a.wav", "c.wav"]
    tracks = json.loads(report.read_bytes())["tracks"]
    assert [track["status"] for track in tracks] == ["ok", "error", "ok"]
    assert tracks[1]["error"] == {"code": None, "message": message}
    assert "report" not in tracks[1]


def test_mp3_with_auto_fails_for_one_track_only(audio, track_at, tmp_path: Path) -> None:
    if not sf.check_format("MP3", "MPEG_LAYER_III"):
        pytest.skip("this libsndfile cannot write MP3")
    high = track_at("high", 96000, 3.0, 220.0, 0.3, 1)
    folder = make_folder(tmp_path / "mixes", {"a.wav": audio.target, "b.wav": high})
    out = tmp_path / "out"
    report = tmp_path / "report.json"
    assert run(folder, audio.reference, out, "--format", "mp3", "--sample-rate", "auto", "--report", report)[0] == 1
    assert sorted(path.name for path in out.iterdir()) == ["a.mp3"]
    first, second = json.loads(report.read_bytes())["tracks"]
    assert (first["status"], second["status"], second["error"]["code"]) == ("ok", "error", None)
    assert (
        second["error"]["message"] == "MP3 does not support 96000 Hz. Use 32000, 44100 or 48000 Hz with --sample-rate"
    )


def test_a_failed_reference_analysis_is_not_repeated(audio, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    folder = make_folder(tmp_path / "mixes", {"a.wav": audio.target, "b.wav": audio.long_target})
    bad = tmp_path / "bad.wav"
    bad.write_bytes(b"not audio")
    attempts: list[str] = []
    real = ref_cli.analyze

    def spy(source, *args, **kwargs):
        attempts.append(str(source))
        return real(source, *args, **kwargs)

    monkeypatch.setattr(ref_cli, "analyze", spy)
    report = tmp_path / "report.json"
    code, out = run(folder, bad, tmp_path / "masters", "--report", report)
    assert code == 1 and attempts == [str(bad)]
    assert out.count("error 4101") == 1
    assert [track["error"]["code"] for track in json.loads(report.read_bytes())["tracks"]] == [4101, 4101]


def test_reference_io_failure_is_reported_once_and_recorded_for_every_mix(audio, tmp_path: Path) -> None:
    folder = make_folder(tmp_path / "mixes", {"a.wav": audio.target, "b.wav": audio.long_target})
    report = tmp_path / "report.json"
    with patch.object(ref_cli, "analyze", side_effect=OSError("read failed")) as analyze:
        code, out = run(folder, audio.reference, tmp_path / "masters", "--report", report)
    assert code == 1 and analyze.call_count == 1
    assert out.count("read failed") == 1 and "Traceback" not in out
    tracks = json.loads(report.read_bytes())["tracks"]
    assert len(tracks) == 2
    for track in tracks:
        assert track["status"] == "error" and track["error"]["code"] is None
        assert "OSError: read failed" in track["error"]["message"]
