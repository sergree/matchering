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

from typing import Any

import numpy as np
import pytest
import soundfile as sf

import matchering
import matchering.stages
from matchering import Config
from matchering.preview_creator import create_preview

SAMPLE_RATE = 44100


def test_previews_of_a_short_track_are_the_whole_track(audio, tmp_path) -> None:
    result = tmp_path / "result.wav"
    target_preview = tmp_path / "target_preview.wav"
    result_preview = tmp_path / "result_preview.wav"
    matchering.process(
        str(audio.target),
        str(audio.reference),
        [matchering.pcm16(str(result))],
        preview_target=matchering.pcm16(target_preview, dither=False),
        preview_result=matchering.pcm16(str(result_preview)),
    )
    assert np.array_equal(sf.read(result_preview)[0], sf.read(result)[0])
    for path in (target_preview, result_preview):
        with sf.SoundFile(path) as preview:
            assert preview.comment == ""
    threshold = Config().threshold
    expected = tmp_path / "expected_target_preview.wav"
    sf.write(expected, np.clip(sf.read(audio.target)[0], -threshold, threshold), SAMPLE_RATE, subtype="PCM_16")
    assert np.array_equal(sf.read(target_preview)[0], sf.read(expected)[0])


@pytest.mark.parametrize("count", [1, 2, 3])
def test_preview_prefers_limited_then_plain_then_normalized(audio, tmp_path, count: int) -> None:
    # Request the least preferred master first
    results = [
        matchering.Result(tmp_path / "normalized.wav", "DOUBLE", use_limiter=False),
        matchering.Result(tmp_path / "plain.wav", "DOUBLE", use_limiter=False, normalize=False),
        matchering.Result(tmp_path / "limited.wav", "DOUBLE"),
    ][:count]
    preview = matchering.Result(tmp_path / "preview.wav", "DOUBLE")
    matchering.process(audio.target, audio.reference, results, preview_result=preview)
    actual = sf.read(preview.file)[0]
    np.testing.assert_array_equal(actual, sf.read(results[-1].file)[0])
    for result in results[:-1]:
        assert not np.array_equal(actual, sf.read(result.file)[0])


def test_plain_float_master_requires_a_preview_that_can_hold_its_peaks(audio, tmp_path) -> None:
    master = matchering.Result(tmp_path / "master.wav", "FLOAT", use_limiter=False, normalize=False)
    original = matchering.pcm16(tmp_path / "original.wav")
    preview = matchering.pcm24(tmp_path / "preview.wav")
    with pytest.raises(matchering.ModuleError, match=r"^4203: "):
        matchering.process(audio.target, audio.reference, [master], preview_target=original, preview_result=preview)
    assert not list(tmp_path.iterdir())


def test_pcm_preview_checks_the_faded_excerpt_at_full_scale(tmp_path) -> None:
    config = Config(preview_size=6, preview_analysis_step=6)
    width = config.preview_size
    master = np.zeros((2 * width, 2))
    master[:width] = 0.25
    master[0] = 1.5  # Faded out
    master[-1] = -1.5  # Outside the loudest window
    master[width // 2] = 1.0, -1.0
    preview = matchering.pcm16(tmp_path / "preview.wav", dither=False)
    create_preview(master, master, config, None, preview)
    samples, _ = sf.read(preview.file, dtype="int16")
    np.testing.assert_array_equal(samples[width // 2], [32767, -32768])

    master[width // 2, 1] = np.nextafter(-1.0, -np.inf)
    with pytest.raises(matchering.ModuleError, match=r"^4203: "):
        create_preview(master, master, config, None, preview)


def test_previews_are_cut_from_the_loudest_window_of_the_result(audio, tmp_path) -> None:
    settings = Config(preview_size=6, preview_analysis_step=1.5, threshold=0.8)
    time = np.arange(20 * SAMPLE_RATE) / SAMPLE_RATE
    track = 0.3 * np.sin(2 * np.pi * 220.0 * time)[:, None] * np.array([1.0, 0.8])
    track[10 * SAMPLE_RATE : 17 * SAMPLE_RATE] *= 3.0
    target = tmp_path / "target.wav"
    sf.write(target, track, SAMPLE_RATE)
    result_file = tmp_path / "result.wav"
    target_preview = tmp_path / "target_preview.wav"
    result_preview = tmp_path / "result_preview.wav"
    matchering.process(
        str(target),
        str(audio.reference),
        [matchering.pcm16(result_file, dither=False)],
        settings,
        matchering.pcm16(target_preview, dither=False),
        matchering.pcm16(result_preview, dither=False),
    )
    result = sf.read(result_file)[0]
    window, step, margin = settings.preview_size, settings.preview_analysis_step, settings.preview_fade_size
    starts = range(0, result.shape[0] - window + 1, step)
    loudest = max(starts, key=lambda start: np.mean(np.square(result[start : start + window])))
    middle = slice(margin, window - margin)
    assert np.array_equal(sf.read(result_preview)[0][middle], result[loudest + margin : loudest + window - margin])
    original = sf.read(target)[0]
    assert np.abs(original[loudest : loudest + window][middle]).max() > settings.threshold
    clipped = np.clip(original, -settings.threshold, settings.threshold)
    expected = tmp_path / "expected_target_preview.wav"
    sf.write(expected, clipped[loudest : loudest + window], SAMPLE_RATE, subtype="PCM_16")
    assert np.array_equal(sf.read(target_preview)[0][middle], sf.read(expected)[0][middle])


@pytest.mark.parametrize(("last_level", "tail", "expected"), [(0.75, 0, 2), (-0.5, 1, 1)])
def test_preview_uses_the_first_loudest_complete_window(tmp_path, last_level: float, tail: int, expected: int) -> None:
    config = Config(preview_size=6, preview_analysis_step=6)
    width = config.preview_size
    target = np.zeros((3 * width + tail, 2))
    master = np.zeros_like(target)
    master[width : 2 * width] = 0.5
    master[2 * width : 3 * width] = last_level
    master[3 * width :] = 1.0
    target[width : 2 * width] = 0.25
    target[2 * width :] = -0.25

    original = matchering.Result(tmp_path / "original.wav", "DOUBLE")
    result = matchering.Result(tmp_path / "master.wav", "DOUBLE")
    create_preview(target, master, config, original, result)

    middle = width // 2
    for source, preview in ((target, original), (master, result)):
        samples, _ = sf.read(preview.file)
        assert len(samples) == width
        np.testing.assert_array_equal(samples[middle], source[expected * width + middle])


PREVIEW_SETTINGS = [
    pytest.param(
        {"preview_size": 6, "preview_fade_size": 2, "preview_fade_coefficient": 8.0},
        264600,
        id="float-coefficient",
    ),
    pytest.param(
        {"preview_size": 6.5, "preview_analysis_step": 1.5, "preview_fade_size": 2.0, "preview_fade_coefficient": 8.0},
        286650,
        id="float-sizes",
    ),
]


@pytest.mark.parametrize(("settings", "preview_samples"), PREVIEW_SETTINGS)
def test_previews_with_fractional_settings_are_cut_and_faded(
    audio, tmp_path, settings: dict[str, Any], preview_samples: int
) -> None:
    target_preview = tmp_path / "target_preview.wav"
    result_preview = tmp_path / "result_preview.wav"
    matchering.process(
        str(audio.long_target),
        str(audio.long_reference),
        [matchering.pcm16(str(tmp_path / "result.wav"))],
        Config(**settings),
        matchering.pcm16(str(target_preview)),
        matchering.pcm16(str(result_preview)),
    )
    for preview in (target_preview, result_preview):
        data, sample_rate = sf.read(preview, always_2d=True)
        assert sample_rate == SAMPLE_RATE
        assert data.shape == (preview_samples, 2)
        assert np.abs(data[0]).max() < 1e-4
        assert np.abs(data[-1]).max() < 1e-4
        assert np.abs(data[data.shape[0] // 2]).max() > 0.01
