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
from pathlib import Path
from unittest.mock import patch

import pytest

from matchering import cli
from matchering._cli import references as ref_cli

from .helpers import make_folder, run


def test_album_uses_every_reference_once_per_rate(audio, tmp_path: Path) -> None:
    mixes = make_folder(
        tmp_path / "mixes",
        {"a.wav": audio.target, "b.wav": audio.target_48k, "disc/c.wav": audio.long_target},
    )
    refs = make_folder(
        tmp_path / "refs",
        {
            "Z.wav": audio.reference,
            "alpha.WAV": audio.other_reference,
            ".hidden.wav": audio.broken,
            "disc/bonus.wav": audio.broken,
            "cover.jpg": audio.broken,
            "old.mgprofile": audio.broken,
        },
    )
    first, second = refs / "alpha.WAV", refs / "Z.wav"
    masters = tmp_path / "masters"
    masters.mkdir()
    report = tmp_path / "report.json"
    flags = ["--recursive", "--sample-rate", "auto"]
    with patch.object(ref_cli, "analyze", wraps=ref_cli.analyze) as analyze:
        code, out = run(mixes, refs, masters, *flags, "--report", report)
    assert code == 0
    assert out.startswith(f"3 mixes ({mixes}), 2 references ({refs})\n")
    assert [(call.args[0], call.args[1].internal_sample_rate) for call in analyze.call_args_list] == [
        (path, rate) for rate in (44100, 48000) for path in (first, second)
    ]
    doc = json.loads(report.read_bytes())
    assert doc["references"] == [str(first), str(second)]
    assert doc["weights"] == {"levels": None, "frequencies": None}
    assert [entry["status"] for entry in doc["tracks"]] == ["ok"] * 3

    explicit = tmp_path / "explicit"
    assert run(mixes, first, explicit, "--reference", second, *flags)[0] == 0
    assert len(list(masters.rglob("*.wav"))) == 3
    for name in ("a.wav", "b.wav", "disc/c.wav"):
        assert (masters / name).read_bytes() == (explicit / name).read_bytes()


def test_single_mix_with_reference_folder(audio, tmp_path: Path) -> None:
    refs = make_folder(tmp_path / "refs", {"a.wav": audio.reference, "b.wav": audio.other_reference})
    result = tmp_path / "master.wav"
    explicit = tmp_path / "explicit.wav"
    assert run(audio.target, refs, result, "--force", "-q") == (0, "")
    assert run(audio.target, audio.reference, explicit, "--reference", audio.other_reference)[0] == 0
    assert result.read_bytes() == explicit.read_bytes()


@pytest.mark.parametrize("option", ["--reference", "--weights-levels", "--weights-frequencies"])
def test_folder_cannot_silently_change_reference_order(audio, tmp_path: Path, option: str) -> None:
    refs = make_folder(tmp_path / "refs", {"a.wav": audio.reference})
    result = tmp_path / "master.wav"
    value = audio.other_reference if option == "--reference" else "1"
    code, out = run(audio.target, refs, result, option, value)
    assert code == 2 and option in out and "reference files" in out
    assert not result.exists()


def test_only_the_positional_mastering_reference_accepts_a_folder(audio, tmp_path: Path) -> None:
    refs = make_folder(tmp_path / "refs", {"extra.wav": audio.other_reference})
    expected = (2, f"error: the reference is not a file: {refs}\n")
    assert run(audio.target, audio.reference, tmp_path / "master.wav", "--reference", refs) == expected
    assert run("profile", refs, "-o", tmp_path / "blend.mgprofile") == expected


@pytest.mark.parametrize("index", [0, 1, 2], ids=["mixes", "references", "results"])
def test_empty_path_does_not_select_the_working_directory(
    audio, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, index: int
) -> None:
    mixes = make_folder(tmp_path / "mixes", {"song.wav": audio.target})
    refs = make_folder(tmp_path / "refs", {"a.wav": audio.reference})
    masters = tmp_path / "masters"
    masters.mkdir()
    args = [str(mixes), str(refs), str(masters)]
    monkeypatch.chdir(args[index])
    args[index] = ""
    code, out = run(*args, "--force")
    assert code == 2 and "paths cannot be empty" in out
    assert not list(masters.iterdir())


def test_empty_and_unreadable_reference_albums_are_distinct(audio, tmp_path: Path) -> None:
    mixes = make_folder(tmp_path / "mixes", {"song.wav": audio.target})
    refs = make_folder(tmp_path / "refs", {"cover.jpg": audio.broken, "disc/track.wav": audio.reference})
    masters = tmp_path / "masters"
    report = tmp_path / "report.json"
    code, out = run(mixes, refs, masters, "--recursive", "--report", report)
    assert code == 2 and "no reference tracks" in out
    assert not report.exists()
    (refs / "good.wav").write_bytes(audio.reference.read_bytes())
    (refs / "bad.wav").write_bytes(audio.broken.read_bytes())
    code, out = run(mixes, refs, masters, "--report", report)
    assert code == 1 and "bad.wav" in out
    assert json.loads(report.read_bytes())["tracks"][0]["status"] == "error"
    assert not masters.exists()


@pytest.mark.parametrize("name", ["song.wav", "cover.jpg", ".hidden"])
def test_swapped_output_and_reference_folders_never_change_an_album(audio, tmp_path: Path, name: str) -> None:
    mixes = make_folder(tmp_path / "mixes", {"song.wav": audio.target})
    masters = make_folder(tmp_path / "masters", {"previous.wav": audio.other_reference})
    refs = make_folder(tmp_path / "refs", {name: audio.reference})
    log = tmp_path / "run.log"
    for flags in ([], ["--force"]):
        code, out = run(mixes, masters, refs, "--log", log, *flags)
        assert code == 2 and "empty" in out
        assert list(refs.iterdir()) == [refs / name]
        assert (refs / name).read_bytes() == audio.reference.read_bytes()
        assert not log.exists()


@pytest.mark.parametrize("output", ["mixes/out", "refs/out", "refs", "mixes"])
def test_results_cannot_go_in_either_album(audio, tmp_path: Path, output: str) -> None:
    mixes = make_folder(tmp_path / "mixes", {"song.wav": audio.target})
    refs = make_folder(tmp_path / "refs", {"a.wav": audio.reference})
    code, out = run(mixes, refs, tmp_path / output, "--force")
    assert code == 2 and "output" in out and "separate" in out
    assert sorted(tmp_path.rglob("*.wav")) == [mixes / "song.wav", refs / "a.wav"]


def test_mix_and_reference_albums_must_be_separate(audio, tmp_path: Path) -> None:
    mixes = make_folder(tmp_path / "mixes", {"song.wav": audio.target})
    refs = make_folder(mixes / "refs", {"a.wav": audio.reference})
    masters = tmp_path / "masters"
    for target, reference in ((mixes, refs), (refs, mixes), (mixes, mixes)):
        code, out = run(target, reference, masters, "--force")
        assert code == 2 and "separate" in out
    assert not masters.exists()


@pytest.mark.parametrize("option", ["--log", "--report"])
def test_auxiliary_files_stay_out_of_both_albums(audio, tmp_path: Path, option: str) -> None:
    mixes = make_folder(tmp_path / "mixes", {"song.wav": audio.target})
    refs = make_folder(tmp_path / "refs", {"a.wav": audio.reference})
    masters = tmp_path / "masters"
    for album in (mixes, refs):
        path = album / "extra.txt"
        code, out = run(mixes, refs, masters, option, path, "--force")
        assert code == 2 and option in out and "outside" in out
        assert not path.exists() and not masters.exists()


def test_single_mix_and_output_stay_out_of_reference_folder(audio, tmp_path: Path) -> None:
    refs = make_folder(tmp_path / "refs", {"a.wav": audio.reference})
    result = tmp_path / "master.wav"
    assert run(refs / "a.wav", refs, result)[0] == 2
    assert run(audio.target, refs, refs / "master.wav", "-b", 16, "-b", 24, "--force")[0] == 2
    assert run(audio.target, refs, result, "--recursive")[0] == 2
    assert list(refs.iterdir()) == [refs / "a.wav"]
    assert not result.exists()


def test_mix_linked_to_a_folder_reference_is_not_silently_skipped(audio, tmp_path: Path) -> None:
    refs = make_folder(tmp_path / "refs", {"a.wav": audio.reference})
    mixes = make_folder(tmp_path / "mixes", {"song.wav": audio.target})
    alias = mixes / "alias.wav"
    try:
        alias.hardlink_to(refs / "a.wav")
    except OSError as error:
        pytest.skip(f"cannot create hard links here: {error}")
    for source, output in ((mixes, tmp_path / "masters"), (alias, tmp_path / "out.wav")):
        code, out = run(source, refs, output, "--force")
        assert code == 2 and "also a reference" in out
        assert not output.exists()


@pytest.mark.parametrize("option", ["--log", "--report"])
def test_auxiliary_file_cannot_take_the_output_folder_name(audio, tmp_path: Path, option: str) -> None:
    mixes = make_folder(tmp_path / "mixes", {"song.wav": audio.target})
    refs = make_folder(tmp_path / "refs", {"a.wav": audio.reference})
    masters = tmp_path / "masters"
    code, out = run(mixes, refs, masters, option, masters, "--force")
    assert code == 2 and option in out
    assert not masters.exists()


def test_log_hard_link_to_a_folder_reference_is_refused(audio, tmp_path: Path) -> None:
    refs = make_folder(tmp_path / "refs", {"a.wav": audio.reference})
    log = tmp_path / "run.log"
    try:
        log.hardlink_to(refs / "a.wav")
    except OSError as error:
        pytest.skip(f"cannot create hard links here: {error}")
    code, out = run(audio.target, refs, tmp_path / "master.wav", "--force", "--log", log)
    assert code == 2 and "would overwrite a source" in out
    assert log.read_bytes() == audio.reference.read_bytes()


@pytest.mark.parametrize("name", ["master.16.wav", "master.24.wav", "master.preview.wav", "report.json"])
def test_reference_folder_requires_new_outputs_even_with_force(audio, tmp_path: Path, name: str) -> None:
    refs = make_folder(tmp_path / "refs", {"a.wav": audio.reference})
    existing = tmp_path / name
    existing.write_bytes(b"keep")
    result = tmp_path / "master.wav"
    code, out = run(
        audio.target, refs, result, "-b", 16, "-b", 24, "--preview", "--report", tmp_path / "report.json", "--force"
    )
    assert code == 2 and name in out and "Use --force" not in out
    assert existing.read_bytes() == b"keep"
    assert set(tmp_path.iterdir()) == {refs, existing}


@pytest.mark.parametrize("both_depths", [False, True], ids=["complete", "partial"])
@pytest.mark.parametrize("force", [False, True])
def test_album_rejects_outputs_created_between_tracks(
    audio, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, force: bool, both_depths: bool
) -> None:
    mixes = make_folder(tmp_path / "mixes", {"a.wav": audio.target, "b.wav": audio.target_48k})
    refs = make_folder(tmp_path / "refs", {"ref.wav": audio.reference})
    masters = tmp_path / "masters"
    report = tmp_path / "run.json"
    other = masters / ("b.16.wav" if both_depths else "b.wav")
    master = cli.master

    def concurrent(track, *args, **kwargs):
        result = master(track, *args, **kwargs)
        if track.target.name == "a.wav":
            other.write_bytes(b"another run")
        return result

    monkeypatch.setattr(cli, "master", concurrent)
    options = ["-b", "16", "-b", "24"] if both_depths else []
    if force:
        options.append("--force")
    code, out = run(mixes, refs, masters, "--report", report, *options)
    assert code == 1 and other.name in out and "--force" not in out
    first, second = json.loads(report.read_bytes())["tracks"]
    assert first["status"] == "ok" and second["status"] == "error"
    assert other.name in second["error"]["message"]
    assert other.read_bytes() == b"another run"
    assert not (masters / "b.24.wav").exists()


@pytest.mark.parametrize("option", ["--log", "--report"])
@pytest.mark.parametrize("batch", [False, True], ids=["single", "recursive"])
@pytest.mark.parametrize("album", [False, True], ids=["file", "album"])
def test_auxiliary_path_cannot_claim_a_required_directory(
    audio, tmp_path: Path, option: str, batch: bool, album: bool
) -> None:
    refs = make_folder(tmp_path / "refs", {"ref.wav": audio.reference}) if album else audio.reference
    masters = tmp_path / "masters"
    masters.mkdir()
    folder = masters / "disc"
    if batch:
        source = make_folder(tmp_path / "mixes", {"a.wav": audio.target, "disc/live/b.wav": audio.long_target})
        result = masters
        flags = ["--recursive"]
    else:
        source = audio.target
        result = folder / "song.wav"
        flags = []
    code, out = run(source, refs, result, option, folder, "--force", *flags)
    assert code == 2 and "disc" in out and "folder" in out
    assert not list(masters.iterdir())


def test_force_cannot_replace_a_concurrent_output_with_folder_references(
    audio, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    refs = make_folder(tmp_path / "refs", {"a.wav": audio.reference})
    result = tmp_path / "master.wav"

    def concurrent(*args, **kwargs) -> None:
        Path(kwargs["results"][0].file).write_bytes(b"new")
        result.write_bytes(b"another run")

    monkeypatch.setattr(cli, "process", concurrent)
    assert run(audio.target, refs, result, "--force")[0] == 1
    assert result.read_bytes() == b"another run"
