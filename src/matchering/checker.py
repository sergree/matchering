# Matchering - Audio Matching and Mastering Python Library
# Copyright (C) 2016-2027 Sergree
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.

"""Check input audio and prepare it for stereo processing."""

import numpy as np

from matchering_resampler import resample

from .defaults import Config
from .dsp import count_max_peaks, is_mono, is_stereo, mono_to_stereo, size
from .log import Code, ModuleError, debug, info, warning
from .utils import time_str


def __check_sample_rate(
    array: np.ndarray,
    sample_rate: int,
    required_sample_rate: int,
    name: str,
    log_handler,
    log_code: Code,
) -> tuple[np.ndarray, int]:
    if sample_rate != required_sample_rate:
        debug(f"Resampling {name} audio from {sample_rate} Hz to {required_sample_rate} Hz...")
        array = resample(array, sample_rate, required_sample_rate)
        log_handler(log_code)
    return array, required_sample_rate


def __check_length(array: np.ndarray, sample_rate: int, config: Config, name: str) -> None:
    length = size(array)
    debug(f"{name} audio length: {length} samples ({time_str(length, sample_rate)})")
    if length > config.max_length * sample_rate:
        raise ModuleError(
            Code.ERROR_TARGET_LENGTH_IS_EXCEEDED if name == "TARGET" else Code.ERROR_REFERENCE_LENGTH_LENGTH_IS_EXCEEDED
        )
    # The resampler rounds down to whole frames
    if length * config.internal_sample_rate // sample_rate <= config.fft_size:
        raise ModuleError(
            Code.ERROR_TARGET_LENGTH_IS_TOO_SMALL if name == "TARGET" else Code.ERROR_REFERENCE_LENGTH_LENGTH_TOO_SMALL
        )


def _all_finite(array: np.ndarray) -> bool:
    # Bound the temporary mask even for long, high-rate tracks
    block = 262144
    for i in range(0, len(array), block):
        samples = array[i : i + block]
        if not np.isfinite(samples).all():
            return False
    return True


def _check_output(samples: np.ndarray, subtypes: set[str], invalid_audio: Code) -> None:
    # Both reductions propagate NaN and avoid a track-sized copy for abs()
    peak = max(float(samples.max()), -float(samples.min()))
    if not np.isfinite(peak) or ("FLOAT" in subtypes and peak > float(np.finfo(np.float32).max)):
        raise ModuleError(invalid_audio)
    if peak > 1 and subtypes - {"FLOAT", "DOUBLE"}:
        raise ModuleError(Code.ERROR_OUTPUT_EXCEEDS_FULL_SCALE)


def __check_channels(array: np.ndarray, info_code_mono: Code, error_code_not_stereo: Code) -> np.ndarray:
    if is_mono(array):
        info(info_code_mono)
        array = mono_to_stereo(array)
    elif not is_stereo(array):
        raise ModuleError(error_code_not_stereo)
    return array


def __check_clipping_limiting(
    array: np.ndarray,
    clipping_samples_threshold: int,
    limited_samples_threshold: int,
    warning_code_clipping: Code,
    warning_code_limiting: Code,
) -> None:
    max_value, max_count = count_max_peaks(array)
    if max_count > clipping_samples_threshold:
        if np.isclose(max_value, 1.0):
            warning(warning_code_clipping)
        elif max_count > limited_samples_threshold:
            warning(warning_code_limiting)


def check(array: np.ndarray, sample_rate: int, config: Config, name: str) -> tuple[np.ndarray, int]:
    """Validate decoded audio and prepare it for mastering.

    Parameters
    ----------
    array : ndarray of shape (frames, channels)
        Finite mono or stereo samples, as returned by ``load``.
    sample_rate : int
        Input rate in Hz.
    config : Config
        Duration limits, FFT window length, and processing rate.
    name : str
        Use ``"target"`` for the mix or ``"reference"`` for a reference.
        Only the target is checked for signs of clipping or limiting.

    Returns
    -------
    audio : ndarray of shape (frames, 2)
        Stereo audio at the processing rate. Mono is duplicated. The
        original array may be returned when no conversion is needed.
    rate : int
        Processing rate in Hz.

    Raises
    ------
    ModuleError
        If the track exceeds ``max_length``, has more than two channels,
        contains non-finite samples, or would have at most ``fft_size``
        frames after resampling. The length check applies even with EQ off.
    """
    name = name.upper()

    __check_length(array, sample_rate, config, name)

    array = __check_channels(
        array,
        Code.INFO_TARGET_IS_MONO if name == "TARGET" else Code.INFO_REFERENCE_IS_MONO,
        Code.ERROR_TARGET_NUM_OF_CHANNELS_IS_EXCEEDED
        if name == "TARGET"
        else Code.ERROR_REFERENCE_NUM_OF_CHANNELS_IS_EXCEEDED,
    )

    if not _all_finite(array):
        raise ModuleError(Code.ERROR_TARGET_LOADING if name == "TARGET" else Code.ERROR_REFERENCE_LOADING)

    array, sample_rate = __check_sample_rate(
        array,
        sample_rate,
        config.internal_sample_rate,
        name,
        warning if name == "TARGET" else info,
        Code.WARNING_TARGET_IS_RESAMPLED if name == "TARGET" else Code.INFO_REFERENCE_IS_RESAMPLED,
    )

    if name == "TARGET":
        __check_clipping_limiting(
            array,
            config.clipping_samples_threshold,
            config.limited_samples_threshold,
            Code.WARNING_TARGET_IS_CLIPPING,
            Code.WARNING_TARGET_LIMITER_IS_APPLIED,
        )

    return array, sample_rate


def check_equality(target: np.ndarray, reference: np.ndarray) -> None:
    """Raise ``ModuleError`` if the arrays have the same shape and are numerically close."""
    if target.shape == reference.shape and np.allclose(target, reference):
        raise ModuleError(Code.ERROR_TARGET_EQUALS_REFERENCE)
