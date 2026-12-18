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

import argparse
import io
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

import matchering
from matchering import cli
from matchering.log.handlers import info as library_info
from matchering.log.handlers import warning as library_warning

ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
COLOR = re.compile(r"\x1b\[(?:[0-9;]*;)?(?:3[0-8]|9[0-7]|38;5;\d+|38;2;[\d;]+)m")
STAGE_LINES = [
    "Loading and analysis",
    "Matching levels",
    "Matching frequencies",
    "Correcting levels",
    "Final processing and saving",
    "Exporting various audio formats",
]


def run_raw(*argv: object, live: bool = False) -> tuple[int, str]:
    out = io.StringIO()
    code = cli.main([str(arg) for arg in argv], stream=out, live=live)
    return code, out.getvalue()


def run(*argv: object, live: bool = False) -> tuple[int, str]:
    code, raw = run_raw(*argv, live=live)
    return code, ANSI.sub("", raw)


def make_folder(folder: Path, names: dict[str, Path]) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    for name, source in names.items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(source, folder / name)
    return folder


def test_old_and_new_spellings_of_the_flags_mean_the_same() -> None:
    parser = cli.build_parser()
    old = parser.parse_args(
        ["a.wav", "b.wav", "c.wav", "--no_limiter", "--dont_normalize", "--log", "log.txt", "-b", "24"]
    )
    new = parser.parse_args(
        ["a.wav", "b.wav", "c.wav", "--no-limiter", "--dont-normalize", "--log", "log.txt", "--bit", "24"]
    )
    assert old == new
    assert old.no_limiter and old.dont_normalize and old.bit == [24]
    assert parser.parse_args(["a.wav", "b.wav", "c.wav"]).bit is None


def test_version_and_invalid_arguments_use_argparse_exit_codes(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as stopped:
        cli.main(["--version"])
    assert stopped.value.code == 0
    assert capsys.readouterr().out == f"matchering {matchering.__version__}\n"
    with pytest.raises(SystemExit) as stopped:
        cli.main(["a.wav", "b.wav", "c.wav", "-b", "12"])
    assert stopped.value.code == 2
    assert "invalid choice" in capsys.readouterr().err


def test_module_entry_point_prints_the_version() -> None:
    completed = subprocess.run([sys.executable, "-m", "matchering", "--version"], capture_output=True, text=True)
    assert completed.returncode == 0
    assert completed.stdout == f"matchering {matchering.__version__}\n"


def test_single_track_gives_the_same_bytes_as_the_library(audio, tmp_path: Path) -> None:
    result = tmp_path / "master.wav"
    code, out = run(audio.target, audio.reference, result)
    assert code == 0
    expected = tmp_path / "library.wav"
    matchering.process(audio.target, audio.reference, [matchering.pcm16(expected)])
    assert result.read_bytes() == expected.read_bytes()
    assert out.splitlines()[:6] == STAGE_LINES
    assert re.fullmatch(r"done in [\d.]+ s: " + re.escape(f"{result} (0:03, 16-bit WAV)"), out.splitlines()[-1])


def test_stages_are_printed_without_codes_and_preview_adds_one(audio, tmp_path: Path) -> None:
    code, out = run(audio.target, audio.reference, tmp_path / "a.wav", "--preview")
    assert code == 0
    lines = out.splitlines()
    assert lines[:7] == [*STAGE_LINES, "Making previews"]
    assert "Star it" not in out


def test_quiet_leaves_errors_only(audio, tmp_path: Path) -> None:
    assert run(audio.target, audio.reference, tmp_path / "a.wav", "-q") == (0, "")
    # A track that is too short fails after loading, so the output does not depend on FFmpeg
    code, out = run(audio.tiny, audio.reference, tmp_path / "b.wav", "-q")
    assert code == 1
    assert out.splitlines() == [f"error 4003: The track length is too small in the TARGET file: {audio.tiny}"]


def test_track_without_a_mono_signal_names_the_code_and_the_file(audio, tmp_path: Path) -> None:
    silent = tmp_path / "silent.wav"
    data, sample_rate = sf.read(audio.target, always_2d=True)
    sf.write(silent, np.zeros_like(data), sample_rate, subtype="FLOAT")

    code, out = run(silent, audio.reference, tmp_path / "a.wav", "-q")
    assert code == 1
    assert out.splitlines() == [f"error 4006: The TARGET has no usable signal when mixed to mono: {silent}"]
    code, out = run(audio.target, silent, tmp_path / "b.wav", "-q")
    assert code == 1
    assert out.splitlines() == [f"error 4109: The REFERENCE has no usable signal when mixed to mono: {silent}"]


def test_library_error_names_the_code_the_file_and_the_limit(
    audio, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    original = matchering.Config.__init__

    def short(self, *args, **kwargs) -> None:
        kwargs.setdefault("max_length", 2.0)
        kwargs.setdefault("max_piece_size", 1.0)
        original(self, *args, **kwargs)

    monkeypatch.setattr(matchering.Config, "__init__", short)
    code, out = run(audio.target, audio.reference, tmp_path / "a.wav")
    assert code == 1
    assert out.splitlines() == [
        "Loading and analysis",
        f"error 4002: Track length is exceeded in the TARGET file: {audio.target}",
        "the limit is 2 seconds",
    ]
    code, out = run(audio.short, audio.long_reference, tmp_path / "b.wav")
    assert code == 1
    assert out.splitlines()[1:] == [
        f"error 4102: Track length is exceeded in the REFERENCE file: {audio.long_reference}",
        "the limit is 2 seconds",
    ]
    assert "Traceback" not in out


def test_ffmpeg_hint_needs_a_missing_ffmpeg_on_the_decoding_path(
    audio, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PATH", "")
    assert shutil.which("ffmpeg") is None
    code, out = run(audio.broken, audio.reference, tmp_path / "a.wav")
    assert code == 1
    assert out.splitlines() == [
        "Loading and analysis",
        f"error 4001: Audio stream error in the TARGET file: {audio.broken}",
        cli.FFMPEG_HINT,
    ]


@pytest.mark.ffmpeg
@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg is not installed")
def test_no_install_hint_when_ffmpeg_cannot_decode_the_file(audio, tmp_path: Path) -> None:
    code, out = run(audio.broken, audio.reference, tmp_path / "a.wav")
    assert code == 1
    assert cli.FFMPEG_HINT not in out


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
    if sf.check_format("MP3", "MPEG_LAYER_III"):
        code, out = run(audio.target, audio.reference, tmp_path / "f.mp3", "-q")
        assert code == 0
        assert sf.info(tmp_path / "f.mp3").format == "MP3"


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


def test_log_includes_debug_messages_and_survives_a_rejected_run(audio, tmp_path: Path) -> None:
    result = tmp_path / "master.wav"
    log = tmp_path / "run.log"
    assert run(audio.target, audio.reference, result, "-q", "--log", log)[0] == 0
    lines = log.read_text(encoding="utf-8").splitlines()
    stamp = r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d,\d{3}:"
    assert re.fullmatch(stamp + r" {3}DEBUG: matchering " + re.escape(matchering.__version__), lines[0])
    assert any(re.fullmatch(stamp + r" {4}INFO: Matching levels", line) for line in lines)
    assert any(":   DEBUG: Loading the TARGET file: " in line for line in lines)
    before = log.read_bytes()
    assert run(audio.target, audio.reference, result, "-q", "--log", log)[0] == 2
    assert log.read_bytes() == before


def test_log_file_also_gets_errors(audio, tmp_path: Path) -> None:
    log = tmp_path / "run.log"
    code, _ = run(audio.broken, audio.reference, tmp_path / "a.wav", "-q", "--log", log)
    assert code == 1
    last = log.read_text(encoding="utf-8").splitlines()[-1]
    assert last.endswith(f":   ERROR: error 4001: Audio stream error in the TARGET file: {audio.broken}")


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


def test_cli_log_handlers_are_detached_after_the_run(audio, tmp_path: Path) -> None:
    out = io.StringIO()
    assert cli.main([str(audio.target), str(audio.reference), str(tmp_path / "a.wav")], stream=out, live=False) == 0
    before = out.getvalue()
    library_info(matchering.Code.INFO_LOADING)
    library_warning(matchering.Code.WARNING_TARGET_IS_CLIPPING)
    assert out.getvalue() == before


@pytest.fixture
def live_terminal(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("rich.console.detect_legacy_windows", lambda: False)
    monkeypatch.setenv("TERM", "xterm-256color")
    monkeypatch.delenv("TTY_INTERACTIVE", raising=False)
    monkeypatch.setenv("COLUMNS", "100")
    monkeypatch.delenv("NO_COLOR", raising=False)


def test_live_progress_shows_track_numbers_and_asks_for_a_star_once(audio, tmp_path: Path, live_terminal: None) -> None:
    code, raw = run_raw(audio.target, audio.reference, tmp_path / "a.wav", "--preview", live=True)
    text = ANSI.sub("", raw)
    assert code == 0
    assert "Track 1/1" not in text
    assert text.count("Star it") == 1
    mixes = make_folder(tmp_path / "mixes", {"a.wav": audio.target, "b.wav": audio.target_flac})
    code, raw = run_raw(mixes, audio.reference, tmp_path / "masters", live=True)
    text = ANSI.sub("", raw)
    assert code == 0
    # Every track opens with its own live line
    assert "Track 1/2" in text and "Track 2/2" in text
    assert text.count("Star it") == 1


def test_progress_counts_completed_stages(live_terminal: None) -> None:
    for preview, total in ((True, 7), (False, 6)):
        args = argparse.Namespace(quiet=False, verbose=False, no_color=False, preview=preview)
        ui = cli.Interface(args, io.StringIO(), live=True)
        progress = ui.progress
        assert progress is not None
        ui.begin(cli.Track(Path("a.wav"), ()), 2, 3)
        task = progress.tasks[0]
        assert (task.fields["track"], task.fields["stage"], task.completed, task.total) == ("Track 2/3", "", 0, total)
        statuses = [f"{code}: {text}" for code, text in zip(cli.STAGES, [*STAGE_LINES, "Making previews"], strict=True)]
        for number, message in enumerate(statuses[:total], 1):
            # Notes and warnings do not advance the progress bar
            ui.info("2101: The TARGET audio is mono. Converting it to stereo...")
            ui.warning("3002: The applied limiter is detected in the TARGET file")
            ui.info(message)
            stage = f"Stage {number}/{total}"
            assert (task.fields["stage"], task.completed, task.description) == (stage, number - 1, message[6:])
        ui.info("2010: The task is completed")
        assert task.completed == total
        assert not ui.running and progress.tasks == []
        # One track has no track counter
        ui.begin(cli.Track(Path("b.wav"), ()), 1, 1)
        assert (progress.tasks[0].fields["track"], progress.tasks[0].total) == ("", total)
        ui.info("2010: The task is completed")
        assert progress.tasks == []


def test_a_failed_run_does_not_ask_for_the_star(audio, tmp_path: Path, live_terminal: None) -> None:
    code, text = run(audio.broken, audio.reference, tmp_path / "a.wav", live=True)
    assert code == 1
    assert "Star it" not in text


def test_colors_follow_the_flag_and_the_environment(
    audio, tmp_path: Path, live_terminal: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    code, raw = run_raw(audio.target, audio.reference, tmp_path / "a.wav", live=True)
    assert code == 0
    assert COLOR.search(raw)
    for name, change in (("b.wav", ["--no-color"]), ("c.wav", [])):
        if not change:
            monkeypatch.setenv("NO_COLOR", "1")
        code, raw = run_raw(audio.target, audio.reference, tmp_path / name, *change, live=True)
        assert code == 0
        assert not COLOR.search(raw)
        assert "done in" in ANSI.sub("", raw)


def test_narrow_window_gets_plain_lines(
    audio, tmp_path: Path, live_terminal: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("COLUMNS", "44")
    code, text = run(audio.target, audio.reference, tmp_path / "a.wav", live=True)
    assert code == 0
    assert "Stage" not in text
    assert text.count("Star it") == 1
    assert [line for line in text.splitlines() if line in STAGE_LINES] == STAGE_LINES


def test_stage_codes_and_message_parsing() -> None:
    assert cli.STAGES == (2003, 2004, 2005, 2006, 2007, 2008, 2009)
    assert cli.split_code("2004: Matching levels") == (2004, "Matching levels")
    assert cli.split_code("no code here: at all") == (0, "no code here: at all")


def test_notes_and_warnings_are_printed_but_not_counted_as_stages(audio, tmp_path: Path) -> None:
    code, out = run(audio.target, audio.mono_reference, tmp_path / "a.wav")
    assert code == 0
    lines = out.splitlines()
    assert "The REFERENCE audio is mono. Converting it to stereo..." in lines
    assert [line for line in lines if line in STAGE_LINES] == STAGE_LINES


def test_names_outside_the_console_encoding_do_not_crash(audio, tmp_path: Path, live_terminal: None) -> None:
    # A Cyrillic name and a name that cp1251 cannot hold, written as escapes to keep the file ASCII
    names = ["\u043f\u0435\u0441\u043d\u044f [01].wav", "\u66f2.wav"]
    mixes = make_folder(tmp_path / "mixes", {names[0]: audio.target, names[1]: audio.target_flac})
    for live in (False, True):
        masters = tmp_path / f"masters{live}"
        stream = io.TextIOWrapper(io.BytesIO(), encoding="cp1251", errors="backslashreplace")
        code = cli.main([str(mixes), str(audio.reference), str(masters)], stream=stream, live=live)
        assert code == 0
        assert sorted(path.relative_to(masters).as_posix() for path in masters.rglob("*.wav")) == names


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


def test_no_force_protects_a_result_created_during_mastering(
    audio, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    result = tmp_path / "master.wav"

    def concurrent(*args, **kwargs) -> None:
        Path(kwargs["results"][0].file).write_bytes(b"new")
        result.write_bytes(b"another run")

    monkeypatch.setattr(cli, "process", concurrent)
    code, out = run(audio.target, audio.reference, result)
    assert code == 1
    assert f"{result} already exists. Matchering left it untouched." in out
    assert ".matchering-" not in out
    assert result.read_bytes() == b"another run"
    assert list(tmp_path.iterdir()) == [result]


def test_verbose_keeps_the_traceback_for_a_concurrent_result(
    audio, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    result = tmp_path / "master.wav"

    def concurrent(*args, **kwargs) -> None:
        Path(kwargs["results"][0].file).write_bytes(b"new")
        result.write_bytes(b"another run")

    monkeypatch.setattr(cli, "process", concurrent)
    code, out = run(audio.target, audio.reference, result, "-v")
    assert code == 1
    assert "FileExistsError" in out and "Traceback" in out


def test_an_unwritable_log_does_not_raise_a_traceback(audio, tmp_path: Path) -> None:
    result = tmp_path / "master.wav"
    code, out = run(audio.target, audio.reference, result, "--log", tmp_path / "missing" / "run.log")
    assert code == 2 and "run.log" in out and "Traceback" not in out
    assert not result.exists()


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


def test_a_folder_is_not_a_completed_output(audio, tmp_path: Path) -> None:
    mixes = make_folder(tmp_path / "tracks", {"take.wav": audio.target})
    (tmp_path / "out" / "take.wav").mkdir(parents=True)
    code, out = run(mixes, audio.reference, tmp_path / "out")
    assert code == 2 and "folder" in out


@pytest.mark.parametrize("quiet", [True, False])
def test_unavailable_duration_does_not_interrupt_a_batch(
    audio, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, quiet: bool
) -> None:
    mixes = make_folder(tmp_path / "tracks", {"a.wav": audio.target, "b.wav": audio.target})
    masters = tmp_path / "masters"

    def broken_info(path):
        if quiet:
            pytest.fail("quiet mode does not need the duration")
        raise RuntimeError("no metadata")

    monkeypatch.setattr(cli, "duration", broken_info)
    code, _ = run(mixes, audio.reference, masters, *(["-q"] if quiet else []))
    assert code == 0
    assert sorted(p.name for p in masters.iterdir()) == ["a.wav", "b.wav"]


def test_verbose_includes_library_tracebacks(audio, tmp_path: Path) -> None:
    code, out = run(audio.broken, audio.reference, tmp_path / "master.wav", "-v")
    assert code == 1 and "Traceback" in out and "4001" in out


def test_the_filesystem_root_is_a_parent_of_the_input_folder(tmp_path: Path) -> None:
    assert cli.is_inside(cli.key(tmp_path), cli.key(Path(tmp_path.anchor)))


def test_output_folder_cannot_hold_its_own_tracks(audio, tmp_path: Path) -> None:
    mixes = make_folder(tmp_path / "mixes", {"a.wav": audio.target})
    code, out = run(mixes, audio.reference, mixes, "--format", "flac")
    assert code == 2 and "cannot be the input folder" in out
    assert [path.suffix for path in mixes.iterdir()] == [".wav"]


def test_output_path_that_is_a_file_is_an_argument_error(audio, tmp_path: Path) -> None:
    mixes = make_folder(tmp_path / "mixes", {"a.wav": audio.target})
    code, out = run(mixes, audio.reference, audio.target)
    assert code == 2 and "expected an output folder, got a file" in out


def test_hidden_files_and_folders_are_not_tracks(audio, tmp_path: Path) -> None:
    mixes = make_folder(
        tmp_path / "mixes", {"a.wav": audio.target, ".hidden.wav": audio.target_flac, ".trash/b.wav": audio.target_mp3}
    )
    masters = tmp_path / "masters"
    code, _ = run(mixes, audio.reference, masters, "--recursive", "-q")
    assert code == 0
    assert [path.relative_to(masters).as_posix() for path in masters.rglob("*.*")] == ["a.wav"]


def test_no_star_when_nothing_was_mastered(audio, tmp_path: Path, live_terminal: None) -> None:
    mixes = make_folder(tmp_path / "mixes", {"a.wav": audio.target})
    masters = tmp_path / "masters"
    assert run(mixes, audio.reference, masters, "-q")[0] == 0
    code, text = run(mixes, audio.reference, masters, live=True)
    assert code == 0
    assert "all outputs already exist" in text
    assert "Star it" not in text


def test_dumb_terminal_gets_plain_lines(
    audio, tmp_path: Path, live_terminal: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TERM", "dumb")
    code, text = run(audio.target, audio.reference, tmp_path / "a.wav", live=True)
    assert code == 0
    assert "Stage" not in text
    assert [line for line in text.splitlines() if line in STAGE_LINES] == STAGE_LINES


# ---- profiles, several references, EQ strength and the JSON report


def stereo(mid: np.ndarray, side: np.ndarray) -> np.ndarray:
    return np.column_stack((mid + side, mid - side))


def noise(seed: int, seconds: float = 3) -> np.ndarray:
    return np.random.default_rng(seed).standard_normal(round(44100 * seconds)) * 0.2


def test_profile_command_saves_what_the_library_saves(audio, tmp_path: Path) -> None:
    profile = tmp_path / "mix.mgprofile"
    code, out = run(
        "profile",
        audio.reference,
        audio.other_reference,
        "-o",
        profile,
        "--weights-levels",
        "70,30",
        "--weights-frequencies",
        "40,60",
    )
    assert code == 0
    assert out.splitlines()[-1].startswith(f"saved {profile} (2 references)")
    expected = matchering.analyze(
        [str(audio.reference), str(audio.other_reference)],
        reference_weights_levels=[70, 30],
        reference_weights_frequencies=[40, 60],
    )
    loaded = matchering.Profile.load(profile)
    assert loaded.reference_weights_levels == expected.reference_weights_levels == (70, 30)
    assert loaded.reference_weights_frequencies == (40, 60)
    for saved, mine in zip(loaded.analyses, expected.analyses, strict=True):
        assert np.array_equal(saved.mid_average_fft, mine.mid_average_fft)
        assert saved.match_rms == mine.match_rms


def test_profile_command_refuses_wrong_names_and_replaces_only_with_force(audio, tmp_path: Path) -> None:
    profile = tmp_path / "mix.mgprofile"
    wrong = tmp_path / "mix.json"
    missing = audio.folder / "missing.wav"
    assert run("profile", audio.reference, "-o", wrong) == (2, f"error: {wrong} must end with .mgprofile\n")
    assert run("profile", missing, "-o", profile) == (2, f"error: the reference is not a file: {missing}\n")
    assert not wrong.exists() and not profile.exists()

    assert run("profile", audio.reference, audio.other_reference, "-o", profile, "-q") == (0, "")
    assert run("profile", audio.reference, "-o", profile) == (
        2,
        f"error: {profile} already exists. Use --force to overwrite it\n",
    )
    assert len(matchering.Profile.load(profile).analyses) == 2
    assert run("profile", audio.other_reference, "-o", profile, "--force", "-q") == (0, "")
    assert len(matchering.Profile.load(profile).analyses) == 1


def test_profile_command_makes_a_missing_folder_and_reports_bad_weights(audio, tmp_path: Path) -> None:
    deep = tmp_path / "deep" / "y.mgprofile"
    assert run("profile", audio.reference, "-o", deep, "--weights-levels", "70,x") == (
        2,
        "error: --weights-levels needs numbers separated by commas, for example 70,30\n",
    )
    assert not deep.parent.exists()
    assert run("profile", audio.reference, "-o", deep, "--weights-frequencies", "x", "-q") == (
        2,
        "error: --weights-frequencies needs numbers separated by commas, for example 70,30\n",
    )
    assert run("profile", audio.reference, "-o", deep, "-q") == (0, "")
    assert deep.is_file()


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


def test_a_profile_as_the_reference_gives_the_same_master(audio, tmp_path: Path) -> None:
    profile = tmp_path / "reference.mgprofile"
    matchering.analyze(audio.reference).save(profile)
    assert run(audio.target, profile, tmp_path / "by_profile.wav")[0] == 0
    assert run(audio.target, audio.reference, tmp_path / "by_audio.wav")[0] == 0
    assert (tmp_path / "by_profile.wav").read_bytes() == (tmp_path / "by_audio.wav").read_bytes()


def test_several_references_and_weights_match_the_library(audio, tmp_path: Path) -> None:
    code, _ = run(
        audio.target,
        audio.reference,
        tmp_path / "cli.wav",
        "--reference",
        audio.other_reference,
        "--weights-levels",
        "70,30",
        "--weights-frequencies",
        "40,60",
    )
    assert code == 0
    matchering.process(
        str(audio.target),
        [str(audio.reference), str(audio.other_reference)],
        [matchering.pcm16(str(tmp_path / "library.wav"))],
        reference_weights_levels=[70, 30],
        reference_weights_frequencies=[40, 60],
    )
    assert (tmp_path / "cli.wav").read_bytes() == (tmp_path / "library.wav").read_bytes()

    # A composite profile is one reference for the weights
    mix = tmp_path / "mix.mgprofile"
    run("profile", audio.reference, audio.other_reference, "-o", mix, "--weights-levels", "70,30", "-q")
    code, _ = run(
        audio.target,
        mix,
        tmp_path / "cli2.wav",
        "--reference",
        audio.long_reference,
        "--weights-levels",
        "70,30",
        "--weights-frequencies",
        "60,40",
    )
    assert code == 0
    matchering.process(
        str(audio.target),
        [mix, str(audio.long_reference)],
        [matchering.pcm16(str(tmp_path / "library2.wav"))],
        reference_weights_levels=[70, 30],
        reference_weights_frequencies=[60, 40],
    )
    assert (tmp_path / "cli2.wav").read_bytes() == (tmp_path / "library2.wav").read_bytes()


def test_eq_strength_reaches_the_config(audio, tmp_path: Path) -> None:
    assert run(audio.target, audio.reference, tmp_path / "weak.wav", "--eq-strength", "0.7")[0] == 0
    assert run(audio.target, audio.reference, tmp_path / "full.wav")[0] == 0
    matchering.process(
        str(audio.target),
        str(audio.reference),
        [matchering.pcm16(str(tmp_path / "library.wav"))],
        matchering.Config(eq_strength=0.7),
    )
    assert (tmp_path / "weak.wav").read_bytes() == (tmp_path / "library.wav").read_bytes()
    assert (tmp_path / "weak.wav").read_bytes() != (tmp_path / "full.wav").read_bytes()
    for bad in ("1.5", "-0.5", "nan"):
        assert run(audio.target, audio.reference, tmp_path / "bad.wav", "--eq-strength", bad) == (
            2,
            "error: --eq-strength must be between 0 and 1\n",
        )
    assert not (tmp_path / "bad.wav").exists()


def test_weights_of_the_wrong_count_keep_their_code(audio, tmp_path: Path) -> None:
    code, out = run(
        audio.target,
        audio.reference,
        tmp_path / "a.wav",
        "--reference",
        audio.other_reference,
        "--weights-levels",
        "1",
    )
    assert code == 1
    assert out.splitlines()[-1].startswith("error 4105: Invalid reference weights.")
    assert not (tmp_path / "a.wav").exists()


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
        "dither": False,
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
    # The private temporary folder of the run never shows up
    results = track["report"]["results"]
    assert sorted(Path(item["file"]).name for item in results) == ["a.16.wav", "a.24.wav"]
    assert [item["dither"] for item in results] == [False, False]
    assert Path(results[0]["file"]) == tmp_path / "a.16.wav"
    loudness = results[0]["loudness"]
    target = track["report"]["target"]
    assert loudness["integrated_lufs"] > target["integrated_lufs"]
    assert loudness["true_peak_db"] > target["true_peak_db"]
    # The summary line carries the same numbers, before and after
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
    plain = settings("plain", "--no-limiter", "--eq-strength", "0.5", "-b", "24")
    assert (plain["eq_strength"], plain["limiter"], plain["normalize"], plain["bit_depths"]) == (0.5, False, True, [24])
    # Level matching still runs when final normalization is off
    assert settings("raw", "--no-limiter", "--dont-normalize")["normalize"] is False
    if sf.check_format("MP3", "MPEG_LAYER_III"):
        folder = make_folder(tmp_path / "in", {"a.wav": audio.target})
        report = tmp_path / "codec.json"
        assert run(folder, audio.reference, tmp_path / "out", "--format", "mp3", "--report", report)[0] == 0
        # MP3 output has no selectable PCM bit depth
        assert json.loads(report.read_text(encoding="utf-8"))["settings"]["bit_depths"] == []


def test_references_are_analyzed_once_for_a_folder(audio, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    folder = make_folder(tmp_path / "mixes", {"a.wav": audio.target, "b.wav": audio.long_target})
    analyzed: list[str] = []
    real = cli.analyze

    def spy(source, *args, **kwargs):
        analyzed.append(str(source))
        return real(source, *args, **kwargs)

    monkeypatch.setattr(cli, "analyze", spy)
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
    assert tracks[2]["error"]["code"] == matchering.Code.ERROR_TARGET_EQUALS_REFERENCE
    assert tracks[1]["error"]["code"] == matchering.Code.ERROR_TARGET_LOADING
    assert "report" not in tracks[1] and "report" not in tracks[2]
    assert tracks[0]["report"]["target"]["integrated_lufs"] < 0

    previous = report.read_bytes()
    assert run(folder, audio.reference, masters, "--report", report)[0] == 2
    assert report.read_bytes() == previous
    second = tmp_path / "second.json"
    code, _ = run(folder, audio.reference, masters, "--report", second)
    tracks = json.loads(second.read_text(encoding="utf-8"))["tracks"]
    assert code == 1
    assert [track["status"] for track in tracks] == ["skipped", "error", "error"]
    assert tracks[0] == {
        "target": str(folder / "a.wav"),
        "outputs": [str(masters / "a.wav")],
        "status": "skipped",
        "warnings": [],
    }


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
    assert [row["error"]["code"] for row in rows] == [4107, 4107]


def test_batch_without_report_does_not_collect_eq_arrays(
    audio, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = make_folder(tmp_path / "in", {"song.wav": audio.target})

    def fail(*args):
        raise AssertionError("Unexpected report conversion")

    monkeypatch.setattr(cli, "final_report", fail)
    assert run(folder, audio.reference, tmp_path / "out")[0] == 0


def test_sample_rate_and_dither_flags_are_parsed() -> None:
    parser = cli.build_parser()
    plain = parser.parse_args(["a.wav", "b.wav", "c.wav"])
    assert plain.sample_rate is None and plain.dither is False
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
    monkeypatch.setattr(cli, "probe_sample_rate", lambda path: pytest.fail(f"probed {path}"))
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
    real = cli.analyze

    def spy(source, config, *args, **kwargs):
        analyzed.append(config.internal_sample_rate)
        return real(source, config, *args, **kwargs)

    monkeypatch.setattr(cli, "analyze", spy)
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
    assert run(folder, audio.reference, tmp_path / "masters", "--sample-rate", "auto")[0] == 0
    monkeypatch.setattr(cli, "probe_sample_rate", lambda path: pytest.fail(f"looked at {path}"))
    monkeypatch.setattr(cli, "analyze", lambda *args, **kwargs: pytest.fail("nothing to master, still analyzed"))
    assert run(folder, audio.reference, tmp_path / "masters", "--sample-rate", "auto")[0] == 0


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


def test_a_profile_of_another_rate_gets_a_hint(audio, tmp_path: Path) -> None:
    low, high = tmp_path / "low.mgprofile", tmp_path / "high.mgprofile"
    for path, rate in ((low, "48000"), (high, "96000")):
        assert run("profile", audio.reference, "-o", path, "--sample-rate", rate, "-q")[0] == 0
    assert run(audio.target, high, tmp_path / "a.wav", "-q") == (
        1,
        "error 4108: The REFERENCE profile uses a different sample rate or FFT size: "
        f"{high}\n"
        f"Profile {high} uses 96000 Hz and an FFT size of 8192. Use --sample-rate 96000 or recreate the profile "
        "from the original audio with matchering profile ... --sample-rate 44100\n",
    )
    assert run(audio.target, low, tmp_path / "b.wav", "--sample-rate", "96000", "-q") == (
        1,
        "error 4108: The REFERENCE profile uses a different sample rate or FFT size: "
        f"{low}\n"
        f"Profile {low} uses 48000 Hz and an FFT size of 4096. Use --sample-rate 48000 or recreate the profile "
        "from the original audio with matchering profile ... --sample-rate 96000\n",
    )
    assert not (tmp_path / "a.wav").exists() and not (tmp_path / "b.wav").exists()


@pytest.mark.parametrize(
    ("rate", "size", "extension"), [(22050, 4096, "wav"), (96000, 4096, "wav"), (96000, 8192, "mp3")]
)
def test_profile_hint_only_suggests_usable_rates(audio, tmp_path: Path, rate: int, size: int, extension: str) -> None:
    if extension == "mp3" and not sf.check_format("MP3", "MPEG_LAYER_III"):
        pytest.skip("this libsndfile cannot write MP3")
    profile = tmp_path / "custom.mgprofile"
    matchering.analyze(audio.reference, matchering.Config(rate, fft_size=size)).save(profile)
    status, message = run(audio.target, profile, tmp_path / f"master.{extension}", "-q")
    assert status == 1 and "4108" in message
    assert f"--sample-rate {rate}" not in message
    assert "matchering profile ... --sample-rate 44100" in message


def test_a_profile_with_a_different_fft_size_must_be_recreated(audio, tmp_path: Path) -> None:
    odd = tmp_path / "odd.mgprofile"
    matchering.analyze(str(audio.reference), matchering.Config(fft_size=2048)).save(odd)
    good = tmp_path / "good.mgprofile"
    matchering.analyze(str(audio.other_reference)).save(good)
    assert run(audio.target, good, tmp_path / "a.wav", "--reference", odd, "-q") == (
        1,
        "error 4108: The REFERENCE profile uses a different sample rate or FFT size: "
        f"{good}, {odd}\n"
        f"Profile {odd} uses 44100 Hz and an FFT size of 2048. "
        "Recreate the profile from the original audio with matchering profile ... --sample-rate 44100\n",
    )
    assert not (tmp_path / "a.wav").exists()


def test_a_rate_change_is_not_suggested_when_another_profile_matches(audio, tmp_path: Path) -> None:
    good = tmp_path / "good.mgprofile"
    matchering.analyze(str(audio.other_reference)).save(good)
    other = tmp_path / "other.mgprofile"
    matchering.analyze(str(audio.reference), matchering.Config(internal_sample_rate=48000, fft_size="auto")).save(other)
    # Moving to 48000 Hz would fit the second profile and break the first one
    assert run(audio.target, good, tmp_path / "a.wav", "--reference", other, "-q") == (
        1,
        "error 4108: The REFERENCE profile uses a different sample rate or FFT size: "
        f"{good}, {other}\n"
        f"Profile {other} uses 48000 Hz and an FFT size of 4096. "
        "Recreate the profile from the original audio with matchering profile ... --sample-rate 44100\n",
    )
    assert not (tmp_path / "a.wav").exists()


def test_a_profile_can_be_made_for_another_sample_rate(audio, tmp_path: Path) -> None:
    profile = tmp_path / "high.mgprofile"
    assert run("profile", audio.reference, "-o", profile, "--sample-rate", "96000")[0] == 0
    loaded = matchering.Profile.load(profile)
    assert (loaded.internal_sample_rate, loaded.fft_size) == (96000, 8192)
    result, expected = tmp_path / "master.wav", tmp_path / "library.wav"
    assert run(audio.target, profile, result, "--sample-rate", "96000")[0] == 0
    settings = matchering.Config(internal_sample_rate=96000, fft_size="auto")
    matchering.process(str(audio.target), str(audio.reference), [matchering.pcm16(str(expected))], settings)
    assert result.read_bytes() == expected.read_bytes()
    for value in ("auto", "4410"):
        with pytest.raises(SystemExit) as stopped:
            cli.main(["profile", str(audio.reference), "-o", str(tmp_path / "x.mgprofile"), "--sample-rate", value])
        assert stopped.value.code == 2
    assert not (tmp_path / "x.mgprofile").exists()


def test_dither_flag_reaches_the_results(audio, tmp_path: Path) -> None:
    plain, dithered, expected = tmp_path / "plain.wav", tmp_path / "dithered.wav", tmp_path / "library.wav"
    assert run(audio.target, audio.reference, plain)[0] == 0
    assert run(audio.target, audio.reference, tmp_path / "off.wav", "--no-dither")[0] == 0
    assert run(audio.target, audio.reference, dithered, "--dither")[0] == 0
    matchering.process(str(audio.target), str(audio.reference), [matchering.pcm16(str(expected), dither=True)])
    assert dithered.read_bytes() == expected.read_bytes()
    # Dither is off by default
    assert plain.read_bytes() == (tmp_path / "off.wav").read_bytes() != dithered.read_bytes()


def test_dither_in_a_folder(audio, tmp_path: Path) -> None:
    folder = make_folder(tmp_path / "mixes", {"a.wav": audio.target})
    masters, report = tmp_path / "masters", tmp_path / "report.json"
    options = ["--format", "flac", "-b", "24", "--dither", "--report", report]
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
    assert run(audio.target, audio.reference, tmp_path / "b.wav", "--preview", "--dither")[0] == 0
    assert (tmp_path / "a.preview.wav").read_bytes() == (tmp_path / "b.preview.wav").read_bytes()
    assert (tmp_path / "a.wav").read_bytes() != (tmp_path / "b.wav").read_bytes()


def test_cli_explains_when_dither_is_skipped(audio, tmp_path: Path) -> None:
    code, out = run(audio.target, audio.reference, tmp_path / "float.wav", "--dither", "-b", "32")
    assert code == 0 and cli.DITHER_NOTE in out
    code, out = run(audio.target, audio.reference, tmp_path / "plain.wav", "--dither")
    assert code == 0 and cli.DITHER_NOTE not in out
    if sf.check_format("MP3", "MPEG_LAYER_III"):
        report = tmp_path / "report.json"
        assert run(audio.target, audio.reference, tmp_path / "master.mp3", "--dither", "--report", report)[0] == 0
        document = json.loads(report.read_bytes())
        assert document["settings"]["dither"] is True
        # The report says what really happened to the file
        assert document["tracks"][0]["report"]["results"][0]["dither"] is False


def test_a_failed_reference_analysis_is_not_repeated(audio, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    folder = make_folder(tmp_path / "mixes", {"a.wav": audio.target, "b.wav": audio.long_target})
    bad = tmp_path / "bad.wav"
    bad.write_bytes(b"not audio")
    attempts: list[str] = []
    real = cli.analyze

    def spy(source, *args, **kwargs):
        attempts.append(str(source))
        return real(source, *args, **kwargs)

    monkeypatch.setattr(cli, "analyze", spy)
    report = tmp_path / "report.json"
    code, out = run(folder, bad, tmp_path / "masters", "--report", report)
    assert code == 1 and attempts == [str(bad)]
    assert out.count("error 4101") == 1
    assert [track["error"]["code"] for track in json.loads(report.read_bytes())["tracks"]] == [4101, 4101]


def test_the_probe_decodes_one_frame_through_a_pipe(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    commands: list[list[str]] = []
    buffer = io.BytesIO()
    sf.write(buffer, np.zeros((441, 2)), 88200, format="WAV", subtype="PCM_16")

    class Decoded:
        stdout = buffer.getvalue()

    def fake(command, **kwargs):
        commands.append(command)
        return Decoded()

    monkeypatch.setattr(cli.subprocess, "run", fake)
    odd = tmp_path / "odd.m4a"
    odd.write_bytes(b"not audio")
    assert cli.probe_sample_rate(odd) == 88200
    assert commands == [["ffmpeg", "-nostdin", "-v", "error", "-i", str(odd), "-frames:a", "1", "-f", "wav", "pipe:1"]]
