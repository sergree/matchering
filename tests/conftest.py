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

import os
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import soundfile as sf

import matchering
import matchering.core

SAMPLE_RATE = 44100


@dataclass
class Audio:
    folder: Path
    target: Path
    reference: Path
    other_reference: Path
    target_flac: Path
    target_mp3: Path
    long_target: Path
    long_reference: Path
    short: Path
    tiny: Path
    mono_target: Path
    mono_reference: Path
    target_48k: Path
    reference_48k: Path
    quad: Path
    broken: Path


def make_track(
    seconds: float,
    fundamental: float,
    gain: float,
    seed: int,
    sample_rate: int = SAMPLE_RATE,
    channels: int = 2,
) -> np.ndarray:
    """Deterministic audio made of tones and noise, with a slow change of loudness."""
    rng = np.random.default_rng(seed)
    time = np.arange(round(seconds * sample_rate)) / sample_rate
    left = np.zeros(time.size)
    for multiple in (1, 2, 3, 5):
        left += 0.2 / multiple * np.sin(2 * np.pi * fundamental * multiple * time + rng.uniform(0, 2 * np.pi))
    left += 0.02 * rng.standard_normal(time.size)
    right = 0.7 * np.roll(left, 11) + 0.3 * np.roll(left, -17) + 0.02 * rng.standard_normal(time.size)
    track = np.column_stack((left, right))
    track *= (0.6 + 0.4 * np.sin(2 * np.pi * 0.3 * time + rng.uniform(0, 2 * np.pi)))[:, None]
    track = track / np.abs(track).max() * gain
    if channels == 1:
        track = track[:, :1]
    elif channels > 2:
        track = np.repeat(track, channels // 2, axis=1)
    return track.astype(np.float32)


@pytest.fixture(scope="session")
def audio(tmp_path_factory: pytest.TempPathFactory) -> Audio:
    folder = tmp_path_factory.mktemp("audio")

    def write(name: str, track: np.ndarray, sample_rate: int = SAMPLE_RATE, subtype: str = "FLOAT") -> Path:
        path = folder / name
        sf.write(path, track, sample_rate, subtype=subtype)
        return path

    target = make_track(3.0, 220.0, 0.3, 1)
    files = Audio(
        folder=folder,
        target=write("target.wav", target),
        reference=write("reference.wav", make_track(3.5, 330.0, 0.7, 2)),
        other_reference=write("other_reference.wav", make_track(3.0, 440.0, 0.5, 3)),
        target_flac=write("target.flac", target, subtype="PCM_24"),
        target_mp3=write("target.mp3", target, subtype="MPEG_LAYER_III"),
        long_target=write("long_target.wav", make_track(8.0, 196.0, 0.3, 4)),
        long_reference=write("long_reference.wav", make_track(8.0, 294.0, 0.7, 5)),
        short=write("short.wav", make_track(0.5, 220.0, 0.4, 6)),
        tiny=write("tiny.wav", make_track(0.05, 220.0, 0.4, 7)),
        mono_target=write("mono_target.wav", make_track(3.0, 220.0, 0.3, 8, channels=1)),
        mono_reference=write("mono_reference.wav", make_track(3.5, 330.0, 0.7, 9, channels=1)),
        target_48k=write("target_48k.wav", make_track(3.0, 220.0, 0.3, 10, sample_rate=48000), 48000),
        reference_48k=write("reference_48k.wav", make_track(3.5, 330.0, 0.7, 11, sample_rate=48000), 48000),
        quad=write("quad.wav", make_track(3.0, 220.0, 0.3, 12, channels=4)),
        broken=folder / "broken.wav",
    )
    files.broken.write_text("this is not audio")
    return files


@pytest.fixture(scope="session")
def track_at(tmp_path_factory: pytest.TempPathFactory) -> Callable[..., Path]:
    """A track of tones and noise at any sample rate, written once per set of arguments."""
    folder = tmp_path_factory.mktemp("rates")

    def make(name: str, rate: int, seconds: float, fundamental: float, gain: float, seed: int) -> Path:
        path = folder / f"{name}_{rate}_{seconds}_{fundamental}_{gain}_{seed}.wav"
        if not path.exists():
            sf.write(path, make_track(seconds, fundamental, gain, seed, sample_rate=rate), rate, subtype="FLOAT")
        return path

    return make


class Studio:
    """The results of process() calls in a test folder, kept as float64 arrays."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.arrays: list[tuple[str, np.ndarray]] = []

    def master(
        self, target: Path, reference: Any, file: str, config: matchering.Config | None = None, **weights: Any
    ) -> Path:
        matchering.process(str(target), reference, [matchering.pcm16(str(self.folder / file))], config, **weights)
        return self.folder / file

    def of(self, file: str) -> np.ndarray:
        # The latest call wins when a test writes the same file name twice
        return next(array for name, array in reversed(self.arrays) if name == file)

    def assert_same(self, left: str, right: str) -> None:
        assert np.array_equal(self.of(left), self.of(right))
        assert (self.folder / left).read_bytes() == (self.folder / right).read_bytes()


@pytest.fixture
def studio(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Studio:
    # PCM_16 and FLOAT files round the samples, so the arrays are compared before they are written
    place = Studio(tmp_path)
    save = matchering.core.save

    def spy(
        file: Any, result: np.ndarray, sample_rate: int, subtype: str, name: str = "result", dither: bool = False
    ) -> None:
        place.arrays.append((os.path.basename(os.fspath(file)), np.array(result, copy=True)))
        save(file, result, sample_rate, subtype, name, dither=dither)

    monkeypatch.setattr(matchering.core, "save", spy)
    return place


@dataclass
class Log:
    info: list[str] = field(default_factory=list)
    warning: list[str] = field(default_factory=list)
    debug: list[object] = field(default_factory=list)

    def debug_text(self) -> str:
        return "\n".join(str(item) for item in self.debug)


@pytest.fixture
def log() -> Iterator[Log]:
    captured = Log()
    matchering.log(
        info_handler=captured.info.append,
        warning_handler=captured.warning.append,
        debug_handler=captured.debug.append,
        show_codes=True,
    )
    yield captured
    matchering.log()
