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

"""Design and apply separate matching filters for mid and side."""

from time import time

import numpy as np
from scipy import fft, interpolate, signal

from ..defaults import Config, ConfigError
from ..dsp import ms_to_lr, rms, smooth_lowess
from ..log import Code, ModuleError, debug, warning


def average_fft(loudest_pieces: np.ndarray, sample_rate: int, fft_size: int) -> np.ndarray:
    """Average magnitude spectra over complete, nonoverlapping windows in the selected sections."""
    # Keep frame counts in Python integers even when the window size is a narrow NumPy scalar
    fft_size = int(fft_size)
    if loudest_pieces.shape[-1] < fft_size:
        raise ConfigError('Each analysis piece must fit one FFT window. Increase "max_piece_size" or reduce "fft_size"')
    # Drop each piece's tail before reshaping so no window spans two pieces
    count = loudest_pieces.shape[-1] // fft_size
    windows = loudest_pieces[:, : count * fft_size].reshape(len(loudest_pieces), count, fft_size)
    spectra = fft.rfft(windows, axis=-1)
    # Match the STFT's boxcar normalization without building a sliding window view
    spectra *= 1.0 / fft_size
    return np.abs(spectra).mean(axis=(0, 1))


def __smooth_exponentially(matching_fft: np.ndarray, config: Config) -> np.ndarray:
    grid_linear = config.internal_sample_rate * 0.5 * np.linspace(0, 1, config.fft_size // 2 + 1)

    grid_logarithmic = (
        config.internal_sample_rate
        * 0.5
        * np.logspace(
            np.log10(4 / config.fft_size),
            0,
            (config.fft_size // 2) * config.lin_log_oversampling + 1,
        )
    )

    interpolator = interpolate.make_interp_spline(grid_linear, matching_fft, k=3)
    matching_fft_log = interpolator(grid_logarithmic)

    matching_fft_log_filtered = smooth_lowess(
        matching_fft_log, config.lowess_frac, config.lowess_it, config.lowess_delta
    )

    interpolator = interpolate.make_interp_spline(grid_logarithmic, matching_fft_log_filtered, k=3)
    matching_fft_filtered = interpolator(grid_linear)

    matching_fft_filtered[0] = 0
    matching_fft_filtered[1] = matching_fft[1]

    return matching_fft_filtered


def get_fir(
    target_loudest_pieces: np.ndarray,
    reference_average_fft: np.ndarray,
    name: str,
    config: Config,
) -> np.ndarray:
    """Measure the target spectrum and design a matching filter for one channel."""
    spectrum = average_fft(target_loudest_pieces, config.internal_sample_rate, config.fft_size)
    return fir_from_spectrum(spectrum, reference_average_fft, name, config)


def fir_from_spectrum(
    target_average_fft: np.ndarray,
    reference_average_fft: np.ndarray,
    name: str,
    config: Config,
) -> np.ndarray:
    """Design a matching FIR filter from the target and reference magnitude spectra."""
    debug(f"Calculating the {name} FIR for the matching EQ...")

    if name == "mid":
        # The signal can fall entirely outside the FFT windows
        if not target_average_fft.any():
            raise ModuleError(Code.ERROR_TARGET_HAS_NO_SIGNAL)
        if not reference_average_fft.any():
            raise ModuleError(Code.ERROR_REFERENCE_HAS_NO_SIGNAL)

    matching_fft = reference_average_fft / np.maximum(config.min_value, target_average_fft)
    if config.eq_strength != 1.0:
        # For a mono reference, zero raised to any positive power would collapse stereo immediately
        if not reference_average_fft.any():
            matching_fft.fill(1.0 - config.eq_strength)
        else:
            np.power(matching_fft, config.eq_strength, out=matching_fft)

    matching_fft_filtered = __smooth_exponentially(matching_fft, config)

    fir = np.fft.irfft(matching_fft_filtered)
    fir = np.fft.ifftshift(fir) * signal.windows.hann(len(fir))

    return fir


# Matching a wide reference can amplify noise in a nearly silent side channel
WIDENING_BEFORE_DB = -60.0
WIDENING_AFTER_DB = -30.0


def __ratio_db(side: np.ndarray, mid: np.ndarray) -> float | None:
    side_rms, mid_rms = rms(side), rms(mid)
    if side_rms == 0 or mid_rms == 0:
        return None
    return 20 * np.log10(side_rms / mid_rms)


def __warn_on_stereo_widening(
    target_mid: np.ndarray, target_side: np.ndarray, result_mid: np.ndarray, result_side: np.ndarray
) -> None:
    # Compare the same audio before and after EQ, before the limiter changes the ratio
    before = __ratio_db(target_side, target_mid)
    if before is None or before >= WIDENING_BEFORE_DB:
        return
    after = __ratio_db(result_side, result_mid)
    if after is not None and after > WIDENING_AFTER_DB:
        warning(Code.WARNING_STEREO_WIDENING)


def convolve(
    target_mid: np.ndarray,
    mid_fir: np.ndarray,
    target_side: np.ndarray,
    side_fir: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    """Filter mid and side independently and return the stereo mix and filtered mid."""
    debug("Convolving the TARGET audio with calculated FIRs...")
    timer = time()
    result_mid = signal.oaconvolve(target_mid, mid_fir, "same")
    result_side = signal.oaconvolve(target_side, side_fir, "same")
    __warn_on_stereo_widening(target_mid, target_side, result_mid, result_side)
    debug(f"The convolution is done in {time() - timer:.2f} seconds")

    debug("Converting MS to LR...")
    result = ms_to_lr(result_mid, result_side)

    return result, result_mid
