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

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest
import soundfile as sf

import matchering
from matchering import Config
from matchering.log import Code, ModuleError
from matchering.stage_helpers.match_levels import get_lpis_and_match_rms
from matchering.stages import main

TARGET = f"{Code.ERROR_TARGET_HAS_NO_SIGNAL.value}: "
REFERENCE = f"{Code.ERROR_REFERENCE_HAS_NO_SIGNAL.value}: "
FLOAT = "FLOAT"


@pytest.fixture
def signals(tmp_path: Path) -> Any:
    """One-second tracks for testing silent, out-of-phase, and very quiet inputs."""
    rng = np.random.default_rng(42)
    sound = rng.normal(size=(44100, 2)) * 0.08
    tail = np.zeros_like(sound)
    tail[-256:] = sound[-256:]
    tracks = {
        "normal": rng.normal(size=(44100, 2)) * 0.12,
        "other": rng.normal(size=(44100, 2)) * 0.1,
        "silent": np.zeros_like(sound),
        # Audible, but the mono mix is zero
        "cancelling": np.column_stack((sound[:, 0], -sound[:, 0])),
        # Sound only in the last samples, outside every analysis window
        "tail": tail,
        "quiet": sound * 1e-12,
    }
    files = {}
    for name, data in tracks.items():
        files[name] = tmp_path / f"{name}.wav"
        sf.write(files[name], data, 44100, subtype=FLOAT)
    return SimpleNamespace(files=files, arrays=tracks)


def master(target: Any, reference: Any, result: Path, config: Config | None = None, subtype: str = "PCM_16") -> Path:
    matchering.process(str(target), reference, [matchering.Result(str(result), subtype)], config)
    return result


@pytest.mark.parametrize("name", ["silent", "cancelling"])
def test_target_without_a_mono_signal_is_reported(signals, tmp_path, name: str) -> None:
    result = tmp_path / "result.wav"
    with pytest.raises(ModuleError) as caught:
        master(signals.files[name], signals.files["normal"], result)
    assert str(caught.value).startswith(TARGET)
    assert not result.exists()

    with pytest.raises(ModuleError) as caught:
        main(signals.arrays[name], signals.arrays["normal"], Config())
    assert str(caught.value).startswith(TARGET)


@pytest.mark.parametrize("name", ["silent", "cancelling"])
def test_reference_without_a_mono_signal_is_reported(signals, tmp_path, name: str) -> None:
    normal, other, bad = (str(signals.files[key]) for key in ("normal", "other", name))
    result = tmp_path / "result.wav"
    for reference in (bad, [str(signals.files["normal"]), bad]):
        with pytest.raises(ModuleError) as caught:
            master(other, reference, result)
        assert str(caught.value).startswith(REFERENCE)
    assert not result.exists()

    # The levels of such a reference cannot be matched either
    with pytest.raises(ModuleError) as caught:
        master(normal, bad, result, Config(eq_strength=0.0))
    assert str(caught.value).startswith(REFERENCE)
    with pytest.raises(ModuleError) as caught:
        matchering.analyze(bad)
    assert str(caught.value).startswith(REFERENCE)
    with pytest.raises(ModuleError) as caught:
        main(signals.arrays["normal"], signals.arrays[name], Config())
    assert str(caught.value).startswith(REFERENCE)


def test_signal_outside_the_analysis_is_reported_when_the_eq_is_needed(signals, tmp_path) -> None:
    normal, tail = str(signals.files["normal"]), str(signals.files["tail"])
    profile = tmp_path / "tail.mgprofile"
    matchering.analyze(tail).save(profile)

    for target, reference, code in (
        (tail, normal, TARGET),
        (normal, tail, REFERENCE),
        (normal, str(profile), REFERENCE),
    ):
        result = tmp_path / "result.wav"
        with pytest.raises(ModuleError) as caught:
            master(target, reference, result)
        assert str(caught.value).startswith(code)
        assert not result.exists()

    # Without the EQ the levels of such a track are still matched
    for target, reference in ((tail, normal), (normal, tail)):
        result = master(target, reference, tmp_path / "levels.wav", Config(eq_strength=0.0), FLOAT)
        assert np.isfinite(sf.read(result)[0]).all()
        assert np.abs(sf.read(result)[0]).max() > 0


@pytest.mark.parametrize("strength", [0.7, 1.0])
def test_a_reference_can_supply_levels_without_an_eq_spectrum(signals, tmp_path, studio, strength: float) -> None:
    target, other, tail = (signals.files[key] for key in ("normal", "other", "tail"))
    references = [tail, other]
    config = Config(eq_strength=strength)
    levels, frequencies = [1, 0], [0, 1]
    studio.master(
        target,
        references,
        "split.wav",
        config,
        reference_weights_levels=levels,
        reference_weights_frequencies=frequencies,
    )
    profile = tmp_path / "split.mgprofile"
    matchering.analyze(references, config, levels, frequencies).save(profile)
    studio.master(target, profile, "profile.wav", config)
    studio.assert_same("split.wav", "profile.wav")

    # The first track changes the level only when given a nonzero level weight
    studio.master(target, other, "single.wav", config)
    assert not np.array_equal(studio.of("single.wav"), studio.of("split.wav"))
    studio.master(
        target, references, "unused.wav", config, reference_weights_levels=[0, 1], reference_weights_frequencies=[0, 1]
    )
    studio.assert_same("single.wav", "unused.wav")

    with pytest.raises(ModuleError, match=r"^4109: "):
        studio.master(target, references, "bad.wav", config, reference_weights_frequencies=[1, 0])


def test_very_quiet_tracks_keep_working(signals, tmp_path) -> None:
    normal, quiet = str(signals.files["normal"]), str(signals.files["quiet"])
    for target, reference in ((quiet, normal), (normal, quiet)):
        result = master(target, reference, tmp_path / "quiet.wav", None, FLOAT)
        data = sf.read(result)[0]
        assert np.isfinite(data).all()
        assert np.abs(data).max() > 0
    assert matchering.analyze(quiet).analyses[0].match_rms > 0


def test_empty_list_of_references_is_reported_in_stages(signals) -> None:
    with pytest.raises(ModuleError) as caught:
        main(signals.arrays["normal"], [], Config())
    assert str(caught.value).startswith(f"{Code.ERROR_REFERENCE_IS_MISSING.value}: ")


def test_loudest_pieces_of_silence_do_not_crash() -> None:
    indexes, match_rms = get_lpis_and_match_rms(np.zeros(4), 0.0)
    assert list(indexes[0]) == [0, 1, 2, 3]
    assert match_rms == 0


def test_repeated_pieces_survive_rounding_of_the_average() -> None:
    level = 0.25
    indexes, match_rms = get_lpis_and_match_rms(np.full(10, level), np.nextafter(level, np.inf))
    np.testing.assert_array_equal(indexes[0], np.arange(10))
    assert match_rms == level
