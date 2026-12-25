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

import inspect
from importlib import import_module
from types import ModuleType

import pytest

import matchering
import matchering_lowess
import matchering_resampler
from matchering import (
    Code,
    Config,
    ConfigError,
    LimiterConfig,
    ModuleError,
    Profile,
    Report,
    Result,
    analyze,
    check,
    load,
    log,
    pcm16,
    pcm24,
    process,
)
from matchering.log.explanations import get_explanation_handler

PUBLIC_NAMES = [
    "Code",
    "Config",
    "ConfigError",
    "LimiterConfig",
    "ModuleError",
    "Profile",
    "Report",
    "Result",
    "analyze",
    "check",
    "load",
    "log",
    "pcm16",
    "pcm24",
    "process",
]

OLD_PATHS = [
    pytest.param("matchering", "process", id="process"),
    pytest.param("matchering", "Config", id="Config"),
    pytest.param("matchering", "Result", id="Result"),
    pytest.param("matchering", "pcm16", id="pcm16"),
    pytest.param("matchering", "pcm24", id="pcm24"),
    pytest.param("matchering", "load", id="load"),
    pytest.param("matchering", "check", id="check"),
    pytest.param("matchering", "log", id="log"),
    pytest.param("matchering", "LimiterConfig", id="LimiterConfig"),
    pytest.param("matchering", "ConfigError", id="ConfigError"),
    pytest.param("matchering", "ModuleError", id="ModuleError"),
    pytest.param("matchering", "Code", id="Code"),
    pytest.param("matchering.stages", "main", id="stages.main"),
    pytest.param("matchering.defaults", "Config", id="defaults.Config"),
    pytest.param("matchering.defaults", "LimiterConfig", id="defaults.LimiterConfig"),
    pytest.param("matchering.log", "Code", id="log.Code"),
    pytest.param("matchering.log.handlers", "set_handlers", id="log.handlers.set_handlers"),
    pytest.param("matchering.log.exceptions", "ModuleError", id="log.exceptions.ModuleError"),
    pytest.param("matchering.dsp", None, id="import-matchering.dsp"),
    pytest.param("matchering.limiter", None, id="import-matchering.limiter"),
    pytest.param("matchering.utils", None, id="import-matchering.utils"),
    pytest.param("matchering.stage_helpers.match_levels", None, id="import-matchering.stage_helpers.match_levels"),
]

EMPTY = inspect.Parameter.empty
SIGNATURES = [
    pytest.param(
        process,
        [
            ("target", EMPTY),
            ("reference", EMPTY),
            ("results", EMPTY),
            ("config", None),
            ("preview_target", None),
            ("preview_result", None),
            ("reference_weights_levels", None),
            ("reference_weights_frequencies", None),
            ("measure_loudness", False),
        ],
        id="process",
    ),
    pytest.param(
        analyze,
        [
            ("reference", EMPTY),
            ("config", None),
            ("reference_weights_levels", None),
            ("reference_weights_frequencies", None),
        ],
        id="analyze",
    ),
    pytest.param(
        load,
        [("file", EMPTY), ("file_type", EMPTY), ("temp_folder", EMPTY)],
        id="load",
    ),
    pytest.param(
        check,
        [("array", EMPTY), ("sample_rate", EMPTY), ("config", EMPTY), ("name", EMPTY)],
        id="check",
    ),
    pytest.param(
        log,
        [
            ("default_handler", None),
            ("warning_handler", None),
            ("info_handler", None),
            ("debug_handler", None),
            ("show_codes", False),
        ],
        id="log",
    ),
    pytest.param(
        Result.__init__,
        [
            ("self", EMPTY),
            ("file", EMPTY),
            ("subtype", EMPTY),
            ("use_limiter", True),
            ("normalize", True),
            ("dither", True),
        ],
        id="Result",
    ),
    pytest.param(pcm16, [("file", EMPTY), ("dither", True)], id="pcm16"),
    pytest.param(pcm24, [("file", EMPTY), ("dither", True)], id="pcm24"),
]

CONFIG_DEFAULTS = {
    "internal_sample_rate": 44100,
    "max_length": 15 * 60,
    "threshold": (2**15 - 61) / 2**15,
    "min_value": 1e-6,
    "max_piece_size": 15 * 44100,
    "fft_size": 4096,
    "lin_log_oversampling": 4,
    "rms_correction_steps": 4,
    "clipping_samples_threshold": 8,
    "limited_samples_threshold": 128,
    "allow_equality": False,
    "lowess_frac": 0.0375,
    "lowess_it": 0,
    "lowess_delta": 0.001,
    "preview_size": 30 * 44100,
    "preview_analysis_step": 5 * 44100,
    "preview_fade_size": 44100,
    "preview_fade_coefficient": 8,
    "temp_folder": None,
    "eq_strength": 1.0,
}

LIMITER_DEFAULTS = {
    "attack": 1,
    "hold": 1,
    "release": 3000,
    "attack_filter_coefficient": -2,
    "hold_filter_order": 1,
    "hold_filter_coefficient": 7,
    "release_filter_order": 1,
    "release_filter_coefficient": 800,
}

CODES = {
    "INFO_UPLOADING": 2001,
    "INFO_WAITING": 2002,
    "INFO_LOADING": 2003,
    "INFO_MATCHING_LEVELS": 2004,
    "INFO_MATCHING_FREQS": 2005,
    "INFO_CORRECTING_LEVELS": 2006,
    "INFO_FINALIZING": 2007,
    "INFO_EXPORTING": 2008,
    "INFO_MAKING_PREVIEWS": 2009,
    "INFO_COMPLETED": 2010,
    "INFO_TARGET_IS_MONO": 2101,
    "INFO_REFERENCE_IS_MONO": 2201,
    "INFO_REFERENCE_IS_RESAMPLED": 2202,
    "INFO_REFERENCE_IS_LOSSY": 2203,
    "WARNING_TARGET_IS_CLIPPING": 3001,
    "WARNING_TARGET_LIMITER_IS_APPLIED": 3002,
    "WARNING_TARGET_IS_RESAMPLED": 3003,
    "WARNING_TARGET_IS_LOSSY": 3004,
    "WARNING_STEREO_WIDENING": 3005,
    "ERROR_TARGET_LOADING": 4001,
    "ERROR_TARGET_LENGTH_IS_EXCEEDED": 4002,
    "ERROR_TARGET_LENGTH_IS_TOO_SMALL": 4003,
    "ERROR_TARGET_NUM_OF_CHANNELS_IS_EXCEEDED": 4004,
    "ERROR_TARGET_EQUALS_REFERENCE": 4005,
    "ERROR_TARGET_HAS_NO_SIGNAL": 4006,
    "ERROR_REFERENCE_LOADING": 4101,
    "ERROR_REFERENCE_LENGTH_LENGTH_IS_EXCEEDED": 4102,
    "ERROR_REFERENCE_LENGTH_LENGTH_TOO_SMALL": 4103,
    "ERROR_REFERENCE_NUM_OF_CHANNELS_IS_EXCEEDED": 4104,
    "ERROR_REFERENCE_WEIGHTS": 4105,
    "ERROR_REFERENCE_IS_MISSING": 4106,
    "ERROR_REFERENCE_PROFILE_IS_DAMAGED": 4107,
    "ERROR_REFERENCE_PROFILE_DOES_NOT_MATCH": 4108,
    "ERROR_REFERENCE_HAS_NO_SIGNAL": 4109,
    "ERROR_UNKNOWN": 4201,
    "ERROR_VALIDATION": 4202,
    "ERROR_OUTPUT_EXCEEDS_FULL_SCALE": 4203,
}

TEXTS = {
    2001: "Uploading files",
    2002: "Queued for processing",
    2003: "Loading and analysis",
    2004: "Matching levels",
    2005: "Matching frequencies",
    2006: "Correcting levels",
    2007: "Final processing and saving",
    2008: "Exporting various audio formats",
    2009: "Making previews",
    2010: "The task is completed",
    2101: "The TARGET audio is mono. Converting it to stereo...",
    2201: "The REFERENCE audio is mono. Converting it to stereo...",
    2202: "The REFERENCE audio was resampled",
    2203: "Presumably the REFERENCE audio format is lossy",
    3001: "Audio clipping is detected in the TARGET file. It is highly recommended to use the non-clipping version",
    3002: "The applied limiter is detected in the TARGET file. "
    "It is highly recommended to use the version without a limiter",
    3003: "The TARGET audio sample rate and internal sample rate were different. The TARGET audio was resampled",
    3004: "Presumably the TARGET audio format is lossy. "
    "It is highly recommended to use lossless audio formats (WAV, FLAC, AIFF)",
    3005: "Stereo widening may amplify background noise. If you hear unwanted noise, try lowering EQ strength",
    4001: "Audio stream error in the TARGET file",
    4002: "Track length is exceeded in the TARGET file",
    4003: "The track length is too small in the TARGET file",
    4004: "The number of channels exceeded in the TARGET file",
    4005: "The TARGET and REFERENCE files are the same. They must be different so that Matchering makes sense",
    4006: "The TARGET has no usable signal when mixed to mono",
    4101: "Audio stream error in the REFERENCE file",
    4102: "Track length is exceeded in the REFERENCE file",
    4103: "The track length is too small in the REFERENCE file",
    4104: "The number of channels exceeded in the REFERENCE file",
    4105: "Invalid reference weights. Use one non-negative weight per reference, with a positive sum",
    4106: "Missing or invalid REFERENCE. Use audio files for analyze() and audio files or profiles for process()",
    4107: "The REFERENCE profile is missing, invalid, or in an unsupported format",
    4108: "The REFERENCE profile uses a different sample rate or FFT size",
    4109: "The REFERENCE has no usable signal when mixed to mono",
    4201: "Unknown error",
    4202: "Validation failed! Please let the developers know about this error!",
    4203: "Output exceeds 0 dBFS. Enable peak normalization or export a 32-bit float WAV",
}


def test_public_names_are_unchanged() -> None:
    names = [
        name
        for name, value in vars(matchering).items()
        if not name.startswith("_") and not isinstance(value, ModuleType)
    ]
    assert sorted(names) == PUBLIC_NAMES


def test_standalone_packages_export_documented_functions() -> None:
    # Ruff skips D103 in private modules, even for functions re-exported at the package root
    assert matchering_lowess.smooth.__doc__
    assert matchering_resampler.resample.__doc__


def test_version_is_available() -> None:
    assert matchering.__version__


@pytest.mark.parametrize(("module", "attribute"), OLD_PATHS)
def test_old_import_paths_still_work(module: str, attribute: str | None) -> None:
    imported = import_module(module)
    if attribute is not None:
        assert getattr(imported, attribute) is not None


def test_root_names_are_the_same_objects() -> None:
    assert process is import_module("matchering.core").process
    assert log is import_module("matchering.log.handlers").set_handlers
    assert ModuleError is import_module("matchering.log.exceptions").ModuleError
    assert Code is import_module("matchering.log").Code
    assert Config is import_module("matchering.defaults").Config
    assert LimiterConfig is import_module("matchering.defaults").LimiterConfig
    assert ConfigError is import_module("matchering.defaults").ConfigError
    assert analyze is import_module("matchering.core").analyze
    assert Profile is import_module("matchering.profile").Profile
    assert Report is import_module("matchering.report").Report
    assert import_module("matchering.stages").main is import_module("matchering.core").main


def parameters(function) -> list[tuple[str, object]]:
    return [(parameter.name, parameter.default) for parameter in inspect.signature(function).parameters.values()]


@pytest.mark.parametrize(("function", "expected"), SIGNATURES)
def test_signature_is_unchanged(function, expected: list[tuple[str, object]]) -> None:
    assert parameters(function) == expected
    for parameter in inspect.signature(function).parameters.values():
        if parameter.name != "self":
            assert parameter.kind is inspect.Parameter.POSITIONAL_OR_KEYWORD


def test_config_defaults_are_unchanged() -> None:
    config = Config()
    assert {name: value for name, value in vars(config).items() if name != "limiter"} == CONFIG_DEFAULTS
    assert isinstance(config.limiter, LimiterConfig)
    assert vars(config.limiter) == LIMITER_DEFAULTS


def test_each_config_has_its_own_limiter() -> None:
    limiter = LimiterConfig()
    assert Config().limiter is not Config().limiter
    assert Config(limiter=limiter).limiter is limiter


def test_codes_are_unchanged() -> None:
    assert {code.name: code.value for code in Code} == CODES


def test_code_texts_are_unchanged() -> None:
    explain = get_explanation_handler()
    assert {code: explain(code) for code in Code} == TEXTS


def test_texts_can_be_shown_with_their_codes() -> None:
    explain = get_explanation_handler(show_codes=True)
    assert {code: explain(code) for code in Code} == {number: f"{number}: {text}" for number, text in TEXTS.items()}


@pytest.mark.parametrize("code", list(Code))
def test_module_error_exposes_its_code_and_message(code: Code) -> None:
    error = ModuleError(code)
    assert error.code is code
    assert error.message == TEXTS[code.value]
    assert error.args == (f"{code.value}: {TEXTS[code.value]}",)
    assert str(error) == f"{code.value}: {TEXTS[code.value]}"
