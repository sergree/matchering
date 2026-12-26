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

import math
from typing import Any

import numpy as np
import pyloudnorm as pyln
import pytest
from scipy import signal

import matchering.loudness as loudness
from matchering.loudness import integrated_lufs, k_weighting, true_peak_db

# ITU-R BS.1770-5, Annex 1, Tables 1 and 2
PUBLISHED_FILTER = (
    [1.53512485958697, -2.69169618940638, 1.19839281085285],
    [1.0, -1.69065929318241, 0.73248077421585],
    [1.0, -2.0, 1.0],
    [1.0, -1.99004745483398, 0.99007225036621],
)

# EBU Tech 3341, Table 1, cases 15-19: a stereo sine at fs/ratio with its phase in degrees
EBU_TONES = [
    pytest.param(4, 0.5, 0.0, -6.0, id="15"),
    pytest.param(4, 0.5, 45.0, -6.0, id="16"),
    pytest.param(6, 0.5, 60.0, -6.0, id="17"),
    pytest.param(8, 0.5, 67.5, -6.0, id="18"),
    pytest.param(4, 1.41, 45.0, 3.0, id="19"),
]


@pytest.mark.parametrize("rate", [0, -1, 44100.0, 44100.5, True])
def test_meters_reject_invalid_rates_even_on_empty_input(rate: Any) -> None:
    for meter in (integrated_lufs, true_peak_db):
        with pytest.raises(ValueError, match="sample_rate"):
            meter(np.empty(0), rate)


def test_meters_accept_numpy_integer_rates() -> None:
    data = np.random.default_rng(42).standard_normal(24000)
    for meter in (integrated_lufs, true_peak_db):
        assert meter(data, np.int32(48000)) == meter(data, 48000)


def response(biquads: tuple[list[float], ...], rate: int, frequencies: Any) -> np.ndarray:
    z = np.exp(-2j * np.pi * np.asarray(frequencies) / rate)

    def one(b: list[float], a: list[float]) -> np.ndarray:
        return (b[0] + b[1] / z + b[2] / z**2) / (a[0] + a[1] / z + a[2] / z**2)

    return np.abs(one(biquads[0], biquads[1]) * one(biquads[2], biquads[3]))


def taper(array: np.ndarray, rate: int, seconds: float) -> np.ndarray:
    count = round(seconds * rate)
    fade = (np.sin(np.linspace(0, np.pi / 2, count)) ** 2)[:, None]
    array = array.copy()
    array[:count] *= fade
    array[-count:] *= fade[::-1]
    return array


def sine(frequency: float, amplitude: float, seconds: float, rate: int, phase: float = 0.0) -> np.ndarray:
    time = np.arange(round(seconds * rate)) / rate
    wave = amplitude * np.sin(2 * np.pi * frequency * time + math.radians(phase))
    return np.column_stack((wave, wave))


def pink(rng: np.random.Generator, count: int) -> np.ndarray:
    spectrum = np.fft.rfft(rng.standard_normal(count))
    spectrum[1:] /= np.sqrt(np.arange(1, len(spectrum)))
    wave = np.fft.irfft(spectrum, count)
    return wave / np.abs(wave).max() * 0.3


@pytest.fixture
def programme() -> dict[str, np.ndarray]:
    """Signals with something to gate: a quiet intro, a hole and a part that only the relative gate removes."""
    rng = np.random.default_rng(5)
    count = 44100 * 6
    wave = pink(rng, count) * (0.5 + 0.5 * np.sin(2 * np.pi * 0.2 * np.arange(count) / 44100))
    wave[: count // 5] *= 0.001
    wave[count // 2 : count // 2 + count // 10] = 0.0
    # 15 dB down for a second: above the absolute gate, below the relative one
    wave[count * 3 // 5 : count * 3 // 5 + 44100] *= 0.18
    left = pink(rng, count)
    return {
        "white": rng.standard_normal((count, 2)) * 0.2,
        "pink": np.column_stack((left, pink(rng, count) * 0.8)),
        "music": np.column_stack((wave, np.roll(wave, 37) * 0.7)),
    }


@pytest.mark.parametrize("rate", [44100, 48000])
def test_editing_filter_coefficients_does_not_change_later_measurements(rate: int) -> None:
    tone = sine(997, 0.1, 1, rate)
    expected = integrated_lufs(tone, rate)
    shelf_b, _, _, _ = k_weighting(rate)
    original = shelf_b[0]
    try:
        shelf_b[0] = 0.0
        assert integrated_lufs(tone, rate) == expected
    finally:
        shelf_b[0] = original


def test_the_filter_at_48_khz_is_the_published_one() -> None:
    assert k_weighting(48000) == PUBLISHED_FILTER


@pytest.mark.parametrize("rate", [44100, 32000, 96000])
def test_other_sample_rates_keep_the_response_of_the_published_filter(rate: int) -> None:
    frequencies = np.logspace(1, math.log10(min(20000, 0.49 * rate)), 2000)
    ours = response(k_weighting(rate), rate, frequencies)
    published = response(PUBLISHED_FILTER, 48000, frequencies)
    assert np.abs(20 * np.log10(ours / published)).max() < 0.05
    shelf_b, shelf_a, _, _ = k_weighting(rate)
    assert sum(shelf_b) == pytest.approx(sum(shelf_a), rel=1e-12)


def test_the_shelf_leaves_direct_current_untouched() -> None:
    shelf_b, shelf_a, _, _ = k_weighting(48000)
    assert sum(shelf_b) == pytest.approx(sum(shelf_a), abs=1e-15)


@pytest.mark.parametrize("rate", [44100, 48000])
def test_a_sine_on_one_channel_reads_its_own_rms_level(rate: int) -> None:
    amplitude = 10 ** (-23 / 20) * math.sqrt(2)
    one = sine(997, amplitude, 3, rate)[:, :1]
    assert integrated_lufs(one, rate) == pytest.approx(-23.0, abs=0.02)
    assert integrated_lufs(sine(997, amplitude, 3, rate), rate) == pytest.approx(-20.0, abs=0.02)


@pytest.mark.parametrize("name", ["white", "pink", "music"])
@pytest.mark.parametrize("rate", [44100, 48000])
def test_gating_is_the_one_of_pyloudnorm(programme, monkeypatch: pytest.MonkeyPatch, name: str, rate: int) -> None:
    array = programme[name] if rate == 44100 else signal.resample_poly(programme[name], rate, 44100, axis=0)
    unity = ([1.0, 0.0, 0.0], [1.0, 0.0, 0.0])
    monkeypatch.setattr(loudness, "k_weighting", lambda _: (*unity, *unity))
    theirs = pyln.Meter(rate, filter_class="custom").integrated_loudness(array)
    # With the filter off only the blocks and the two gates are left
    assert integrated_lufs(array, rate) == pytest.approx(theirs, abs=1e-6)


@pytest.mark.parametrize("name", ["white", "pink", "music"])
@pytest.mark.parametrize("rate", [44100, 48000])
def test_loudness_is_close_to_pyloudnorm(programme, name: str, rate: int) -> None:
    array = programme[name] if rate == 44100 else signal.resample_poly(programme[name], rate, 44100, axis=0)
    # Its default filter is its own design, the DeMan one follows the recommendation
    close = pyln.Meter(rate, filter_class="DeMan").integrated_loudness(array)
    assert integrated_lufs(array, rate) == pytest.approx(close, abs=0.05)
    default = pyln.Meter(rate).integrated_loudness(array)
    assert abs(integrated_lufs(array, rate) - default) < 0.1


@pytest.mark.parametrize("level_db", [-70.0, -65.0])
def test_a_very_quiet_track_keeps_its_loudness(level_db: float) -> None:
    # The absolute gate sits at -70 LUFS: anything above it is measured, however quiet
    quiet = np.random.default_rng(9).standard_normal((44100 * 2, 2)) * 10 ** (level_db / 20)
    measured = integrated_lufs(quiet, 44100)
    assert measured is not None
    theirs = pyln.Meter(44100, filter_class="DeMan").integrated_loudness(quiet)
    assert measured == pytest.approx(theirs, abs=0.05)


def test_the_relative_gate_does_not_readmit_blocks_below_minus_70_lufs() -> None:
    rate = 48000
    # The second section is below the absolute gate but above the relative one
    track = np.vstack([sine(1000, 10 ** (db / 20), duration, rate) for db, duration in [(-65, 2), (-73, 8)]])
    expected = pyln.Meter(rate, filter_class="DeMan").integrated_loudness(track)
    assert integrated_lufs(track, rate) == pytest.approx(expected, abs=0.01)


def test_a_track_under_the_absolute_gate_has_no_loudness() -> None:
    faint = np.random.default_rng(9).standard_normal((44100 * 2, 2)) * 10 ** (-90 / 20)
    assert integrated_lufs(faint, 44100) is None


def test_short_silent_and_quiet_tracks_have_no_loudness() -> None:
    assert integrated_lufs(np.full((17500, 2), 0.1), 44100) is None
    assert integrated_lufs(np.zeros((44100, 2)), 44100) is None
    assert integrated_lufs(np.full((44100, 2), 1e-5), 44100) is None
    one = sine(997, 0.1, 3, 44100)[:, 0]
    assert integrated_lufs(one, 44100) == pytest.approx(integrated_lufs(one[:, None], 44100))
    # Integrated loudness requires at least one complete gating block
    assert integrated_lufs(sine(997, 0.1, 0.4, 44100), 44100) == pytest.approx(-20.0, abs=0.01)
    assert integrated_lufs(sine(997, 0.1, 0.4, 44100)[:-1], 44100) is None


@pytest.mark.parametrize("rate", [44100, 48000])
def test_long_tracks_measure_the_same_in_small_and_in_large_blocks(
    programme, monkeypatch: pytest.MonkeyPatch, rate: int
) -> None:
    array = programme["music"] if rate == 44100 else signal.resample_poly(programme["music"], rate, 44100, axis=0)
    # Leave an incomplete gating block at the end
    array = array[: round(3.73 * rate)]
    monkeypatch.setattr(loudness, "FILTER_BLOCK", len(array))
    whole = integrated_lufs(array, rate)
    peak = 20 * math.log10(np.abs(signal.resample_poly(array, 4, 1, axis=0)).max())
    monkeypatch.setattr(loudness, "FILTER_BLOCK", 8191)
    assert integrated_lufs(array, rate) == whole
    monkeypatch.setattr(loudness, "BLOCK_SECONDS", 1)
    assert whole is not None
    assert integrated_lufs(array, rate) == pytest.approx(whole, abs=1e-9)
    assert true_peak_db(array, rate) == pytest.approx(peak, abs=1e-9)


@pytest.mark.parametrize("rate", [48000, 44100])
@pytest.mark.parametrize(("ratio", "amplitude", "phase", "expected"), EBU_TONES)
def test_true_peak_of_the_ebu_tones(rate: int, ratio: int, amplitude: float, phase: float, expected: float) -> None:
    array = taper(sine(rate / ratio, amplitude, 3, rate, phase), rate, 0.01)
    measured = true_peak_db(array, rate)
    assert measured is not None
    # EBU Tech 3341 accepts -0.4 and +0.2 dBTP around the nominal value
    assert expected - 0.4 <= measured <= expected + 0.2
    if ratio != 4 or phase != 0.0:
        # The tone hides its peak between the samples: the loudest sample is outside the tolerance
        assert 20 * math.log10(np.abs(array).max()) < expected - 0.4


def ebu_burst(rate: int, offset: int) -> np.ndarray:
    # EBU Tech 3341, tests 20-23. At 4x the sample rate the periods are 24 and 16 samples.
    # Insert exactly one cycle between two zero crossings of the same phase.
    cycles = 2000
    base = 0.5 * np.sin(2 * np.pi * np.arange(24 * cycles) / 24)
    burst = np.sin(2 * np.pi * np.arange(16) / 16)
    signal_4x = np.concatenate((base, burst, base))
    down = signal.resample_poly(signal_4x[offset:], 1, 4)
    return taper(np.column_stack((down, down)), rate, 0.01)


@pytest.mark.parametrize("rate", [48000, 44100])
@pytest.mark.parametrize("offset", [0, 1, 2, 3])
def test_true_peak_of_the_ebu_bursts(rate: int, offset: int) -> None:
    array = ebu_burst(rate, offset)
    measured = true_peak_db(array, rate)
    assert measured is not None
    assert -0.4 <= measured <= 0.2
    reference = 20 * math.log10(np.abs(signal.resample(array[:, 0], 16 * len(array))).max())
    assert abs(measured - reference) < 0.1


@pytest.mark.parametrize("shift", [-45, -41, -20, -11, -10, -5, -1, 0, 1, 5, 9, 10, 20, 41])
@pytest.mark.parametrize("offset", [0, 1, 2, 3])
def test_true_peak_of_a_burst_that_straddles_a_block_edge(shift: int, offset: int) -> None:
    rate = 44100
    # Offset 0 puts the peak on a sample. The other offsets put it between samples
    source = ebu_burst(rate, offset)
    peak = int(np.argmax(np.abs(source[:, 0])))
    step = loudness.FILTER_BLOCK
    array = np.zeros((3 * step, 2))
    first = step + shift - peak
    array[first : first + len(source)] = source
    measured = true_peak_db(array, rate)
    alone = true_peak_db(source, rate)
    # Silence around the burst changes nothing, wherever the blocks fall
    assert alone is not None and measured is not None
    assert measured == pytest.approx(alone, abs=1e-9)


def test_true_peak_of_a_short_strided_mono_signal() -> None:
    array = np.random.default_rng(42).standard_normal((17, 2)).astype(np.float32)[:, 1]
    whole = signal.resample_poly(array, 4, 1)
    assert true_peak_db(array, 44100) == pytest.approx(20 * math.log10(np.max(np.abs(whole))), abs=1e-6)


def test_true_peak_of_silence_is_none_and_nan_stays_nan() -> None:
    assert true_peak_db(np.zeros((44100, 2)), 44100) is None
    broken = np.zeros((44100, 2))
    broken[100, 0] = np.nan
    broken_peak = true_peak_db(broken, 44100)
    assert broken_peak is not None and math.isnan(broken_peak)


def test_true_peak_sees_an_impulse_at_every_block_edge() -> None:
    rate = 44100
    step = loudness.FILTER_BLOCK
    for position in (0, 1, 50, step - 3, step, step + 1, step + 41, 3 * step - 1, 3 * step):
        array = np.zeros((3 * step + 123, 2))
        array[position, 0] = 0.7
        array[position + 1, 1] = 0.6
        whole = 20 * math.log10(np.abs(signal.resample_poly(array, 4, 1, axis=0)).max())
        # An impulse of 0.7 between zero samples stays 0.7, wherever it lies
        assert whole == pytest.approx(20 * math.log10(0.7), abs=0.01)
        blocked = true_peak_db(array, rate)
        assert blocked is not None
        assert blocked == pytest.approx(whole, abs=1e-9)
