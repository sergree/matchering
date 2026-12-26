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

from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest
import soundfile as sf

import matchering
from matchering import Config
from matchering.log import Code
from matchering.stage_helpers.match_frequencies import WIDENING_AFTER_DB, WIDENING_BEFORE_DB

RATE = 44100
TEXT = (
    f"{Code.WARNING_STEREO_WIDENING.value}: Stereo widening may amplify background noise. "
    "If you hear unwanted noise, try lowering EQ strength"
)


def stereo(mid: np.ndarray, side: np.ndarray) -> np.ndarray:
    return np.column_stack((mid + side, mid - side))


def quieter(array: np.ndarray, ratio_db: float) -> np.ndarray:
    return array * 10 ** (ratio_db / 20)


@pytest.fixture
def signals(tmp_path) -> Any:
    """A wide reference and targets of any stereo width, written as files."""
    folder = tmp_path

    def noise(seed: int, seconds: float = 6) -> np.ndarray:
        return np.random.default_rng(seed).standard_normal(round(RATE * seconds)) * 0.2

    def write(name: str, data: np.ndarray) -> str:
        sf.write(folder / name, data, RATE, subtype="FLOAT")
        return str(folder / name)

    def target(ratio_db: float | None, seed: int = 5) -> str:
        # None is a mono target, its side is exactly zero
        side = np.zeros(44100 * 6) if ratio_db is None else quieter(noise(seed + 10), ratio_db)
        return write("target.wav", stereo(noise(seed), side))

    return SimpleNamespace(
        noise=noise,
        write=write,
        folder=folder,
        target=target,
        wide=write("wide.wav", stereo(noise(1), noise(2))),
        # A reference above full scale is not normalized first, so its width reaches the master untouched
        reference=lambda ratio_db: write("reference.wav", stereo(noise(3) * 4, quieter(noise(4), ratio_db) * 4)),
    )


def warnings_of(
    signals, log, target: str, reference: str, config: Config | None = None, both_depths: bool = False
) -> list[str]:
    log.warning.clear()
    outputs = [matchering.pcm16(signals.folder / "16.wav")]
    if both_depths:
        outputs.append(matchering.pcm24(signals.folder / "24.wav"))
    matchering.process(target, reference, outputs, config)
    return [line for line in log.warning if line.startswith(f"{Code.WARNING_STEREO_WIDENING.value}:")]


def test_the_thresholds_are_the_agreed_ones() -> None:
    assert (WIDENING_BEFORE_DB, WIDENING_AFTER_DB) == (-60.0, -30.0)


@pytest.mark.parametrize("ratio_db", [-80.0, -70.0, -61.0])
def test_a_nearly_mono_target_widened_by_the_eq_warns_once(log, signals, ratio_db: float) -> None:
    found = warnings_of(signals, log, signals.target(ratio_db), signals.wide)
    assert found == [TEXT]


def test_the_warning_comes_once_for_a_track_even_with_two_bit_depths(log, signals) -> None:
    assert warnings_of(signals, log, signals.target(-80.0), signals.wide, both_depths=True) == [TEXT]


@pytest.mark.parametrize("ratio_db", [0.0, -40.0, -59.0])
def test_a_target_with_stereo_of_its_own_does_not_warn(log, signals, ratio_db: float) -> None:
    # Only a side below -60 dB counts as nearly mono
    assert warnings_of(signals, log, signals.target(ratio_db), signals.wide) == []


def test_a_mono_target_never_warns(log, signals) -> None:
    # Its side is exactly zero and stays zero
    assert warnings_of(signals, log, signals.target(None), signals.wide) == []


@pytest.mark.parametrize(
    ("reference_db", "warns"),
    [(-20.0, True), (-26.0, True), (-34.0, False), (-40.0, False)],
)
def test_the_warning_needs_a_result_wider_than_the_second_threshold(
    log, signals, reference_db: float, warns: bool
) -> None:
    found = warnings_of(signals, log, signals.target(-80.0), signals.reference(reference_db))
    assert bool(found) is warns


def test_no_warning_without_the_eq(log, signals) -> None:
    assert warnings_of(signals, log, signals.target(-80.0), signals.wide, Config(eq_strength=0.0)) == []


def test_the_whole_track_is_compared_not_its_loudest_pieces(log, signals) -> None:
    # A loud first half that is nearly mono and a quiet second half in wide stereo
    half = 44100 * 3
    mid = np.concatenate((signals.noise(20, 3), signals.noise(21, 3)))
    side = np.concatenate((quieter(signals.noise(22, 3), -100.0), signals.noise(23, 3)))
    mid[half:] *= 0.01
    side[half:] *= 0.01
    target = signals.write("two-parts.wav", stereo(mid, side))
    # The loudest pieces are nearly mono, the whole track is wide: nothing is widened much
    for strength in (0.01, 1.0):
        assert warnings_of(signals, log, target, signals.wide, Config(eq_strength=strength)) == []


def test_a_target_that_is_only_narrowed_never_warns(log, signals) -> None:
    # The EQ narrows a wide target to a narrow reference: the side loses, nothing is widened
    for target_db in (0.0, -10.0):
        assert warnings_of(signals, log, signals.target(target_db), signals.reference(-40.0)) == []


def test_the_boost_of_a_nearly_mono_side_has_a_ceiling(log, signals) -> None:
    # The side spectrum of such a target lies under min_value, so the EQ cannot lift it all the way.
    # A quiet reference of -20 dB leaves the master at about -31 dB: no warning although the reference is wide
    quiet = signals.write("quiet.wav", stereo(signals.noise(3), quieter(signals.noise(4), -20.0)))
    assert warnings_of(signals, log, signals.target(-80.0), quiet) == []
