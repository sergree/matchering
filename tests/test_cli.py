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

    monkeypatch.setattr(cli, "length", broken_info)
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
