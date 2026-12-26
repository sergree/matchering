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

import dataclasses
import math
from typing import Any

import numpy as np
import pytest
import soundfile as sf
from scipy import interpolate, signal

import matchering
import matchering.stages
from matchering import Config, ConfigError, Profile
from matchering.dsp import ms_to_lr
from matchering.log import Code
from matchering.stage_helpers import ReferenceAnalysis, analyze_levels, match_frequencies, normalize_reference

STRENGTHS = [0.0, 0.25, 0.5, 0.75, 1.0]


def test_block_convolution_preserves_alignment_and_both_channels() -> None:
    rng = np.random.default_rng(42)
    mid, side = rng.normal(size=(2, 200_013))
    mid_fir, side_fir = rng.normal(scale=0.01, size=(2, 4096))
    expected_mid = signal.fftconvolve(mid, mid_fir, "same")
    expected_side = signal.fftconvolve(side, side_fir, "same")

    stereo, filtered_mid = match_frequencies.convolve(mid, mid_fir, side, side_fir)
    np.testing.assert_allclose(filtered_mid, expected_mid, rtol=0, atol=1e-13)
    np.testing.assert_allclose(stereo, ms_to_lr(expected_mid, expected_side), rtol=0, atol=1e-13)


def test_full_strength_is_the_default(audio, studio) -> None:
    for name, config in (
        ("default", Config()),
        ("explicit", Config(eq_strength=1.0)),
        ("integer", Config(eq_strength=1)),
    ):
        studio.master(audio.target, audio.reference, f"{name}.wav", config)
    studio.assert_same("default.wav", "explicit.wav")
    studio.assert_same("default.wav", "integer.wav")


@pytest.mark.parametrize("strength", [-0.5, 1.5, math.nan, -math.inf, math.inf])
def test_strength_outside_zero_to_one_is_rejected(strength: float) -> None:
    with pytest.raises(ConfigError, match='"eq_strength" must be between 0 and 1'):
        Config(eq_strength=strength)


@pytest.mark.parametrize("strength", [0, 0.25, 0.5, 1])
def test_strength_inside_zero_to_one_is_kept(strength: float) -> None:
    assert Config(eq_strength=strength).eq_strength == strength


def test_zero_strength_skips_the_eq(audio, studio, log, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []

    def counted(name: str, original: Any) -> Any:
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            calls.append(name)
            return original(*args, **kwargs)

        return wrapper

    profile = matchering.analyze([audio.reference, audio.other_reference])
    monkeypatch.setattr(match_frequencies, "average_fft", counted("fft", match_frequencies.average_fft))
    monkeypatch.setattr(match_frequencies, "fir_from_spectrum", counted("fir", match_frequencies.fir_from_spectrum))
    monkeypatch.setattr(matchering.stages, "convolve", counted("convolve", matchering.stages.convolve))

    studio.master(audio.target, profile, "none.wav", Config(eq_strength=0.0))
    assert calls == []
    assert f"{Code.INFO_MATCHING_FREQS.value}: Matching frequencies" not in log.info

    studio.master(audio.target, profile, "full.wav", Config())
    # One spectrum per channel, one filter per channel and active reference
    assert calls.count("fft") == 2
    assert calls.count("fir") == 4
    assert calls.count("convolve") == 1
    assert f"{Code.INFO_MATCHING_FREQS.value}: Matching frequencies" in log.info


def test_zero_strength_takes_nothing_from_the_reference_spectrum(audio, studio) -> None:
    profile = matchering.analyze(audio.reference)
    tilt = np.logspace(0, 1, profile.analyses[0].mid_average_fft.size)
    tilted = dataclasses.replace(
        profile,
        analyses=(
            dataclasses.replace(
                profile.analyses[0],
                mid_average_fft=profile.analyses[0].mid_average_fft * tilt,
                side_average_fft=profile.analyses[0].side_average_fft / tilt,
            ),
        ),
    )
    for name, reference in (("plain", profile), ("tilted", tilted)):
        studio.master(audio.target, reference, f"none-{name}.wav", Config(eq_strength=0.0))
        studio.master(audio.target, reference, f"full-{name}.wav", Config())

    assert np.array_equal(studio.of("none-plain.wav"), studio.of("none-tilted.wav"))
    assert not np.array_equal(studio.of("full-plain.wav"), studio.of("full-tilted.wav"))


def test_levels_still_match_without_the_eq(audio, tmp_path, studio) -> None:
    config = Config(eq_strength=0.0)
    target, sample_rate = matchering.load(audio.target, "target", str(tmp_path))
    target, _ = matchering.check(target, sample_rate, config, "target")
    reference, _ = matchering.load(audio.other_reference, "reference", str(tmp_path))
    reference, _ = matchering.check(reference, sample_rate, config, "reference")
    reference, coefficient = normalize_reference(reference, config)
    target_mid, target_side, _, _, target_rms, *_ = analyze_levels(target, "target", config)
    *_, reference_rms, _, _ = analyze_levels(reference, "reference", config)

    # Nothing clips and the limiter is not needed, so the result is the target moved to the reference level
    gain = reference_rms / max(config.min_value, target_rms)
    expected = ms_to_lr(target_mid * gain, target_side * gain) * coefficient

    studio.master(audio.target, audio.other_reference, "none.wav", config)
    studio.master(audio.target, audio.other_reference, "full.wav", Config())
    np.testing.assert_allclose(studio.of("none.wav"), expected, rtol=1e-10, atol=1e-14)
    # The pair has an EQ to skip
    assert not np.allclose(studio.of("full.wav"), expected)


def test_limiter_still_works_without_the_eq(audio, tmp_path, studio) -> None:
    loud = tmp_path / "loud.wav"
    data, sample_rate = sf.read(audio.reference, always_2d=True)
    sf.write(loud, data * 2, sample_rate, subtype="FLOAT")

    config = Config(eq_strength=0.0)
    studio.master(audio.target, loud, "none.wav", config)
    assert np.abs(studio.of("none.wav")).max() <= config.threshold + 1e-6

    studio.master(audio.target, loud, "full.wav", Config())
    assert not np.array_equal(studio.of("none.wav"), studio.of("full.wav"))


def test_intermediate_strength_changes_the_result(audio, studio) -> None:
    for strength in STRENGTHS:
        studio.master(audio.target, audio.reference, f"s{strength}.wav", Config(eq_strength=strength))
    for left in STRENGTHS:
        for right in STRENGTHS:
            same = np.array_equal(studio.of(f"s{left}.wav"), studio.of(f"s{right}.wav"))
            assert same == (left == right)


def averaged(profile: Profile) -> Profile:
    # The other order: the analyses are averaged first and one EQ is made from the average
    first, second = profile.analyses
    mean = ReferenceAnalysis(
        (first.final_amplitude_coefficient + second.final_amplitude_coefficient) / 2,
        (first.match_rms + second.match_rms) / 2,
        (first.mid_average_fft + second.mid_average_fft) / 2,
        (first.side_average_fft + second.side_average_fft) / 2,
    )
    return dataclasses.replace(
        profile, analyses=(mean,), reference_weights_levels=None, reference_weights_frequencies=None
    )


@pytest.mark.parametrize(
    ("strength", "apart"),
    [
        pytest.param(0.7, True, id="07-filters-differ"),
        pytest.param(1.0, False, id="10-only-rounding"),
    ],
)
def test_strength_is_applied_to_each_reference_before_the_filters_are_mixed(
    audio, studio, strength: float, apart: bool
) -> None:
    references = [str(audio.reference), str(audio.other_reference)]
    config = Config(eq_strength=strength)
    studio.master(audio.target, references, "separate.wav", config)
    studio.master(audio.target, averaged(matchering.analyze(references)), "averaged.wav", config)

    separate, mean = studio.of("separate.wav"), studio.of("averaged.wav")
    if apart:
        assert np.sqrt(np.mean((separate - mean) ** 2)) > 1e-3 * np.sqrt(np.mean(separate**2))
    else:
        np.testing.assert_allclose(separate, mean, rtol=1e-9, atol=1e-12)


def test_the_first_bin_keeps_the_weakened_curve(monkeypatch: pytest.MonkeyPatch) -> None:
    config = Config(eq_strength=0.5)
    rng = np.random.default_rng(13)
    pieces = rng.standard_normal((5, config.fft_size)) * 0.3
    reference = np.abs(np.cumsum(rng.standard_normal(config.fft_size // 2 + 1))) / 50 + 0.5
    # With a flat smoother the filter is the curve itself with its two special bins
    monkeypatch.setattr(match_frequencies, "smooth_lowess", lambda array, *args: np.zeros_like(array))

    fir = match_frequencies.get_fir(pieces, reference, "mid", config)

    matching = reference / np.maximum(
        config.min_value, match_frequencies.average_fft(pieces, config.internal_sample_rate, config.fft_size)
    )
    # Far from 0 dB, so the weakened value is far from the full one
    assert abs(np.log(matching[1])) > 1
    # The Hann window spreads each bin over its neighbours and keeps about half of it in place
    np.testing.assert_allclose(np.abs(np.fft.rfft(fir))[1], 0.5 * matching[1] ** 0.5, rtol=1e-3)


def test_strength_goes_before_smoothing(monkeypatch: pytest.MonkeyPatch) -> None:
    config = Config(eq_strength=0.7)
    rng = np.random.default_rng(11)
    pieces = rng.standard_normal((5, config.fft_size)) * 0.3
    reference = np.abs(np.cumsum(rng.standard_normal(config.fft_size // 2 + 1))) / 50 + 0.5

    seen: list[np.ndarray] = []
    smooth_lowess = match_frequencies.smooth_lowess

    def spy(array: np.ndarray, *args: Any) -> np.ndarray:
        seen.append(array.copy())
        return smooth_lowess(array, *args)

    monkeypatch.setattr(match_frequencies, "smooth_lowess", spy)
    match_frequencies.get_fir(pieces, reference, "mid", config)

    target = np.maximum(
        config.min_value, match_frequencies.average_fft(pieces, config.internal_sample_rate, config.fft_size)
    )
    matching = reference / target
    linear = config.internal_sample_rate * 0.5 * np.linspace(0, 1, config.fft_size // 2 + 1)
    points = (config.fft_size // 2) * config.lin_log_oversampling + 1
    logarithmic = config.internal_sample_rate * 0.5 * np.logspace(np.log10(4 / config.fft_size), 0, points)

    def curve(values: np.ndarray) -> np.ndarray:
        return interpolate.make_interp_spline(linear, values, k=3)(logarithmic)

    # The smoother gets the weakened curve, not the full one and not a curve weakened after interpolation
    np.testing.assert_allclose(seen[0], curve(matching**0.7), rtol=1e-10, atol=0)
    assert not np.allclose(seen[0], curve(matching), rtol=1e-6)
    assert not np.allclose(seen[0], curve(matching) ** 0.7, rtol=1e-6)


@pytest.mark.parametrize("use_profile", [False, True])
def test_mono_reference_reduces_stereo_width_gradually(audio, studio, use_profile: bool) -> None:
    reference = matchering.analyze(audio.mono_reference) if use_profile else audio.mono_reference

    def side_rms(strength: float) -> float:
        studio.master(audio.target, reference, "mix.wav", Config(eq_strength=strength))
        left, right = studio.of("mix.wav").T
        return float(np.sqrt(np.mean(((left - right) * 0.5) ** 2)))

    original = side_rms(0)
    almost_off = side_rms(0.01)
    assert original > 0
    assert almost_off == pytest.approx(original, rel=0.05)
    assert 0 < side_rms(0.5) < almost_off
    assert side_rms(1) == 0


@pytest.mark.parametrize("strength", [0.5, 1.0])
def test_a_mono_target_stays_mono_with_a_stereo_reference(audio, studio, strength: float) -> None:
    config = Config(eq_strength=strength)

    studio.master(audio.mono_target, audio.reference, "mono.wav", config)
    mono = studio.of("mono.wav")
    assert np.isfinite(mono).all()
    assert np.array_equal(mono[:, 0], mono[:, 1])

    # The same reference gives a stereo target a side channel of its own
    studio.master(audio.target, audio.reference, "stereo.wav", config)
    stereo = studio.of("stereo.wav")
    assert not np.array_equal(stereo[:, 0], stereo[:, 1])
