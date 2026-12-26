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

"""Resolve sample rates and reuse reference analyses across a batch."""

from __future__ import annotations

import io
import logging
import math
import os
import shutil
import subprocess
import traceback
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Literal

import soundfile as sf

from .. import Config, Profile, analyze, check, load
from ..checker import check_equality
from ..defaults import FFT_SIZE_BY_RATE
from ..log import ModuleError
from ..log.handlers import temporary_handlers
from . import FFMPEG_HINT, MP3_SAMPLE_RATES, UsageError
from .console import describe, split_code
from .files import is_profile

if TYPE_CHECKING:
    import argparse
    from collections.abc import Sequence
    from pathlib import Path

    from .console import Interface
    from .files import Track

SAMPLE_RATES = tuple(FFT_SIZE_BY_RATE)


def parse_weights(text: str | None, option: str) -> list[float] | None:
    if text is None:
        return None
    try:
        weights = [float(part) for part in text.split(",")]
    except ValueError:
        raise UsageError(f"{option} needs numbers separated by commas, for example 70,30") from None
    if not all(math.isfinite(value) for value in weights):
        raise UsageError(f"{option} needs finite numbers")
    return weights


def probe_sample_rate(path: Path) -> int | None:
    """Read the sample rate with SoundFile or, if needed, FFmpeg."""
    try:
        return sf.info(path).samplerate
    except (RuntimeError, OSError, ValueError):
        pass
    # One frame is enough, and the loader picks the audio stream the same way
    try:
        done = subprocess.run(
            ["ffmpeg", "-nostdin", "-v", "error", "-i", os.fspath(path), "-frames:a", "1", "-f", "wav", "pipe:1"],
            capture_output=True,
            check=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    try:
        return sf.info(io.BytesIO(done.stdout)).samplerate
    except (RuntimeError, ValueError):
        return None


def track_rate(track: Track, requested: int | Literal["auto"]) -> int:
    """Resolve and validate the output sample rate for one track."""
    rate = requested
    if rate == "auto":
        rate = probe_sample_rate(track.target)
        if rate is None:
            message = f"could not read the sample rate of {track.target}."
            if shutil.which("ffmpeg") is None:
                message += f" {FFMPEG_HINT}"
            raise UsageError(message)
        if rate not in SAMPLE_RATES:
            raise UsageError(
                f"{track.target} is at {rate} Hz. Pass --sample-rate to choose one of "
                + ", ".join(str(item) for item in SAMPLE_RATES)
            )
    if track.results[0].path.suffix.lower() == ".mp3" and rate not in MP3_SAMPLE_RATES:
        raise UsageError(f"MP3 does not support {rate} Hz. Use 32000, 44100 or 48000 Hz with --sample-rate")
    return rate


def prepared_frames(path: Path, sample_rate: int) -> int | None:
    try:
        info = sf.info(path)
    except (RuntimeError, OSError, ValueError):
        # FFmpeg can decode tracks that libsndfile cannot inspect
        return None
    # Match the output length of the resampler used by check()
    return info.frames * sample_rate // info.samplerate


@dataclass
class Analysis:
    """Cached reference analysis for one sample rate and FFT size."""

    profiles: list[Profile] | None = None
    frames: dict[int, int | None] = field(default_factory=dict)
    error: dict[str, Any] | None = None


class References:
    """Tracks and profiles in command-line order."""

    def __init__(self, paths: Sequence[Path], args: argparse.Namespace) -> None:
        self.paths = list(paths)
        self.weights_levels = parse_weights(args.weights_levels, "--weights-levels")
        self.weights_frequencies = parse_weights(args.weights_frequencies, "--weights-frequencies")
        self.analyses: dict[tuple[int, int], Analysis] = {}

    def analyze(self, config: Config) -> Analysis:
        """Prepare the references for the first track that uses these settings."""
        entry = Analysis()
        profiles = []
        for index, path in enumerate(self.paths):
            if is_profile(path):
                profiles.append(Profile.load(path))
                continue
            profiles.append(analyze(path, config))
            entry.frames[index] = prepared_frames(path, config.internal_sample_rate)
        entry.profiles = profiles
        self.analyses[(config.internal_sample_rate, config.fft_size)] = entry
        return entry

    def for_track(self, target: Path, temp_folder: str, config: Config) -> list[Profile | Path]:
        entry = self.analyses.get((config.internal_sample_rate, config.fft_size))
        if entry is None or entry.profiles is None:
            return list(self.paths)
        if config.allow_equality or not entry.frames:
            return list(entry.profiles)

        frames = prepared_frames(target, config.internal_sample_rate)
        checked_target = None
        for index, count in entry.frames.items():
            if count is not None and frames is not None and count != frames:
                continue
            # The cache holds spectra, so equality still requires the original samples
            if checked_target is None:
                checked_target, _ = check(*load(target, "target", temp_folder), config, "target")
            reference, _ = check(*load(self.paths[index], "reference", temp_folder), config, "reference")
            check_equality(checked_target, reference)
            del reference
        return list(entry.profiles)

    def analyze_for(self, config: Config, folder: bool, ui: Interface) -> dict[str, Any] | None:
        """Prepare the references for a batch and return any analysis error."""
        if not folder:
            return None
        key = (config.internal_sample_rate, config.fft_size)
        if key in self.analyses:
            return self.analyses[key].error
        try:
            # Keep the reference analysis out of the track's progress bar
            with temporary_handlers(
                info_handler=lambda text: ui.record(logging.INFO, split_code(text)[1]),
                warning_handler=ui.warning,
                debug_handler=ui.debug,
                show_codes=True,
            ):
                self.analyze(config)
        except ModuleError as error:
            ui.failure(describe(error, None, self.paths, ui.ffmpeg_missing))
            self.analyses[key] = Analysis(error={"code": error.code.value, "message": error.message})
        except Exception as error:
            message = f"could not analyze the references: {type(error).__name__}: {error}"
            lines = [f"error: {message}"]
            if ui.verbose:
                lines.extend(traceback.format_exception(error))
            ui.failure(lines)
            self.analyses[key] = Analysis(error={"code": None, "message": message})
        return self.analyses[key].error
