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
import subprocess
import sys
from collections.abc import Callable
from typing import Any

import pytest

from matchering import Config, ConfigError, LimiterConfig

BAD_CONFIG_SETTINGS = [
    pytest.param(
        {"internal_sample_rate": 0}, '"internal_sample_rate" must be greater than 0', id="internal_sample_rate-zero"
    ),
    pytest.param(
        {"internal_sample_rate": 44100.5}, '"internal_sample_rate" must be an integer', id="internal_sample_rate-float"
    ),
    pytest.param({"max_length": 0}, '"max_length" must be greater than 0', id="max_length-zero"),
    pytest.param(
        {"max_length": 0.05},
        '"max_length" must be greater than "fft_size" / "internal_sample_rate"',
        id="max_length-too-small",
    ),
    pytest.param({"threshold": 1}, '"threshold" must be less than 1', id="threshold-one"),
    pytest.param({"min_value": 0}, '"min_value" must be greater than 0', id="min_value-zero"),
    pytest.param({"min_value": 0.5}, '"min_value" must be less than 0.1', id="min_value-too-big"),
    pytest.param({"max_piece_size": 0}, '"max_piece_size" must be greater than 0', id="max_piece_size-zero"),
    pytest.param(
        {"max_piece_size": 0.05},
        '"max_piece_size" must be greater than "fft_size" / "internal_sample_rate"',
        id="max_piece_size-too-small",
    ),
    pytest.param(
        {"max_piece_size": 1200}, '"max_piece_size" must be less than "max_length"', id="max_piece_size-too-big"
    ),
    pytest.param({"fft_size": 1}, '"fft_size" must be greater than 1', id="fft_size-one"),
    pytest.param({"fft_size": 3000}, '"fft_size" must be a power of two', id="fft_size-not-a-power-of-two"),
    pytest.param({"fft_size": 4}, '"fft_size" must be at least 8 when EQ is enabled', id="eq-too-few-bins"),
    pytest.param({"limiter": LimiterConfig(attack=0.01)}, '"attack" must span at least one sample', id="short-attack"),
    pytest.param({"limiter": LimiterConfig(hold=0.01)}, '"hold" must span at least one sample', id="short-hold"),
    pytest.param(
        {"lin_log_oversampling": 0}, '"lin_log_oversampling" must be greater than 0', id="lin_log_oversampling-zero"
    ),
    pytest.param(
        {"lin_log_oversampling": 2.5}, '"lin_log_oversampling" must be an integer', id="lin_log_oversampling-float"
    ),
    pytest.param(
        {"rms_correction_steps": -1},
        '"rms_correction_steps" must be greater than or equal to 0',
        id="rms_correction_steps-negative",
    ),
    pytest.param(
        {"rms_correction_steps": 1.5}, '"rms_correction_steps" must be an integer', id="rms_correction_steps-float"
    ),
    pytest.param(
        {"clipping_samples_threshold": -1},
        '"clipping_samples_threshold" must be greater than or equal to 0',
        id="clipping_samples_threshold-negative",
    ),
    pytest.param(
        {"clipping_samples_threshold": 1.5},
        '"clipping_samples_threshold" must be an integer',
        id="clipping_samples_threshold-float",
    ),
    pytest.param(
        {"limited_samples_threshold": 0},
        '"limited_samples_threshold" must be greater than 0',
        id="limited_samples_threshold-zero",
    ),
    pytest.param(
        {"clipping_samples_threshold": 0, "limited_samples_threshold": 2.5},
        '"limited_samples_threshold" must be an integer',
        id="limited_samples_threshold-float",
    ),
    pytest.param(
        {"clipping_samples_threshold": 128, "limited_samples_threshold": 8},
        '"limited_samples_threshold" must be greater than "clipping_samples_threshold"',
        id="thresholds-crossed",
    ),
    pytest.param({"allow_equality": 1}, '"allow_equality" must be a bool', id="allow_equality-int"),
    pytest.param({"lowess_frac": 0}, '"lowess_frac" must be greater than 0', id="lowess_frac-zero"),
    pytest.param({"lowess_frac": 1.01}, '"lowess_frac" must be less than or equal to 1', id="lowess_frac-too-big"),
    pytest.param({"lowess_it": -1}, '"lowess_it" must be greater than or equal to 0', id="lowess_it-negative"),
    pytest.param({"lowess_it": 0.5}, '"lowess_it" must be an integer', id="lowess_it-float"),
    pytest.param(
        {"lowess_delta": -0.001}, '"lowess_delta" must be greater than or equal to 0', id="lowess_delta-negative"
    ),
    pytest.param({"preview_size": 5}, '"preview_size" must be greater than 5', id="preview_size-five"),
    pytest.param(
        {"preview_analysis_step": 1}, '"preview_analysis_step" must be greater than 1', id="preview_analysis_step-one"
    ),
    pytest.param({"preview_fade_size": 0}, '"preview_fade_size" must be greater than 0', id="preview_fade_size-zero"),
    pytest.param(
        {"preview_fade_coefficient": 1},
        '"preview_fade_coefficient" must be greater than or equal to 2',
        id="preview_fade_coefficient-one",
    ),
    pytest.param({"temp_folder": 5}, '"temp_folder" must be None or a string', id="temp_folder-int"),
    pytest.param({"limiter": 5}, '"limiter" must be a LimiterConfig', id="limiter-wrong-type"),
]

BAD_LIMITER_SETTINGS = [
    pytest.param({"attack": 0}, '"attack" must be greater than 0', id="attack-zero"),
    pytest.param({"hold": -1}, '"hold" must be greater than 0', id="hold-negative"),
    pytest.param({"release": 0}, '"release" must be greater than 0', id="release-zero"),
    pytest.param({"hold_filter_order": 0}, '"hold_filter_order" must be greater than 0', id="hold_filter_order-zero"),
    pytest.param({"hold_filter_order": 1.5}, '"hold_filter_order" must be an integer', id="hold_filter_order-float"),
    pytest.param(
        {"release_filter_order": 0}, '"release_filter_order" must be greater than 0', id="release_filter_order-zero"
    ),
    pytest.param(
        {"release_filter_order": 2.5}, '"release_filter_order" must be an integer', id="release_filter_order-float"
    ),
]

WRONG_TYPES = [
    pytest.param(Config, {"max_length": "900"}, id="Config-max_length-str"),
    pytest.param(Config, {"threshold": None}, id="Config-threshold-None"),
    pytest.param(Config, {"fft_size": "4096"}, id="Config-fft_size-str"),
    pytest.param(LimiterConfig, {"attack": "1"}, id="LimiterConfig-attack-str"),
]

ACCEPTED_SETTINGS = [
    pytest.param({"internal_sample_rate": 48000}, id="internal_sample_rate-48000"),
    pytest.param({"max_length": 1.0, "max_piece_size": 0.5}, id="short-limits"),
    pytest.param({"fft_size": 8192}, id="fft_size-8192"),
    pytest.param({"fft_size": 4, "eq_strength": 0}, id="small-fft-without-eq"),
    pytest.param({"rms_correction_steps": 0}, id="rms_correction_steps-0"),
    pytest.param({"clipping_samples_threshold": 0, "limited_samples_threshold": 1}, id="thresholds-minimum"),
    pytest.param({"allow_equality": True}, id="allow_equality"),
    pytest.param({"lowess_frac": 0.5, "lowess_it": 2, "lowess_delta": 0.0}, id="lowess"),
    pytest.param({"lowess_frac": 1.0}, id="lowess_frac-one"),
    pytest.param(
        {"preview_size": 5.5, "preview_analysis_step": 1.5, "preview_fade_size": 0.5, "preview_fade_coefficient": 2},
        id="previews",
    ),
    pytest.param({"temp_folder": "temp"}, id="temp_folder"),
]

ROUNDED_SETTINGS = [
    pytest.param({"preview_size": 30}, {"preview_size": 1323000}, id="preview_size-30"),
    pytest.param({"preview_size": 30.5}, {"preview_size": 1345050}, id="preview_size-30.5"),
    pytest.param({"preview_size": 6}, {"preview_size": 264600}, id="preview_size-6"),
    pytest.param({"preview_size": 6.5}, {"preview_size": 286650}, id="preview_size-6.5"),
    pytest.param({"preview_analysis_step": 5.0}, {"preview_analysis_step": 220500}, id="preview_analysis_step-5.0"),
    pytest.param({"preview_analysis_step": 1.5}, {"preview_analysis_step": 66150}, id="preview_analysis_step-1.5"),
    pytest.param({"preview_fade_size": 2.0}, {"preview_fade_size": 88200}, id="preview_fade_size-2.0"),
    pytest.param({"preview_fade_size": 1.5}, {"preview_fade_size": 66150}, id="preview_fade_size-1.5"),
]

ACCEPTED_LIMITER_SETTINGS = [
    pytest.param({"attack": 0.5, "hold": 2.5, "release": 100}, id="times"),
    pytest.param({"hold_filter_order": 3, "release_filter_order": 4}, id="orders"),
    pytest.param({"attack_filter_coefficient": -3.5, "hold_filter_coefficient": 5.5}, id="coefficients"),
]


@pytest.mark.parametrize(("settings", "message"), BAD_CONFIG_SETTINGS)
def test_config_rejects_a_bad_value(settings: dict[str, Any], message: str) -> None:
    with pytest.raises(ConfigError, match=re.escape(message)):
        Config(**settings)


@pytest.mark.parametrize(("settings", "message"), BAD_LIMITER_SETTINGS)
def test_limiter_config_rejects_a_bad_value(settings: dict[str, Any], message: str) -> None:
    with pytest.raises(ConfigError, match=re.escape(message)):
        LimiterConfig(**settings)


@pytest.mark.parametrize(("factory", "settings"), WRONG_TYPES)
def test_a_value_of_a_wrong_type_is_not_accepted(factory: Callable[..., Any], settings: dict[str, Any]) -> None:
    with pytest.raises(TypeError):
        factory(**settings)


@pytest.mark.parametrize("settings", ACCEPTED_SETTINGS)
def test_config_accepts_valid_settings(settings: dict[str, Any]) -> None:
    config = Config(**settings)
    for name, value in settings.items():
        if name in {"max_piece_size", "preview_size", "preview_analysis_step", "preview_fade_size"}:
            value *= config.internal_sample_rate
        assert getattr(config, name) == value


@pytest.mark.parametrize("settings", ACCEPTED_LIMITER_SETTINGS)
def test_limiter_config_accepts_valid_settings(settings: dict[str, Any]) -> None:
    assert vars(LimiterConfig(**settings)).items() >= settings.items()


@pytest.mark.parametrize(("settings", "attributes"), ROUNDED_SETTINGS)
def test_preview_sizes_are_whole_samples(settings: dict[str, Any], attributes: dict[str, int]) -> None:
    config = Config(**settings)
    for name, value in attributes.items():
        assert getattr(config, name) == value
        assert type(getattr(config, name)) is int


def test_config_error_is_an_assertion_error_and_a_value_error() -> None:
    assert issubclass(ConfigError, AssertionError)
    assert issubclass(ConfigError, ValueError)
    with pytest.raises(AssertionError):
        Config(fft_size=3000)
    with pytest.raises(ValueError):
        LimiterConfig(attack=0)


AUTO_FFT_SIZES = [
    pytest.param(32000, 4096, id="32000"),
    pytest.param(44100, 4096, id="44100"),
    pytest.param(48000, 4096, id="48000"),
    pytest.param(88200, 8192, id="88200"),
    pytest.param(96000, 8192, id="96000"),
    pytest.param(176400, 16384, id="176400"),
    pytest.param(192000, 16384, id="192000"),
    pytest.param(22050, 4096, id="other-rate"),
]


@pytest.mark.parametrize(("rate", "fft_size"), AUTO_FFT_SIZES)
def test_auto_fft_size_follows_the_sample_rate(rate: int, fft_size: int) -> None:
    config = Config(internal_sample_rate=rate, fft_size="auto")
    assert config.fft_size == fft_size
    assert type(config.fft_size) is int


def test_the_fft_size_default_is_unchanged() -> None:
    # Only explicit automatic sizing should change an existing call
    assert Config(fft_size="auto").fft_size == 4096
    assert Config(internal_sample_rate=96000).fft_size == 4096
    assert Config(96000, max_piece_size=0.06).fft_size == 4096
    assert Config(internal_sample_rate=96000, fft_size=2048).fft_size == 2048


def test_auto_fft_size_is_resolved_before_the_length_checks() -> None:
    # 0.06 s leaves room for 4096 samples at 96 kHz, not for 8192
    with pytest.raises(ConfigError, match='"max_piece_size" must be greater than "fft_size" / "internal_sample_rate"'):
        Config(96000, max_piece_size=0.06, fft_size="auto")


def test_only_untested_sample_rates_print_the_warning(log) -> None:
    Config(internal_sample_rate=48000, fft_size="auto")
    Config(internal_sample_rate=96000, fft_size="auto")
    assert not log.debug_text()
    Config(internal_sample_rate=88200, fft_size="auto")
    assert "88200 Hz has not been tested properly" in log.debug_text()


OPTIMIZED_CHILD = """
import sys
import matchering as mg

if __debug__:
    sys.exit(4)
for factory, settings in ((mg.Config, {"fft_size": 3000}), (mg.LimiterConfig, {"attack": 0})):
    try:
        factory(**settings)
    except mg.ConfigError as error:
        print(error)
    else:
        sys.exit(3)
"""


def test_bad_settings_are_rejected_with_optimization_enabled() -> None:
    completed = subprocess.run(
        [sys.executable, "-O", "-c", OPTIMIZED_CHILD], capture_output=True, text=True, check=False
    )
    assert completed.returncode == 0, completed.stderr
    assert completed.stdout.splitlines() == ['"fft_size" must be a power of two', '"attack" must be greater than 0']
