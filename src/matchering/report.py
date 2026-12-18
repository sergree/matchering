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
import os
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

from .loudness import integrated_lufs, true_peak_db
from .results import Result
from .stages import _Details

# Different bit depths of the same master share one loudness measurement
LIMITED, PLAIN, NORMALIZED = "limited", "plain", "normalized"


def db(value: float) -> float:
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
    integrated_lufs: float | None
    true_peak_db: float | None

    def to_dict(self) -> dict[str, float | None]:
        return {"integrated_lufs": _number(self.integrated_lufs), "true_peak_db": _number(self.true_peak_db)}


def measure(array: np.ndarray, sample_rate: int) -> Loudness:
    return Loudness(integrated_lufs(array, sample_rate), true_peak_db(array, sample_rate))


@dataclass(frozen=True)
class EqReport:
    frequencies_hz: np.ndarray
    mid_db: np.ndarray
    side_db: np.ndarray
    bypassed: bool = False


@dataclass(frozen=True)
class LevelsReport:
    match_db: float
    corrections_db: tuple[float, ...]
    reference_db: float


@dataclass(frozen=True)
class LimiterReport:
    reduction_db: float


@dataclass(frozen=True)
class ResultReport:
    file: str | os.PathLike[str]
    subtype: str
    use_limiter: bool
    normalize: bool
    gain_db: float
    loudness: Loudness | None
    dither: bool = False


@dataclass(frozen=True)
class Report:
    eq: EqReport
    levels: LevelsReport
    limiter: LimiterReport | None
    target: Loudness | None
    results: tuple[ResultReport, ...]

    def to_dict(self) -> dict[str, Any]:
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
    frequencies = np.fft.rfftfreq(fft_size, 1 / internal_sample_rate)
    if details.fir_mid is None or details.fir_side is None:
        flat = np.zeros_like(frequencies)
        eq = EqReport(frequencies, flat, flat, bypassed=True)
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
        if result.use_limiter:
            variant = LIMITED
            gain += levels.reference_db
        elif result.normalize:
            variant = NORMALIZED
            assert details.normalization is not None
            # The divisor of normalize() is not the gain it applies
            gain -= db(details.normalization)
        else:
            variant = PLAIN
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
