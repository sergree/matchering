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

"""Store reference measurements and weights in a portable JSON profile."""

import json
import math
import os
import sys
from dataclasses import dataclass
from typing import Any, Self, TypeGuard, cast

import numpy as np

from .defaults import Config
from .loader import _decode_path
from .log import Code, ModuleError, debug
from .stage_helpers import ReferenceAnalysis

PROFILE_EXTENSION = ".mgprofile"
FORMAT_VERSION = 1
FIELDS = frozenset(
    {
        "format_version",
        "matchering_version",
        "internal_sample_rate",
        "fft_size",
        "max_piece_size",
        "threshold",
        "reference_weights_levels",
        "reference_weights_frequencies",
        "references",
    }
)
ANALYSIS_FIELDS = frozenset({"final_amplitude_coefficient", "match_rms", "mid_average_fft", "side_average_fft"})


def _is_number(value: object) -> TypeGuard[float]:
    # bool is a subclass of int
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _is_non_negative(value: object) -> bool:
    return _is_number(value) and math.isfinite(value) and value >= 0


def _check_values(
    analyses: tuple[ReferenceAnalysis, ...],
    reference_weights_levels: tuple[float, ...] | None,
    reference_weights_frequencies: tuple[float, ...] | None,
    internal_sample_rate: int,
    fft_size: int,
    max_piece_size: float,
    threshold: float,
) -> None:
    for value in (internal_sample_rate, fft_size):
        if type(value) is not int or value <= 0:
            raise ValueError(f"{value} is not a positive integer")
    if fft_size < 2 or fft_size & (fft_size - 1):
        raise ValueError("fft_size must be a power of two greater than one")
    if not _is_non_negative(max_piece_size) or max_piece_size <= fft_size:
        raise ValueError(f"max_piece_size is {max_piece_size}")
    if not _is_number(threshold) or not 0 < threshold < 1:
        raise ValueError(f"threshold is {threshold}")
    if not analyses:
        raise ValueError("the profile has no references")

    for name, weights in (("levels", reference_weights_levels), ("frequencies", reference_weights_frequencies)):
        if weights is None:
            continue
        valid = len(weights) == len(analyses)
        valid = valid and all(_is_non_negative(weight) for weight in weights)
        valid = valid and 0 < sum(weights) < math.inf
        if not valid:
            raise ValueError(f"the {name} weights are {weights}")

    bins = fft_size // 2 + 1
    for analysis in analyses:
        # This coefficient undoes a boost after limiting, so it must never exceed one
        if not _is_number(analysis.final_amplitude_coefficient) or not 0 < analysis.final_amplitude_coefficient <= 1:
            raise ValueError(f"an amplitude coefficient is {analysis.final_amplitude_coefficient}")
        if not _is_non_negative(analysis.match_rms) or analysis.match_rms == 0:
            raise ValueError(f"a match RMS is {analysis.match_rms}")
        for spectrum in (analysis.mid_average_fft, analysis.side_average_fft):
            if spectrum.dtype != np.float64 or spectrum.shape != (bins,):
                raise ValueError(f"a reference spectrum has {spectrum.shape} values instead of {bins}")
            if not np.isfinite(spectrum).all() or not (spectrum >= 0).all():
                raise ValueError("a reference spectrum holds a negative or non-finite value")


def _snapshot(analysis: ReferenceAnalysis) -> ReferenceAnalysis:
    # Frozen dataclasses alone cannot prevent edits to the underlying NumPy arrays
    mid = analysis.mid_average_fft.copy()
    side = analysis.side_average_fft.copy()
    mid.flags.writeable = side.flags.writeable = False
    # Python's sum() can round native floats differently from NumPy scalars
    match_rms = cast("float", np.float64(analysis.match_rms))
    return ReferenceAnalysis(analysis.final_amplitude_coefficient, match_rms, mid, side)


@dataclass(frozen=True, repr=False)
class Profile:
    """Reusable analysis of one or more reference tracks.

    Create a profile with ``analyze`` or read one with ``Profile.load``.
    Pass it directly to ``process`` as a reference. A profile stores no
    audio, so the original tracks can stay on the shelf.

    Attributes
    ----------
    analyses : tuple of ReferenceAnalysis
        Level measurements and read-only mid and side spectra per track.
    reference_weights_levels : tuple or None
        Original level weights, or ``None`` for equal weights.
    reference_weights_frequencies : tuple or None
        Original EQ weights, or ``None`` for equal weights. Both sets
        are normalized only when used.
    internal_sample_rate : int
        Analysis rate in Hz. Must match the processing rate.
    fft_size : int
        FFT window length in samples. Must match the processing window.
    max_piece_size : float
        Upper bound on the analysis piece length in frames.
    threshold : float
        Linear peak threshold used during analysis.
    matchering_version : str
        Version that created the profile. File compatibility depends on
        the profile format version.
    """

    analyses: tuple[ReferenceAnalysis, ...]
    reference_weights_levels: tuple[float, ...] | None
    reference_weights_frequencies: tuple[float, ...] | None
    internal_sample_rate: int
    fft_size: int
    max_piece_size: float
    threshold: float
    matchering_version: str

    def __post_init__(self) -> None:
        """Validate the analysis and keep a read-only copy of each spectrum."""
        try:
            if not isinstance(self.matchering_version, str):
                raise ValueError("matchering_version must be a string")
            analyses = tuple(self.analyses)
            levels = self.reference_weights_levels
            frequencies = self.reference_weights_frequencies
            # Preserve integer weights until the one normalization step
            levels = None if levels is None else tuple(levels)
            frequencies = None if frequencies is None else tuple(frequencies)
            _check_values(
                analyses,
                levels,
                frequencies,
                self.internal_sample_rate,
                self.fft_size,
                self.max_piece_size,
                self.threshold,
            )
        except (ValueError, TypeError, AttributeError, OverflowError) as error:
            raise ModuleError(Code.ERROR_REFERENCE_PROFILE_IS_DAMAGED) from error
        object.__setattr__(self, "analyses", tuple(_snapshot(item) for item in analyses))
        object.__setattr__(self, "reference_weights_levels", levels)
        object.__setattr__(self, "reference_weights_frequencies", frequencies)

    def __repr__(self) -> str:
        """Summarize the reference count, sample rate, and FFT size."""
        count = len(self.analyses)
        unit = "reference" if count == 1 else "references"
        return f"{type(self).__name__}({count} {unit}, {self.internal_sample_rate} Hz, fft_size={self.fft_size})"

    def validate(self, config: Config) -> None:
        """Check the profile against the settings for a mix.

        ``process`` runs this check automatically. Call it yourself to catch
        an incompatible profile before loading any audio.

        Parameters
        ----------
        config : Config
            Settings you plan to pass to ``process``.

        Raises
        ------
        ModuleError
            If the sample rate or FFT size differs (4108), or if a stored
            measurement is outside the numeric range for these settings (4107).
        """
        if self.internal_sample_rate != config.internal_sample_rate or self.fft_size != config.fft_size:
            debug(
                f"The profile was made for {self.internal_sample_rate} Hz and fft_size {self.fft_size}, "
                f"the settings are {config.internal_sample_rate} Hz and fft_size {config.fft_size}"
            )
            raise ModuleError(Code.ERROR_REFERENCE_PROFILE_DOES_NOT_MATCH)

        # A nonzero RMS must come from a representable mean square
        min_rms = math.sqrt(math.ulp(0.0))
        max_rms = math.sqrt(sys.float_info.max)
        max_bin = sys.float_info.max * config.min_value
        for analysis in self.analyses:
            if (
                not min_rms <= analysis.match_rms <= max_rms
                or analysis.mid_average_fft.max() > max_bin
                or analysis.side_average_fft.max() > max_bin
            ):
                raise ModuleError(Code.ERROR_REFERENCE_PROFILE_IS_DAMAGED)

    def save(self, file: str | os.PathLike[str]) -> None:
        """Write the profile as UTF-8 JSON, replacing any existing file.

        The path must end in ``.mgprofile`` or this raises ``ValueError``.
        Missing parent directories are created automatically.
        """
        if not os.fsdecode(file).lower().endswith(PROFILE_EXTENSION):
            raise ValueError(f"Cannot save the profile to '{file}': the file name must end with {PROFILE_EXTENSION}")
        folder = os.path.dirname(os.fsdecode(file))
        if folder:
            os.makedirs(folder, exist_ok=True)
        data = {
            "format_version": FORMAT_VERSION,
            "matchering_version": self.matchering_version,
            "internal_sample_rate": self.internal_sample_rate,
            "fft_size": self.fft_size,
            "max_piece_size": self.max_piece_size,
            "threshold": self.threshold,
            "reference_weights_levels": self.reference_weights_levels,
            "reference_weights_frequencies": self.reference_weights_frequencies,
            "references": [
                {
                    "final_amplitude_coefficient": analysis.final_amplitude_coefficient,
                    "match_rms": analysis.match_rms,
                    "mid_average_fft": analysis.mid_average_fft.tolist(),
                    "side_average_fft": analysis.side_average_fft.tolist(),
                }
                for analysis in self.analyses
            ],
        }
        with open(file, "w", encoding="utf-8", newline="\n") as stream:
            # A NaN or an infinity would be saved as a number JSON does not have
            json.dump(data, stream, allow_nan=False)

    @classmethod
    def load(cls, file: str | os.PathLike[str] | bytes) -> Self:
        """Read a profile from a file and validate its measurements.

        Raise ``ModuleError`` (4107) if the file is missing, invalid, or uses
        an unsupported format version. Use ``validate`` to check the profile
        against your processing settings.
        """
        try:
            if isinstance(file, bytes):
                file = _decode_path(file)
            with open(file, encoding="utf-8") as stream:
                data = json.load(stream)
            profile = cls(**_parse(data))
        except (OSError, ValueError, TypeError, AttributeError, KeyError, OverflowError, RecursionError) as error:
            debug(f"Cannot load the profile '{file}': {error}")
            raise ModuleError(Code.ERROR_REFERENCE_PROFILE_IS_DAMAGED) from None
        return profile


def _spectrum(values: object, fft_size: int) -> np.ndarray:
    bins = fft_size // 2 + 1
    if not isinstance(values, list) or len(values) != bins or not all(_is_number(value) for value in values):
        raise ValueError("a reference spectrum is not a list of numbers")
    return np.asarray(values, dtype=np.float64)


def _weights(values: object) -> tuple[float, ...] | None:
    if values is None:
        return None
    if not isinstance(values, list) or not all(_is_number(value) for value in values):
        raise ValueError("the weights are not a list of numbers")
    return tuple(values)


def _parse(data: object) -> dict[str, Any]:
    if not isinstance(data, dict) or set(data) != FIELDS:
        raise ValueError("the file does not hold the fields of a profile")
    if type(data["format_version"]) is not int or data["format_version"] != FORMAT_VERSION:
        raise ValueError(f"format version {data['format_version']} is not supported")
    if not isinstance(data["matchering_version"], str):
        raise ValueError("matchering_version is missing")

    fft_size = data["fft_size"]
    references = data["references"]
    if not isinstance(references, list):
        raise ValueError("references is not a list")
    analyses = []
    for item in references:
        if not isinstance(item, dict) or set(item) != ANALYSIS_FIELDS:
            raise ValueError("a reference does not hold the four values of an analysis")
        analyses.append(
            ReferenceAnalysis(
                item["final_amplitude_coefficient"],
                item["match_rms"],
                _spectrum(item["mid_average_fft"], fft_size),
                _spectrum(item["side_average_fft"], fft_size),
            )
        )

    return {
        "analyses": analyses,
        "reference_weights_levels": _weights(data["reference_weights_levels"]),
        "reference_weights_frequencies": _weights(data["reference_weights_frequencies"]),
        "internal_sample_rate": data["internal_sample_rate"],
        "fft_size": fft_size,
        "max_piece_size": data["max_piece_size"],
        "threshold": data["threshold"],
        "matchering_version": data["matchering_version"],
    }
