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
import logging
import re
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

import numpy as np
import pytest
import soundfile as sf

import matchering
from matchering import cli
from matchering._cli import FFMPEG_HINT, console
from matchering.log.handlers import debug as library_debug
from matchering.log.handlers import info as library_info
from matchering.log.handlers import warning as library_warning

from .helpers import ANSI, make_folder, run, run_raw

COLOR = re.compile(r"\x1b\[(?:[0-9;]*;)?(?:3[0-8]|9[0-7]|38;5;\d+|38;2;[\d;]+)m")
STAGE_LINES = [
    "Loading and analysis",
    "Matching levels",
    "Matching frequencies",
    "Correcting levels",
    "Final processing and saving",
    "Exporting various audio formats",
]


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
        FFMPEG_HINT,
    ]


@pytest.mark.ffmpeg
@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg is not installed")
def test_no_install_hint_when_ffmpeg_cannot_decode_the_file(audio, tmp_path: Path) -> None:
    code, out = run(audio.broken, audio.reference, tmp_path / "a.wav")
    assert code == 1
    assert FFMPEG_HINT not in out


def test_log_includes_debug_messages_and_survives_a_rejected_run(audio, tmp_path: Path, log) -> None:
    result = tmp_path / "master.wav"
    path = tmp_path / "run.log"
    args = (audio.target, audio.reference, result, "-q", "--sample-rate", "32000", "--log", path)
    assert run(*args)[0] == 0
    lines = path.read_text(encoding="utf-8").splitlines()
    stamp = r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d,\d{3}:"
    assert re.fullmatch(stamp + r" {3}DEBUG: matchering " + re.escape(matchering.__version__), lines[0])
    assert any(re.fullmatch(stamp + r" {4}INFO: Matching levels", line) for line in lines)
    assert any(":   DEBUG: Loading the TARGET file: " in line for line in lines)
    assert sum("has not been tested properly" in line for line in lines) == 1
    before = path.read_bytes()
    assert run(*args)[0] == 2
    assert path.read_bytes() == before
    assert not log.debug


def test_log_file_also_gets_errors(audio, tmp_path: Path) -> None:
    log = tmp_path / "run.log"
    code, _ = run(audio.broken, audio.reference, tmp_path / "a.wav", "-q", "--log", log)
    assert code == 1
    last = log.read_text(encoding="utf-8").splitlines()[-1]
    assert last.endswith(f":   ERROR: error 4001: Audio stream error in the TARGET file: {audio.broken}")


def test_parallel_commands_keep_separate_logs(audio, tmp_path: Path, log, monkeypatch: pytest.MonkeyPatch) -> None:
    process = cli.process
    both_running = Barrier(2, timeout=10)

    def synchronized(*, target: Path, **kwargs):
        # Both commands must have installed their handlers before either logs or exits
        both_running.wait()
        library_debug(f"processing {target.name}")
        both_running.wait()
        return process(target=target, **kwargs)

    def master(target: Path) -> str:
        path = tmp_path / f"{target.stem}.log"
        code, out = run(target, audio.reference, tmp_path / target.name, "--log", path)
        assert code == 0, out
        return path.read_text(encoding="utf-8")

    monkeypatch.setattr(cli, "process", synchronized)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first, second = pool.map(master, [audio.target, audio.other_reference])
        pool.submit(library_debug, "after both commands").result()

    for own, other, target in [(first, second, audio.target), (second, first, audio.other_reference)]:
        assert f"processing {target.name}" in own
        assert f"processing {target.name}" not in other
    assert log.debug == ["after both commands"]


@pytest.mark.parametrize("command", ["master", "profile", "error", "interrupted"])
def test_cli_restores_the_callers_logging(
    audio, tmp_path: Path, log, command: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    def interrupt(*args, **kwargs):
        raise KeyboardInterrupt

    if command == "profile":
        args = ["profile", audio.reference, "-o", tmp_path / "test.mgprofile"]
    else:
        args = [audio.broken if command == "error" else audio.target, audio.reference, tmp_path / "a.wav"]
    if command == "interrupted":
        monkeypatch.setattr(cli, "process", interrupt)

    logger = logging.getLogger("matchering.cli")
    original = logger.level, logger.propagate
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    logger.addHandler(handler)
    try:
        code, _ = run(*args, "--log", tmp_path / "run.log")
        assert code == {"error": 1, "interrupted": 130}.get(command, 0)
        library_info(matchering.Code.INFO_LOADING)
        library_warning(matchering.Code.WARNING_TARGET_IS_CLIPPING)
        assert log.info == ["2003: Loading and analysis"]
        assert len(log.warning) == 1
        assert (logger.level, logger.propagate) == original
        logger.error("after the run")
        assert stream.getvalue() == "after the run\n"
    finally:
        logger.removeHandler(handler)
        handler.close()
        logger.setLevel(original[0])
        logger.propagate = original[1]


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


def test_live_progress_leaves_the_callers_streams_alone(live_terminal: None) -> None:
    args = argparse.Namespace(quiet=False, verbose=False, no_color=False, preview=False)
    ui = cli.Interface(args, io.StringIO(), live=True)
    stdout, stderr = sys.stdout, sys.stderr
    try:
        with pytest.raises(RuntimeError, match="interrupted"), ui.capture():
            ui.begin(cli.Track(Path("a.wav"), ()), 1, 1)
            assert sys.stdout is stdout and sys.stderr is stderr
            raise RuntimeError("interrupted")
        assert not ui.running
    finally:
        ui.stop()


def test_progress_counts_completed_stages(live_terminal: None) -> None:
    for preview, total in ((True, 7), (False, 6)):
        args = argparse.Namespace(quiet=False, verbose=False, no_color=False, preview=preview)
        ui = cli.Interface(args, io.StringIO(), live=True)
        progress = ui.progress
        assert progress is not None
        ui.begin(cli.Track(Path("a.wav"), ()), 2, 3)
        task = progress.tasks[0]
        assert (task.fields["track"], task.fields["stage"], task.completed, task.total) == ("Track 2/3", "", 0, total)
        statuses = [
            f"{code}: {text}" for code, text in zip(console.STAGES, [*STAGE_LINES, "Making previews"], strict=True)
        ]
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
    assert console.STAGES == (2003, 2004, 2005, 2006, 2007, 2008, 2009)
    assert console.split_code("2004: Matching levels") == (2004, "Matching levels")
    assert console.split_code("no code here: at all") == (0, "no code here: at all")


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


def test_an_unwritable_log_does_not_raise_a_traceback(audio, tmp_path: Path) -> None:
    result = tmp_path / "master.wav"
    code, out = run(audio.target, audio.reference, result, "--log", tmp_path / "missing" / "run.log")
    assert code == 2 and "run.log" in out and "Traceback" not in out
    assert not result.exists()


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

    monkeypatch.setattr(console, "duration", broken_info)
    code, _ = run(mixes, audio.reference, masters, *(["-q"] if quiet else []))
    assert code == 0
    assert sorted(p.name for p in masters.iterdir()) == ["a.wav", "b.wav"]


def test_verbose_includes_library_tracebacks(audio, tmp_path: Path) -> None:
    code, out = run(audio.broken, audio.reference, tmp_path / "master.wav", "-v")
    assert code == 1 and "Traceback" in out and "4001" in out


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
