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

import numpy as np
import pytest
import soundfile as sf

import matchering
from matchering import cli

from .helpers import run


def test_overflow_in_a_profile_preserves_the_previous_master(audio, tmp_path: Path) -> None:
    profile = tmp_path / "broken.mgprofile"
    matchering.analyze(audio.reference).save(profile)
    data = json.loads(profile.read_text(encoding="utf-8"))
    data["references"][0]["match_rms"] = 1e100
    profile.write_text(json.dumps(data), encoding="utf-8")
    master = tmp_path / "master.wav"
    master.write_bytes(b"previous")

    code, text = run(audio.target, profile, master, "--force")

    assert code == 1 and "error 4107:" in text
    assert master.read_bytes() == b"previous"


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
