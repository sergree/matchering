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

import re
from pathlib import Path
from typing import Literal

import numpy as np
import pytest
import soundfile as sf

import matchering
from matchering import Config, Profile, Result, analyze
from matchering.defaults import FFT_SIZE_BY_RATE
from matchering.log import ModuleError

RATES = sorted(FFT_SIZE_BY_RATE)
CEILING = Config().threshold * 2**15
BASS = np.geomspace(20.0, 200.0, 241)


def at(rate: int, fft_size: int | Literal["auto"] = "auto") -> Config:
    return Config(internal_sample_rate=rate, fft_size=fft_size)


def bass_curve(target: Path, reference: Path, out: Path, config: Config) -> np.ndarray:
    """The mid EQ curve in dB on a logarithmic grid from 20 to 200 Hz."""
    report = matchering.process(str(target), str(reference), [Result(str(out), "FLOAT")], config)
    return np.interp(np.log10(BASS), np.log10(report.eq.frequencies_hz[1:]), report.eq.mid_db[1:])


@pytest.mark.parametrize("rate", RATES)
def test_a_master_keeps_the_rate_and_the_length_of_its_target(track_at, log, tmp_path, rate: int) -> None:
    # Short tracks keep the test fast while covering many analysis windows
    seconds = 1.5 if rate >= 176400 else 2.0
    target = track_at("target", rate, seconds, 220.0, 0.3, 1)
    reference = track_at("loud", rate, seconds + 0.5, 330.0, 1.0, 2)
    result, plain = tmp_path / "master.wav", tmp_path / "plain.wav"
    outputs = [matchering.pcm16(result), matchering.pcm16(plain, dither=False)]
    matchering.process(target, reference, outputs, at(rate))
    data, sample_rate = sf.read(result, always_2d=True)
    assert (sample_rate, len(data)) == (rate, sf.info(target).frames)
    # Dither runs after the limiter and can move a peak one step above its ceiling
    assert CEILING - 1 <= np.abs(sf.read(plain)[0]).max() * 2**15 <= CEILING
    assert CEILING - 1 <= np.abs(data).max() * 2**15 <= CEILING + 1
    # The level corrections converge at every rate
    coefficients = re.findall(r"The RMS coefficient is: (-?[\d.]+) dB", log.debug_text())
    assert abs(float(coefficients[-1])) < 0.01


def test_auto_fft_size_gives_96_khz_the_analysis_window_of_48_khz(track_at, tmp_path) -> None:
    # Matching 85 ms windows should give similar bass EQ at both rates
    target = track_at("target", 96000, 3.0, 220.0, 0.3, 1)
    reference = track_at("reference", 96000, 3.5, 330.0, 0.7, 11)
    assert sf.info(target).frames == 3 * 96000
    wide = bass_curve(target, reference, tmp_path / "wide.wav", at(96000))
    at_48 = bass_curve(target, reference, tmp_path / "48.wav", at(48000))
    # A 4096-sample window at 96 kHz halves the frequency resolution
    short = bass_curve(target, reference, tmp_path / "short.wav", at(96000, 4096))
    assert np.sqrt(np.mean((wide - at_48) ** 2)) < 0.1
    assert np.sqrt(np.mean((wide - short) ** 2)) > 3.0


@pytest.mark.parametrize("rate", (48000, 96000))
def test_previews_and_pieces_are_sized_in_seconds_at_other_rates(track_at, log, tmp_path, rate: int) -> None:
    config = at(rate)
    assert (config.preview_size, config.preview_analysis_step, config.max_piece_size) == (
        30 * rate,
        5 * rate,
        15 * rate,
    )
    # Config converts preview durations to sample counts at construction
    target = track_at("long", rate, 36.0, 196.0, 0.3, 5)
    reference = track_at("reference", 48000, 3.5, 330.0, 0.5, 4)
    result, preview = tmp_path / "master.wav", tmp_path / "preview.wav"
    report = matchering.process(
        str(target),
        str(reference),
        [matchering.pcm16(str(result))],
        config,
        preview_result=matchering.pcm16(str(preview)),
        measure_loudness=True,
    )
    assert (sf.info(result).frames, sf.info(preview).frames) == (36 * rate, 30 * rate)
    assert report.target is not None and report.target.integrated_lufs is not None
    assert report.results[0].loudness is not None and report.results[0].loudness.true_peak_db is not None
    text = log.debug_text()
    assert f"The maximum size of the analyzed piece: {15 * rate} samples or 15.00 seconds" in text
    assert f"One piece of the TARGET has a length of {12 * rate} samples or 12.00 seconds" in text


def test_a_profile_for_96_khz_equals_the_reference_itself(track_at, tmp_path) -> None:
    target = track_at("target", 96000, 3.0, 220.0, 0.3, 1)
    reference = track_at("reference", 96000, 3.5, 330.0, 0.7, 11)
    profile = analyze(reference, at(96000))
    assert (profile.internal_sample_rate, profile.fft_size) == (96000, 8192)
    saved = tmp_path / "mix.mgprofile"
    profile.save(saved)
    direct, by_profile = tmp_path / "direct.wav", tmp_path / "by_profile.wav"
    matchering.process(str(target), str(reference), [matchering.pcm16(str(direct))], at(96000))
    matchering.process(str(target), Profile.load(saved), [matchering.pcm16(str(by_profile))], at(96000))
    assert by_profile.read_bytes() == direct.read_bytes()
    # A profile belongs to the rate and the FFT size it was made with
    for other in (Config(internal_sample_rate=96000), at(48000), at(44100)):
        with pytest.raises(ModuleError, match="4108"):
            matchering.process(str(target), saved, [matchering.pcm16(str(tmp_path / "wrong.wav"))], other)


@pytest.mark.parametrize(("target_rate", "reference_rate"), [(96000, 44100), (44100, 96000)])
def test_a_mixed_pair_takes_the_rate_of_the_target(
    track_at, log, tmp_path, target_rate: int, reference_rate: int
) -> None:
    # Generate each signal at its native rate
    target = track_at("target", target_rate, 3.0, 220.0, 0.3, 1)
    reference = track_at("reference", reference_rate, 3.5, 330.0, 0.7, 2)
    result = tmp_path / "master.wav"
    matchering.process(str(target), str(reference), [matchering.pcm16(str(result))], at(target_rate))
    data, sample_rate = sf.read(result, always_2d=True)
    assert (sample_rate, len(data)) == (target_rate, sf.info(target).frames)
    assert "2202: The REFERENCE audio was resampled" in log.info
    assert not any("resampled" in str(item) for item in log.warning)
