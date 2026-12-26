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

import errno
import shutil
from pathlib import Path

import pytest
import soundfile as sf

from matchering import cli
from matchering._cli import files

from .helpers import make_folder, run


def test_result_that_reaches_a_source_through_a_link_is_refused(audio, tmp_path: Path) -> None:
    link = tmp_path / "link.wav"
    try:
        link.symlink_to(audio.target)
    except (NotImplementedError, OSError) as error:
        pytest.skip(f"links are not allowed here: {error}")
    code, out = run(audio.target, audio.reference, link, "--force")
    assert code == 2
    assert out == f"error: the result of {audio.target} would overwrite a source: {link}\n"


def test_missing_target_or_reference_is_an_argument_error(audio, tmp_path: Path) -> None:
    missing = tmp_path / "missing.wav"
    assert run(missing, audio.reference, tmp_path / "a.wav") == (2, f"error: the target does not exist: {missing}\n")
    assert run(audio.target, missing, tmp_path / "a.wav") == (2, f"error: the reference is not a file: {missing}\n")


def test_existing_result_is_overwritten_only_with_force(audio, tmp_path: Path) -> None:
    result = tmp_path / "master.wav"
    result.write_bytes(b"old master")
    code, out = run(audio.target, audio.reference, result)
    assert code == 2
    assert out == f"error: {result} already exists. Use --force to overwrite it\n"
    assert result.read_bytes() == b"old master"
    assert run(audio.target, audio.reference, result, "-q", "--force") == (0, "")
    assert sf.info(result).subtype == "PCM_16"


def test_sources_are_never_overwritten_even_with_force(audio, tmp_path: Path) -> None:
    before = audio.target.read_bytes()
    code, out = run(audio.target, audio.reference, audio.target, "--force")
    assert code == 2
    assert out == f"error: the result of {audio.target} would overwrite a source: {audio.target}\n"
    assert audio.target.read_bytes() == before
    reference_before = audio.reference.read_bytes()
    code, out = run(audio.target, audio.reference, audio.reference, "--force")
    assert code == 2
    assert "would overwrite a source" in out
    assert audio.reference.read_bytes() == reference_before


def test_colliding_outputs_are_refused_before_anything_is_written(audio, tmp_path: Path) -> None:
    mixes = make_folder(tmp_path / "mixes", {"a.wav": audio.target, "a.flac": audio.target_flac})
    masters = tmp_path / "masters"
    code, out = run(mixes, audio.reference, masters)
    assert code == 2
    assert "two files would be written to the same place" in out
    assert not masters.exists()


def test_preview_name_that_belongs_to_another_track_is_a_collision(audio, tmp_path: Path) -> None:
    mixes = make_folder(tmp_path / "mixes", {"b.wav": audio.target, "b.preview.wav": audio.other_reference})
    code, out = run(mixes, audio.reference, tmp_path / "masters", "--preview")
    assert code == 2
    assert "b.preview.wav and" in out


def test_log_file_that_is_also_a_result_is_refused(audio, tmp_path: Path) -> None:
    result = tmp_path / "master.wav"
    code, out = run(audio.target, audio.reference, result, "--log", result)
    assert code == 2
    assert "two files would be written to the same place" in out
    assert not result.exists()


def test_result_folder_for_one_track_and_folder_options_for_one_track_are_argument_errors(
    audio, tmp_path: Path
) -> None:
    existing = tmp_path / "existing"
    existing.mkdir()
    assert run(audio.target, audio.reference, existing) == (
        2,
        f"error: {existing} is a folder. Name the result file, for example {existing / audio.target.name}\n",
    )
    for option in (["--recursive"], ["--format", "flac"]):
        code, out = run(audio.target, audio.reference, tmp_path / "a.wav", *option)
        assert code == 2 and "is for a folder of tracks" in out


def test_failed_run_leaves_no_result_and_no_temporary_files(
    audio, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    result = tmp_path / "master.wav"
    stale = tmp_path / "master.tmp-00000000.wav"
    stale.write_bytes(b"unrelated recording")

    def failing(*args, **kwargs) -> None:
        for required in kwargs["results"]:
            Path(required.file).write_bytes(b"half a file")
        raise RuntimeError("disk on fire")

    monkeypatch.setattr(cli, "process", failing)
    code, out = run(audio.target, audio.reference, result)
    assert code == 1
    assert out.splitlines() == [
        f"error: {audio.target}: RuntimeError: disk on fire",
        "run with --verbose to see the traceback",
    ]
    assert not result.exists()
    assert list(tmp_path.iterdir()) == [stale]
    assert stale.read_bytes() == b"unrelated recording"
    code, out = run(audio.target, audio.reference, result, "-v")
    assert code == 1
    assert "Traceback (most recent call last)" in out and "disk on fire" in out
    monkeypatch.undo()
    assert run(audio.target, audio.reference, result, "-q") == (0, "")
    assert sorted(path.name for path in tmp_path.iterdir()) == ["master.tmp-00000000.wav", "master.wav"]


def test_interrupted_run_leaves_no_result(audio, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def interrupted(*args, **kwargs) -> None:
        for required in kwargs["results"]:
            Path(required.file).write_bytes(b"half a file")
        raise KeyboardInterrupt

    monkeypatch.setattr(cli, "process", interrupted)
    code, out = run(audio.target, audio.reference, tmp_path / "master.wav")
    assert code == 130
    assert out.splitlines() == ["error: interrupted"]
    assert list(tmp_path.iterdir()) == []


def test_result_that_differs_from_the_source_by_case_only(audio, tmp_path: Path) -> None:
    source = make_folder(tmp_path / "mixes", {"song.wav": audio.target}) / "song.wav"
    result = tmp_path / "mixes" / "SONG.WAV"
    same_file = result.exists() and result.samefile(source)
    code, out = run(source, audio.reference, result, "--force")
    if same_file:
        assert code == 2 and "would overwrite a source" in out
    else:
        assert code == 0
    assert sf.info(source).subtype == "FLOAT"


def test_tmp_in_a_source_name_is_not_a_reason_to_delete_it(audio, tmp_path: Path) -> None:
    source = tmp_path / "master.tmp-original.wav"
    shutil.copyfile(audio.target, source)
    result = tmp_path / "master.wav"
    assert run(source, audio.reference, result)[0] == 0
    assert source.read_bytes() == audio.target.read_bytes()


def test_log_hard_link_cannot_modify_a_source(audio, tmp_path: Path) -> None:
    source = tmp_path / "source.wav"
    shutil.copyfile(audio.target, source)
    log = tmp_path / "run.log"
    try:
        log.hardlink_to(source)
    except OSError as error:
        pytest.skip(f"cannot create hard links here: {error}")
    code, out = run(source, audio.reference, tmp_path / "a.wav", "--log", log, "--force")
    assert code == 2 and "would overwrite a source" in out
    assert source.read_bytes() == audio.target.read_bytes()


@pytest.mark.parametrize("verbose", [False, True])
def test_no_force_protects_a_result_created_during_mastering(
    audio, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, verbose: bool
) -> None:
    result = tmp_path / "master.wav"

    def concurrent(*args, **kwargs) -> None:
        Path(kwargs["results"][0].file).write_bytes(b"new")
        result.write_bytes(b"another run")

    monkeypatch.setattr(cli, "process", concurrent)
    flags = ["-v"] if verbose else []
    code, out = run(audio.target, audio.reference, result, *flags)
    assert code == 1
    if verbose:
        assert "FileExistsError" in out and "Traceback" in out
    else:
        assert f"{result} already exists. Matchering left it untouched." in out
        assert ".matchering-" not in out
    assert result.read_bytes() == b"another run"
    assert list(tmp_path.iterdir()) == [result]


def test_existing_preview_error_names_the_preview(audio, tmp_path: Path) -> None:
    (tmp_path / "master.preview.wav").write_bytes(b"preview")
    code, out = run(audio.target, audio.reference, tmp_path / "master.wav", "--preview")
    assert code == 2 and "master.preview.wav already exists" in out


def test_single_file_keeps_the_extension_as_typed(audio, tmp_path: Path) -> None:
    code, _ = run(audio.target, audio.reference, tmp_path / "Master.WAV")
    assert code == 0
    assert [p.name for p in tmp_path.iterdir()] == ["Master.WAV"]
    # The case of the extension does not change the rules of the format
    code, out = run(audio.target, audio.reference, tmp_path / "Song.FLAC", "-b", "32")
    assert code == 2 and "FLAC does not support 32-bit float" in out
    if sf.check_format("MP3", "MPEG_LAYER_III"):
        code, _ = run(audio.target, audio.reference, tmp_path / "Song.MP3", "-q")
        assert code == 0 and sf.info(tmp_path / "Song.MP3").format == "MP3"


def test_log_without_a_file_name_is_an_argument_error(audio, tmp_path: Path) -> None:
    result = tmp_path / "master.wav"
    code, out = run(audio.target, audio.reference, result, "--log", "")
    assert code == 2 and "--log needs a file name" in out
    assert not result.exists()


def test_the_filesystem_root_is_a_parent_of_the_input_folder(tmp_path: Path) -> None:
    assert files.is_inside(files.key(tmp_path), files.key(Path(tmp_path.anchor)))


def test_output_folder_cannot_hold_its_own_tracks(audio, tmp_path: Path) -> None:
    mixes = make_folder(tmp_path / "mixes", {"a.wav": audio.target})
    code, out = run(mixes, audio.reference, mixes, "--format", "flac")
    assert code == 2 and "cannot be the input folder" in out
    assert [path.suffix for path in mixes.iterdir()] == [".wav"]


def test_output_path_that_is_a_file_is_an_argument_error(audio, tmp_path: Path) -> None:
    mixes = make_folder(tmp_path / "mixes", {"a.wav": audio.target})
    code, out = run(mixes, audio.reference, audio.target)
    assert code == 2 and "expected an output folder, got a file" in out


def test_profile_never_overwrites_a_source_or_shares_the_log_with_one(audio, tmp_path: Path) -> None:
    # SoundFile looks at the content, so a track may carry the name of a profile
    ref = tmp_path / "ref.mgprofile"
    ref.write_bytes(audio.other_reference.read_bytes())
    profile = tmp_path / "p.mgprofile"
    assert run("profile", ref, "-o", ref) == (2, f"error: the profile would overwrite a source: {ref}\n")
    assert run("profile", audio.reference, "-o", profile, "--log", audio.reference) == (
        2,
        f"error: the log would overwrite a source: {audio.reference}\n",
    )
    assert ref.read_bytes() == audio.other_reference.read_bytes()
    assert not profile.exists()


def test_report_and_log_are_protected_like_the_results(audio, tmp_path: Path) -> None:
    same = tmp_path / "same.wav"
    report = tmp_path / "report.json"
    assert run(audio.target, audio.reference, tmp_path / "a.wav", "--report", audio.target) == (
        2,
        f"error: the report would overwrite a source: {audio.target}\n",
    )
    assert run(audio.target, audio.reference, same, "--report", same) == (
        2,
        f"error: two files would be written to the same place: {same} and {same}\n",
    )
    assert run(audio.target, audio.reference, tmp_path / "a.wav", "--log", report, "--report", report) == (
        2,
        f"error: two files would be written to the same place: {report} and {report}\n",
    )
    assert run(audio.target, audio.reference, tmp_path / "a.wav", "--report", "") == (
        2,
        "error: --report needs a file name\n",
    )
    assert not same.exists() and not report.exists() and not (tmp_path / "a.wav").exists()


def test_new_profile_cannot_replace_a_concurrent_writer(audio, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "profile.mgprofile"
    analyze = cli.analyze

    def race(*args, **kwargs):
        profile = analyze(*args, **kwargs)
        path.write_bytes(b"competitor")
        return profile

    monkeypatch.setattr(cli, "analyze", race)
    assert run("profile", audio.reference, "-o", path)[0] == 1
    assert path.read_bytes() == b"competitor"


def test_new_report_cannot_replace_a_concurrent_writer(audio, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    report = tmp_path / "report.json"
    process = cli.process

    def race(*args, **kwargs):
        report.write_bytes(b"competitor")
        return process(*args, **kwargs)

    monkeypatch.setattr(cli, "process", race)
    code, out = run(audio.target, audio.reference, tmp_path / "a.wav", "--report", report)
    assert code == 1 and "could not write" in out
    assert report.read_bytes() == b"competitor"


@pytest.mark.parametrize("reason", [errno.EOPNOTSUPP, errno.EPERM])
def test_no_hard_links_still_preserves_a_concurrent_output(tmp_path: Path, monkeypatch, reason: int) -> None:
    source, result = tmp_path / "temporary", tmp_path / "master.wav"
    source.write_bytes(b"finished")

    def unsupported(*args):
        raise OSError(reason, "no hard links")

    monkeypatch.setattr(files.os, "link", unsupported)
    files._publish_new(source, result)
    assert result.read_bytes() == b"finished"
    result.write_bytes(b"another writer")
    with pytest.raises(FileExistsError):
        files._publish_new(source, result)
    assert result.read_bytes() == b"another writer"


def test_failed_copy_without_hard_links_leaves_no_partial_file(tmp_path: Path, monkeypatch) -> None:
    source, result = tmp_path / "temporary", tmp_path / "report.json"
    source.write_bytes(b"finished")

    def unsupported(*args):
        raise OSError(errno.EOPNOTSUPP, "no hard links")

    def full(src, dst):
        dst.write(src.read(1))
        raise OSError(errno.ENOSPC, "disk full")

    monkeypatch.setattr(files.os, "link", unsupported)
    monkeypatch.setattr(shutil, "copyfileobj", full)
    with pytest.raises(OSError, match="disk full"):
        files._publish_new(source, result)
    assert not result.exists()


@pytest.mark.parametrize("empty", [0, 1, 2])
def test_empty_argument_does_not_select_the_current_folder(audio, tmp_path: Path, empty: int) -> None:
    args = [str(audio.target), str(audio.reference), str(tmp_path / "master.wav")]
    args[empty] = ""
    assert run(*args) == (2, "error: the mix, reference and output paths cannot be empty\n")
