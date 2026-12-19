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
from typing import Literal

from .log import debug
from .utils import ms_to_samples

# Preserve the analysis window when doubling or quadrupling 44.1 or 48 kHz
FFT_SIZE_BY_RATE = {32000: 4096, 44100: 4096, 48000: 4096, 88200: 8192, 96000: 8192, 176400: 16384, 192000: 16384}
TESTED_SAMPLE_RATES = frozenset({44100, 48000, 96000})


class ConfigError(ValueError, AssertionError):
    pass


def _check(condition: bool, message: str) -> None:
    if not condition:
        raise ConfigError(message)


class LimiterConfig:
    def __init__(
        self,
        attack: float = 1,
        hold: float = 1,
        release: float = 3000,
        attack_filter_coefficient: float = -2,
        hold_filter_order: int = 1,
        hold_filter_coefficient: float = 7,
        release_filter_order: int = 1,
        release_filter_coefficient: float = 800,
    ):
        _check(attack > 0, '"attack" must be greater than 0')
        self.attack = attack

        _check(hold > 0, '"hold" must be greater than 0')
        self.hold = hold

        _check(release > 0, '"release" must be greater than 0')
        self.release = release

        self.attack_filter_coefficient = attack_filter_coefficient

        _check(hold_filter_order > 0, '"hold_filter_order" must be greater than 0')
        _check(isinstance(hold_filter_order, int), '"hold_filter_order" must be an integer')
        self.hold_filter_order = hold_filter_order

        self.hold_filter_coefficient = hold_filter_coefficient

        _check(release_filter_order > 0, '"release_filter_order" must be greater than 0')
        _check(isinstance(release_filter_order, int), '"release_filter_order" must be an integer')
        self.release_filter_order = release_filter_order

        self.release_filter_coefficient = release_filter_coefficient


class Config:
    def __init__(
        self,
        internal_sample_rate: int = 44100,
        max_length: float = 15 * 60,
        max_piece_size: float = 15,
        threshold: float = (2**15 - 61) / 2**15,
        min_value: float = 1e-6,
        fft_size: int | Literal["auto"] = 4096,
        lin_log_oversampling: int = 4,
        rms_correction_steps: int = 4,
        clipping_samples_threshold: int = 8,
        limited_samples_threshold: int = 128,
        allow_equality: bool = False,
        lowess_frac: float = 0.0375,
        lowess_it: int = 0,
        lowess_delta: float = 0.001,
        preview_size: float = 30,
        preview_analysis_step: float = 5,
        preview_fade_size: float = 1,
        preview_fade_coefficient: float = 8,
        temp_folder: str | None = None,
        limiter: LimiterConfig | None = None,
        eq_strength: float = 1.0,
    ):
        if limiter is None:
            limiter = LimiterConfig()

        _check(internal_sample_rate > 0, '"internal_sample_rate" must be greater than 0')
        _check(isinstance(internal_sample_rate, int), '"internal_sample_rate" must be an integer')
        if internal_sample_rate not in TESTED_SAMPLE_RATES:
            debug(
                "Using an internal sample rate other than 44100 has not been tested properly! Use it at your own risk!"
            )
        self.internal_sample_rate = internal_sample_rate
        # The duration checks below depend on the FFT size
        if fft_size == "auto":
            fft_size = FFT_SIZE_BY_RATE.get(internal_sample_rate, 4096)

        _check(max_length > 0, '"max_length" must be greater than 0')
        _check(
            max_length > fft_size / internal_sample_rate,
            '"max_length" must be greater than "fft_size" / "internal_sample_rate"',
        )
        self.max_length = max_length

        _check(threshold > min_value, '"threshold" must be greater than "min_value"')
        _check(threshold < 1, '"threshold" must be less than 1')
        self.threshold = threshold

        _check(min_value > 0, '"min_value" must be greater than 0')
        _check(min_value < 0.1, '"min_value" must be less than 0.1')
        self.min_value = min_value

        _check(max_piece_size > 0, '"max_piece_size" must be greater than 0')
        _check(
            max_piece_size > fft_size / internal_sample_rate,
            '"max_piece_size" must be greater than "fft_size" / "internal_sample_rate"',
        )
        _check(max_piece_size < max_length, '"max_piece_size" must be less than "max_length"')
        self.max_piece_size = max_piece_size * internal_sample_rate

        _check(fft_size > 1, '"fft_size" must be greater than 1')
        _check(math.log2(fft_size) % 1 == 0, '"fft_size" must be a power of two')
        self.fft_size = fft_size

        _check(lin_log_oversampling > 0, '"lin_log_oversampling" must be greater than 0')
        _check(isinstance(lin_log_oversampling, int), '"lin_log_oversampling" must be an integer')
        self.lin_log_oversampling = lin_log_oversampling

        _check(rms_correction_steps >= 0, '"rms_correction_steps" must be greater than or equal to 0')
        _check(isinstance(rms_correction_steps, int), '"rms_correction_steps" must be an integer')
        self.rms_correction_steps = rms_correction_steps

        _check(clipping_samples_threshold >= 0, '"clipping_samples_threshold" must be greater than or equal to 0')
        _check(limited_samples_threshold > 0, '"limited_samples_threshold" must be greater than 0')
        _check(
            limited_samples_threshold > clipping_samples_threshold,
            '"limited_samples_threshold" must be greater than "clipping_samples_threshold"',
        )
        _check(isinstance(clipping_samples_threshold, int), '"clipping_samples_threshold" must be an integer')
        _check(isinstance(limited_samples_threshold, int), '"limited_samples_threshold" must be an integer')
        self.clipping_samples_threshold = clipping_samples_threshold
        self.limited_samples_threshold = limited_samples_threshold

        _check(isinstance(allow_equality, bool), '"allow_equality" must be a bool')
        self.allow_equality = allow_equality

        _check(lowess_frac > 0, '"lowess_frac" must be greater than 0')
        _check(lowess_frac <= 1, '"lowess_frac" must be less than or equal to 1')
        _check(lowess_it >= 0, '"lowess_it" must be greater than or equal to 0')
        _check(lowess_delta >= 0, '"lowess_delta" must be greater than or equal to 0')
        _check(isinstance(lowess_it, int), '"lowess_it" must be an integer')
        self.lowess_frac = lowess_frac
        self.lowess_it = lowess_it
        self.lowess_delta = lowess_delta

        _check(preview_size > 5, '"preview_size" must be greater than 5')
        _check(preview_analysis_step > 1, '"preview_analysis_step" must be greater than 1')
        _check(preview_fade_size > 0, '"preview_fade_size" must be greater than 0')
        _check(preview_fade_coefficient >= 2, '"preview_fade_coefficient" must be greater than or equal to 2')
        self.preview_size = round(preview_size * internal_sample_rate)
        self.preview_analysis_step = round(preview_analysis_step * internal_sample_rate)
        self.preview_fade_size = round(preview_fade_size * internal_sample_rate)
        self.preview_fade_coefficient = preview_fade_coefficient

        _check(temp_folder is None or isinstance(temp_folder, str), '"temp_folder" must be None or a string')
        self.temp_folder = temp_folder

        _check(isinstance(limiter, LimiterConfig), '"limiter" must be a LimiterConfig')
        for field, duration in (("attack", limiter.attack), ("hold", limiter.hold)):
            _check(
                math.isfinite(duration) and ms_to_samples(duration, internal_sample_rate) > 0,
                f'"{field}" must span at least one sample',
            )
        self.limiter = limiter

        # NaN fails both comparisons
        _check(0 <= eq_strength <= 1, '"eq_strength" must be between 0 and 1')
        # A cubic spline needs at least four frequency bins
        _check(eq_strength == 0 or fft_size >= 8, '"fft_size" must be at least 8 when EQ is enabled')
        self.eq_strength = eq_strength
