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
import shutil
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

import matchering
from matchering import cli

from .helpers import make_folder, run


def stereo(mid: np.ndarray, side: np.ndarray) -> np.ndarray:
    return np.column_stack((mid + side, mid - side))


def noise(seed: int, seconds: float = 3) -> np.ndarray:
    return np.random.default_rng(seed).standard_normal(round(44100 * seconds)) * 0.2


def test_report_holds_the_track_with_final_paths(audio, tmp_path: Path) -> None:
    report = tmp_path / "report.json"
    code, out = run(audio.target, audio.reference, tmp_path / "a.wav", "-b", "16", "-b", "24", "--report", report)
    assert code == 0
    assert out.splitlines()[-1].startswith("done in") and " LUFS, true peak " in out
    text = report.read_text(encoding="utf-8")
    assert "NaN" not in text and "Infinity" not in text
    document = json.loads(text)
    assert set(document) == {"format_version", "matchering_version", "settings", "references", "weights", "tracks"}
    assert document["format_version"] == 1
    assert document["matchering_version"] == matchering.__version__
    assert document["settings"] == {
        "eq_strength": 1.0,
        "limiter": True,
        "normalize": False,
        "bit_depths": [16, 24],
        "preview": False,
        "internal_sample_rate": 44100,
        "dither": True,
    }
    assert document["references"] == [str(audio.reference)]
    assert document["weights"] == {"levels": None, "frequencies": None}
    (track,) = document["tracks"]
    assert set(track) == {"target", "outputs", "status", "warnings", "report", "sample_rate", "fft_size"}
    assert track["target"] == str(audio.target)
    assert track["status"] == "ok"
    assert track["warnings"] == []
    assert (track["sample_rate"], track["fft_size"]) == (44100, 4096)
    assert track["outputs"] == [str(tmp_path / "a.16.wav"), str(tmp_path / "a.24.wav")]
    results = track["report"]["results"]
    assert sorted(Path(item["file"]).name for item in results) == ["a.16.wav", "a.24.wav"]
    assert [item["dither"] for item in results] == [True, True]
    assert Path(results[0]["file"]) == tmp_path / "a.16.wav"
    loudness = results[0]["loudness"]
    target = track["report"]["target"]
    assert loudness["integrated_lufs"] > target["integrated_lufs"]
    assert loudness["true_peak_db"] > target["true_peak_db"]
    expected = (
        f"{target['integrated_lufs']:.1f} -> {loudness['integrated_lufs']:.1f} LUFS, "
        f"true peak {target['true_peak_db']:.1f} -> {loudness['true_peak_db']:.1f} dBTP)"
    )
    assert out.splitlines()[-1].endswith(expected)


def test_report_settings_follow_the_flags(audio, tmp_path: Path) -> None:
    def settings(name: str, *options: object) -> dict:
        report = tmp_path / f"{name}.json"
        assert run(audio.target, audio.reference, tmp_path / f"{name}.wav", "--report", report, *options)[0] == 0
        return json.loads(report.read_text(encoding="utf-8"))["settings"]

    assert settings("default")["bit_depths"] == [16]
    plain = settings("plain", "--no-limiter", "--eq-strength", "0.5", "-b", "24", "--no-dither")
    assert plain["dither"] is False
    assert (plain["eq_strength"], plain["limiter"], plain["normalize"], plain["bit_depths"]) == (0.5, False, True, [24])
    # Level matching still runs when final normalization is off
    assert settings("raw", "--no-limiter", "--dont-normalize", "-b", "32")["normalize"] is False
    if sf.check_format("MP3", "MPEG_LAYER_III"):
        folder = make_folder(tmp_path / "in", {"a.wav": audio.target})
        report = tmp_path / "codec.json"
        assert run(folder, audio.reference, tmp_path / "out", "--format", "mp3", "--report", report)[0] == 0
        # MP3 output has no selectable PCM bit depth
        assert json.loads(report.read_text(encoding="utf-8"))["settings"]["bit_depths"] == []


def test_plain_pcm_over_full_scale_explains_how_to_export(audio, tmp_path: Path) -> None:
    mixes = make_folder(tmp_path / "mixes", {"hot.wav": audio.target})
    masters = tmp_path / "masters"
    report = tmp_path / "report.json"
    log = tmp_path / "run.log"
    code, text = run(
        mixes, audio.reference, masters, "-q", "--no-limiter", "--dont-normalize", "--report", report, "--log", log
    )
    assert code == 1
    error = text.splitlines()[0]
    assert error.startswith("error 4203:") and "0 dBFS" in error
    assert error.endswith(f": {mixes / 'hot.wav'}")
    assert f"ERROR: {error}" in log.read_text(encoding="utf-8")
    assert "--dont-normalize" in text and "-b 32" in text
    assert json.loads(report.read_text(encoding="utf-8"))["tracks"][0]["error"]["code"] == 4203
    assert not (masters / "hot.wav").exists()


def test_batch_report_warns_once_per_lossy_mix(audio, tmp_path: Path) -> None:
    mixes = make_folder(tmp_path / "mixes", {"a.mp3": audio.target_mp3, "b.wav": audio.target})
    report = tmp_path / "report.json"
    code, _ = run(mixes, audio.other_reference, tmp_path / "out", "--report", report)
    assert code == 0
    tracks = json.loads(report.read_text(encoding="utf-8"))["tracks"]
    assert [track["warnings"] for track in tracks] == [[3004], []]


def test_loudness_and_warning_codes_come_only_with_a_report(audio, tmp_path: Path) -> None:
    target = tmp_path / "narrow.wav"
    sf.write(target, stereo(noise(5), noise(15) * 1e-4), 44100, subtype="FLOAT")
    reference = tmp_path / "wide.wav"
    sf.write(reference, stereo(noise(1), noise(2)), 44100, subtype="FLOAT")
    code, out = run(target, reference, tmp_path / "a.wav")
    assert code == 0
    assert "LUFS" not in out
    assert "warning: Stereo widening may amplify background noise" in out
    assert not list(tmp_path.glob("*.json"))

    report = tmp_path / "report.json"
    code, out = run(target, reference, tmp_path / "b.wav", "--report", report)
    assert code == 0
    assert " LUFS, true peak " in out
    (track,) = json.loads(report.read_text(encoding="utf-8"))["tracks"]
    assert track["warnings"] == [matchering.Code.WARNING_STEREO_WIDENING]


def test_report_of_a_folder_keeps_failed_and_skipped_tracks(audio, tmp_path: Path) -> None:
    folder = make_folder(tmp_path / "mixes", {"a.wav": audio.target, "copy.wav": audio.reference})
    (folder / "broken.wav").write_text("this is not audio")
    masters = tmp_path / "masters"
    report = tmp_path / "report.json"
    code, _ = run(folder, audio.reference, masters, "--report", report)
    assert code == 1
    tracks = json.loads(report.read_text(encoding="utf-8"))["tracks"]
    assert [track["status"] for track in tracks] == ["ok", "error", "error"]
    # A cached audio reference still catches a copy of itself under another name
    assert tracks[2]["error"] == {
        "code": 4005,
        "message": "The TARGET and REFERENCE files are the same. They must be different so that Matchering makes sense",
    }
    assert tracks[1]["error"]["code"] == matchering.Code.ERROR_TARGET_LOADING
    assert "report" not in tracks[1] and "report" not in tracks[2]
    assert tracks[0]["report"]["target"]["integrated_lufs"] < 0

    previous = report.read_bytes()
    assert run(folder, audio.reference, masters, "--report", report)[0] == 2
    assert report.read_bytes() == previous
    shutil.copy(audio.other_reference, folder / "new.wav")
    second = tmp_path / "second.json"
    code, out = run(folder, audio.reference, masters, "--report", second)
    tracks = json.loads(second.read_text(encoding="utf-8"))["tracks"]
    assert code == 1
    assert "4 tracks: 1 mastered, 1 skipped, 2 failed" in out
    assert [track["status"] for track in tracks] == ["skipped", "error", "error", "ok"]
    assert sorted(p.name for p in masters.iterdir()) == ["a.wav", "new.wav"]
    assert tracks[0] == {
        "target": str(folder / "a.wav"),
        "outputs": [str(masters / "a.wav")],
        "status": "skipped",
        "warnings": [],
    }


def test_interrupted_run_still_writes_the_report(audio, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    folder = make_folder(tmp_path / "mixes", {"a.wav": audio.target, "b.wav": audio.long_target})
    report = tmp_path / "report.json"
    real = cli.process
    calls = []

    def interrupted(*args, **kwargs):
        calls.append(1)
        if len(calls) == 2:
            raise KeyboardInterrupt
        return real(*args, **kwargs)

    monkeypatch.setattr(cli, "process", interrupted)
    code, out = run(folder, audio.reference, tmp_path / "masters", "--report", report)
    assert code == 130
    assert out.splitlines()[-1] == "error: interrupted"
    assert (tmp_path / "masters" / "a.wav").is_file()
    assert not (tmp_path / "masters" / "b.wav").exists()
    tracks = json.loads(report.read_text(encoding="utf-8"))["tracks"]
    assert [track["status"] for track in tracks] == ["ok"]


@pytest.mark.parametrize("value", ["nan", "inf", "1e700"])
def test_non_finite_weights_never_reach_json(audio, tmp_path: Path, value: str) -> None:
    report = tmp_path / "report.json"
    code, text = run(audio.target, audio.reference, tmp_path / "a.wav", "--report", report, "--weights-levels", value)
    assert code == 2 and "--weights-levels" in text
    assert not report.exists()


def test_a_report_can_create_its_parent_folder(audio, tmp_path: Path) -> None:
    report = tmp_path / "reports" / "report.json"
    assert run(audio.target, audio.reference, tmp_path / "a.wav", "--report", report)[0] == 0
    assert json.loads(report.read_bytes())["tracks"][0]["status"] == "ok"


def test_report_write_error_preserves_old_file(audio, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    report = tmp_path / "report.json"
    report.write_bytes(b"old report")

    def fail(path: Path, document: dict) -> None:
        path.write_bytes(b"partial report")
        raise OSError("disk full")

    monkeypatch.setattr(cli, "write_report", fail)
    code, text = run(audio.target, audio.reference, tmp_path / "a.wav", "--report", report, "--force")
    assert code == 1 and "disk full" in text
    assert report.read_bytes() == b"old report"
    assert not list(tmp_path.glob(".matchering-*"))


def test_same_length_check_emits_each_target_warning_once(audio, tmp_path: Path) -> None:
    folder = make_folder(tmp_path / "in", {"song.wav": audio.target_48k})
    data, rate = sf.read(audio.target_48k)
    reference = tmp_path / "same-length.wav"
    sf.write(reference, data * 0.5, rate)
    report = tmp_path / "report.json"
    code, _ = run(folder, reference, tmp_path / "out", "--report", report)
    assert code == 0
    assert json.loads(report.read_bytes())["tracks"][0]["warnings"] == [3003]


def test_warnings_of_a_batch_stay_with_their_track(audio, tmp_path: Path) -> None:
    folder = make_folder(tmp_path / "in", {"a.wav": audio.target_48k, "b.wav": audio.target})
    report = tmp_path / "report.json"
    assert run(folder, audio.reference, tmp_path / "out", "--report", report)[0] == 0
    tracks = json.loads(report.read_bytes())["tracks"]
    # The resampling warning applies only to the first track
    assert [track["warnings"] for track in tracks] == [[3003], []]


def test_batch_report_keeps_shared_reference_errors(audio, tmp_path: Path) -> None:
    folder = make_folder(tmp_path / "in", {"song.wav": audio.target, "another.wav": audio.other_reference})
    bad = tmp_path / "bad.mgprofile"
    bad.write_bytes(b"broken")
    report = tmp_path / "report.json"
    assert run(folder, bad, tmp_path / "out", "--report", report)[0] == 1
    rows = json.loads(report.read_bytes())["tracks"]
    expected = {"code": 4107, "message": "The REFERENCE profile is missing, invalid, or in an unsupported format"}
    assert [row["error"] for row in rows] == [expected, expected]


def test_batch_without_report_does_not_collect_eq_arrays(
    audio, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = make_folder(tmp_path / "in", {"song.wav": audio.target})

    def fail(*args):
        raise AssertionError("Unexpected report conversion")

    monkeypatch.setattr(cli, "final_report", fail)
    assert run(folder, audio.reference, tmp_path / "out")[0] == 0
