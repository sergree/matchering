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

"""Describe the EQ, level changes, and outputs of a mastering run."""

import math
import os
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

from .loudness import integrated_lufs, true_peak_db
from .results import LIMITED, NORMALIZED, Result
from .stages import _Details


def db(value: float) -> float:
    """Convert a positive linear amplitude ratio to decibels."""
    return 20 * math.log10(value)


def _number(value: float | None) -> float | None:
    # JSON has no infinity or NaN
    if value is None or not math.isfinite(value):
        return None
    return float(value)


def _curve(values: np.ndarray) -> list[float | None] | None:
    if not np.isfinite(values).any():
        return None
    return [_number(float(value)) for value in values]


@dataclass(frozen=True)
class Loudness:
    """Integrated loudness in LUFS and estimated true peak in dBTP.

    ``integrated_lufs`` is ``None`` for clips shorter than 400 ms or too
    quiet to pass the gate. ``true_peak_db`` is ``None`` for digital silence.
    """

    integrated_lufs: float | None
    true_peak_db: float | None

    def to_dict(self) -> dict[str, float | None]:
        """Return both measurements with unavailable values set to ``None``."""
        return {"integrated_lufs": _number(self.integrated_lufs), "true_peak_db": _number(self.true_peak_db)}


def measure(array: np.ndarray, sample_rate: int) -> Loudness:
    """Measure integrated loudness and true peak on the same samples."""
    return Loudness(integrated_lufs(array, sample_rate), true_peak_db(array, sample_rate))


@dataclass(frozen=True)
class EqReport:
    """Frequency response of the final mid and side filters.

    ``mid_db`` and ``side_db`` give the gain at each point in ``frequencies_hz``,
    from DC to Nyquist. A zero response is negative infinity in dB.
    When ``bypassed`` is true, both curves are flat at 0 dB.
    """

    frequencies_hz: np.ndarray
    mid_db: np.ndarray
    side_db: np.ndarray
    bypassed: bool = False


@dataclass(frozen=True)
class LevelsReport:
    """Gain applied at each stage, in dB.

    ``match_db`` is the initial level match. ``corrections_db`` contains
    one entry per RMS correction. ``reference_db`` compensates for
    reference normalization after limiting.
    """

    match_db: float
    corrections_db: tuple[float, ...]
    reference_db: float


@dataclass(frozen=True)
class LimiterReport:
    """Peak gain reduction in dB across the track.

    ``reduction_db`` is zero if the limiter left the gain at unity and
    infinite if the gain reached zero.
    """

    reduction_db: float


@dataclass(frozen=True)
class ResultReport:
    """Output path, encoding, processing choices, and optional loudness.

    ``gain_db`` sums the constant gains applied to this variant. It excludes
    EQ and the time-varying limiter gain. ``normalize`` and ``dither`` reflect
    what was applied to this output. ``loudness`` is measured before export.
    """

    file: str | os.PathLike[str]
    subtype: str
    use_limiter: bool
    normalize: bool
    gain_db: float
    loudness: Loudness | None
    dither: bool = False


@dataclass(frozen=True)
class Report:
    """Measurements and processing decisions from one call to ``process``.

    Attributes
    ----------
    eq : EqReport
        Mid and side EQ responses in dB on a shared frequency grid.
    levels : LevelsReport
        Initial gain, RMS corrections, and reference compensation in dB.
    limiter : LimiterReport or None
        Maximum gain reduction, or ``None`` if no output used the limiter.
    target : Loudness or None
        Integrated loudness and true peak of the prepared input when
        ``measure_loudness=True``.
    results : tuple of ResultReport
        One entry per requested master, in order, excluding previews.
        Outputs that differ only in encoding share the same measurements.

    Examples
    --------
    >>> import json
    >>> import matchering as mg
    >>> report = mg.process("mix.wav", "reference.wav", [mg.pcm16("for-json.wav")])
    >>> report.results[0].subtype
    'PCM_16'
    >>> text = json.dumps(report.to_dict(), allow_nan=False)
    """

    eq: EqReport
    levels: LevelsReport
    limiter: LimiterReport | None
    target: Loudness | None
    results: tuple[ResultReport, ...]

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-ready copy with paths as strings and arrays as lists.

        Non-finite measurements become ``None`` (``null`` in JSON). A wholly
        muted channel has a single ``None`` in place of its EQ curve.
        """
        eq = {"frequencies_hz": self.eq.frequencies_hz.tolist(), "mid_db": _curve(self.eq.mid_db)}
        eq["side_db"] = _curve(self.eq.side_db)
        eq["bypassed"] = self.eq.bypassed
        return {
            "eq": eq,
            "levels": {
                "match_db": _number(self.levels.match_db),
                "corrections_db": [_number(value) for value in self.levels.corrections_db],
                "reference_db": _number(self.levels.reference_db),
            },
            "limiter": None if self.limiter is None else {"reduction_db": _number(self.limiter.reduction_db)},
            "target": None if self.target is None else self.target.to_dict(),
            "results": [
                {
                    "file": str(item.file),
                    "subtype": item.subtype,
                    "use_limiter": item.use_limiter,
                    "normalize": item.normalize,
                    "dither": item.dither,
                    "gain_db": _number(item.gain_db),
                    "loudness": None if item.loudness is None else item.loudness.to_dict(),
                }
                for item in self.results
            ],
        }


def response_db(fir: np.ndarray) -> np.ndarray:
    # A muted channel has a gain of -inf dB, represented by null in JSON
    """Return the one-sided magnitude response of a real FIR filter in dB."""
    with np.errstate(divide="ignore"):
        return 20 * np.log10(np.abs(np.fft.rfft(fir)))


def build_report(
    results: Sequence[Result],
    details: _Details,
    fft_size: int,
    internal_sample_rate: int,
    loudness: dict[str, Loudness],
    target: Loudness | None,
) -> Report:
    """Combine shared processing measurements with the settings of each output."""
    frequencies = np.fft.rfftfreq(fft_size, 1 / internal_sample_rate)
    if details.fir_mid is None or details.fir_side is None:
        flat = np.zeros_like(frequencies)
        eq = EqReport(frequencies, flat, flat.copy(), bypassed=True)
    else:
        eq = EqReport(frequencies, response_db(details.fir_mid), response_db(details.fir_side))

    corrections = tuple(db(value) for value in details.corrections)
    levels = LevelsReport(db(details.match), corrections, db(details.reference))
    limiter = None
    if details.limiter is not None:
        limiter = LimiterReport(-db(details.limiter) if details.limiter > 0 else math.inf)

    reports = []
    for result in results:
        gain = levels.match_db + sum(corrections)
        variant = result._variant
        if variant == LIMITED:
            gain += levels.reference_db
        elif variant == NORMALIZED:
            assert details.normalization is not None
            # The divisor of normalize() is not the gain it applies
            gain -= db(details.normalization)
        reports.append(
            ResultReport(
                result.file,
                result.subtype,
                result.use_limiter,
                variant == NORMALIZED,
                gain,
                loudness.get(variant),
                result.dithered,
            )
        )
    return Report(eq, levels, limiter, target, tuple(reports))
