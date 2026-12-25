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

import dataclasses
import json
import math
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import soundfile as sf

import matchering
import matchering.stages
from matchering import Config, Report, Result
from matchering.report import LimiterReport, Loudness, measure
from matchering.stage_helpers import analyze_levels, normalize_reference

FLOAT = "FLOAT"
PLAIN = (False, False)
NORMALIZED = (False, True)
LIMITED = (True, True)


def rms(array: np.ndarray) -> float:
    return float(np.sqrt(np.mean(np.asarray(array, dtype=np.float64) ** 2)))


def db(value: float) -> float:
    return 20 * math.log10(value)


def results(studio, *specs: tuple[str, str, tuple[bool, bool]]) -> list[Result]:
    return [Result(str(studio.folder / name), subtype, *flags) for name, subtype, flags in specs]


def run(audio, studio, *specs: tuple[str, str, tuple[bool, bool]], **kwargs: Any) -> Report:
    target, reference = kwargs.pop("pair", (audio.target, audio.reference))
    return matchering.process(
        str(target), str(reference), results(studio, *specs), kwargs.pop("config", None), **kwargs
    )


def gains(report: Report) -> list[float]:
    return [item.gain_db for item in report.results]


def test_report_follows_the_results_argument(audio, studio) -> None:
    report = run(
        audio,
        studio,
        ("a.wav", "PCM_16", LIMITED),
        ("b.flac", "PCM_24", LIMITED),
        ("plain.wav", FLOAT, PLAIN),
        ("c.wav", "PCM_16", LIMITED),
        ("norm.wav", FLOAT, NORMALIZED),
        measure_loudness=True,
    )
    assert isinstance(report, Report)
    assert len(report.results) == 5
    for item, (name, subtype, flags) in zip(
        report.results,
        [
            ("a.wav", "PCM_16", LIMITED),
            ("b.flac", "PCM_24", LIMITED),
            ("plain.wav", FLOAT, PLAIN),
            ("c.wav", "PCM_16", LIMITED),
            ("norm.wav", FLOAT, NORMALIZED),
        ],
        strict=True,
    ):
        assert item.file == str(studio.folder / name)
        assert item.subtype == subtype
        assert item.use_limiter == flags[0]
        assert item.normalize == (flags[1] and not flags[0])
    # Two bit depths of one master share the numbers
    assert report.results[0].gain_db == report.results[3].gain_db
    assert report.results[0].loudness is report.results[3].loudness
    assert report.results[0].loudness is not report.results[2].loudness


def test_gains_are_the_ones_the_stages_applied(audio, studio, monkeypatch: pytest.MonkeyPatch) -> None:
    config = Config()
    applied: list[float] = []
    real = matchering.stages.get_rms_c_and_amplify_pair

    def spy(*args: Any, **kwargs: Any):
        coefficient, *rest = real(*args, **kwargs)
        applied.append(coefficient)
        return coefficient, *rest

    # The first call matches levels and the remaining calls apply corrections
    monkeypatch.setattr(matchering.stages, "get_rms_c_and_amplify_pair", spy)
    report = run(
        audio,
        studio,
        ("limited.wav", "PCM_16", LIMITED),
        ("plain.wav", FLOAT, PLAIN),
        ("norm.wav", FLOAT, NORMALIZED),
        config=config,
    )
    limited, plain, normalized = gains(report)
    # The first match moves the loud pieces of the target to the loudness of the reference
    folder = str(studio.folder)
    target = matchering.check(*matchering.load(str(audio.target), "target", folder), config, "target")[0]
    loaded = matchering.check(*matchering.load(str(audio.reference), "reference", folder), config, "reference")[0]
    reference, _ = normalize_reference(loaded, config)
    *_, target_rms, _, _ = analyze_levels(target, "target", config)
    *_, reference_rms, _, _ = analyze_levels(reference, "reference", config)
    assert report.levels.match_db == pytest.approx(db(reference_rms / max(config.min_value, target_rms)), abs=1e-9)
    # Check each reported correction against the gain the stage applied
    assert len(report.levels.corrections_db) == config.rms_correction_steps == len(applied) - 1
    assert report.levels.corrections_db == pytest.approx([db(value) for value in applied[1:]])
    assert plain == pytest.approx(report.levels.match_db + sum(report.levels.corrections_db), abs=1e-9)
    # The reference coefficient follows the limiter
    assert limited == pytest.approx(plain + report.levels.reference_db, abs=1e-9)
    # The normalized master is the plain one divided: its gain is the reciprocal of the divisor
    measured = db(rms(studio.of("norm.wav")) / rms(studio.of("plain.wav")))
    assert normalized - plain == pytest.approx(measured, abs=1e-9)


def sparse(source: Path, folder: Path, floor: float, click: float, samples: int = 8) -> Path:
    """A reference of a short click over a very quiet floor: its level matching leaves a master quiet."""
    data, sample_rate = sf.read(source, always_2d=True)
    data = data * floor / np.abs(data).max()
    data[len(data) // 2 : len(data) // 2 + samples] = click
    path = folder / "sparse.wav"
    sf.write(path, data, sample_rate, subtype=FLOAT)
    return path


def test_normalization_reports_a_gain_above_one_for_a_quiet_master(audio, tmp_path, studio) -> None:
    # The master stays far below the ceiling, so there is nothing to calm down
    pair = (audio.target, sparse(audio.other_reference, tmp_path, 0.02, 0.9))
    report = run(audio, studio, ("plain.wav", "PCM_24", PLAIN), ("norm.wav", FLOAT, NORMALIZED), pair=pair)
    plain, normalized = gains(report)
    assert np.abs(studio.of("plain.wav")).max() < 0.5
    # The divisor is below one, the gain it gives is above one: the signs differ
    assert normalized - plain > 0
    assert normalized - plain == pytest.approx(db(rms(studio.of("norm.wav")) / rms(studio.of("plain.wav"))), abs=1e-9)


def test_limiter_reports_its_deepest_dip(audio, studio) -> None:
    report = run(audio, studio, ("limited.wav", "PCM_16", LIMITED), ("plain.wav", FLOAT, PLAIN))
    assert report.limiter is not None
    with np.errstate(divide="ignore", invalid="ignore"):
        # The reference coefficient follows the limiter, take it out before comparing
        dip = -db((studio.of("limited.wav") / studio.of("plain.wav")).min()) + report.levels.reference_db
    assert report.limiter.reduction_db == pytest.approx(dip, abs=1e-6)
    assert report.limiter.reduction_db > 0


def test_custom_limiter_overshoot_does_not_abort_export(tmp_path, studio) -> None:
    time = np.arange(44100) / 44100
    mid = 0.003 * np.sin(2 * np.pi * 440 * time)
    side = 0.3 * np.sin(2 * np.pi * 1771 * time)
    target, reference = tmp_path / "narrow-mid.wav", tmp_path / "ref.wav"
    sf.write(target, np.column_stack((mid + side, mid - side)), 44100, subtype="DOUBLE")
    sf.write(reference, 0.6 * np.sin(2 * np.pi * 773 * time), 44100, subtype="DOUBLE")
    config = Config(eq_strength=0, limiter=matchering.LimiterConfig(hold_filter_order=2))
    report = matchering.process(
        target, reference, results(studio, ("master.wav", FLOAT, LIMITED), ("plain.wav", FLOAT, PLAIN)), config
    )
    assert report.limiter is not None
    ratio = studio.of("master.wav")[1:, 0] / studio.of("plain.wav")[1:, 0]
    assert ratio.min() < 0
    assert report.limiter.reduction_db == pytest.approx(-db(np.abs(ratio).min()) + report.levels.reference_db)


def test_a_limiter_that_was_not_needed_reports_zero_and_one_not_asked_for_is_absent(audio, tmp_path, studio) -> None:
    pair = (audio.target, sparse(audio.other_reference, tmp_path, 0.02, 0.9))
    calm = run(audio, studio, ("a.wav", "PCM_16", LIMITED), pair=pair)
    assert np.abs(studio.of("a.wav")).max() < Config().threshold
    assert calm.limiter is not None
    assert calm.limiter.reduction_db == 0.0
    absent = run(audio, studio, ("plain.wav", FLOAT, PLAIN), pair=pair)
    assert absent.limiter is None and absent.to_dict()["limiter"] is None


def test_eq_curves_are_the_response_of_the_final_filters(audio, studio, monkeypatch: pytest.MonkeyPatch) -> None:
    filters: dict[str, np.ndarray] = {}
    convolve = matchering.stages.convolve

    def spy(target_mid, mid_fir, target_side, side_fir):
        filters["mid"], filters["side"] = mid_fir.copy(), side_fir.copy()
        return convolve(target_mid, mid_fir, target_side, side_fir)

    monkeypatch.setattr(matchering.stages, "convolve", spy)
    config = Config()
    report = run(audio, studio, ("a.wav", "PCM_16", LIMITED), config=config)
    assert not report.eq.bypassed
    assert report.eq.frequencies_hz.size == config.fft_size // 2 + 1
    assert report.eq.frequencies_hz[0] == 0
    assert report.eq.frequencies_hz[-1] == config.internal_sample_rate / 2
    assert np.array_equal(report.eq.mid_db, 20 * np.log10(np.abs(np.fft.rfft(filters["mid"]))))
    assert np.array_equal(report.eq.side_db, 20 * np.log10(np.abs(np.fft.rfft(filters["side"]))))


def test_a_bypassed_eq_is_flat_and_marked(audio, studio, monkeypatch: pytest.MonkeyPatch) -> None:
    def no_convolve(*args: Any) -> Any:
        raise AssertionError("the EQ must be skipped")

    monkeypatch.setattr(matchering.stages, "convolve", no_convolve)
    report = run(audio, studio, ("a.wav", "PCM_16", LIMITED), config=Config(eq_strength=0.0))
    assert report.eq.bypassed
    assert not report.eq.mid_db.any()
    assert not report.eq.side_db.any()
    assert not np.shares_memory(report.eq.mid_db, report.eq.side_db)


def test_a_muted_side_is_null_in_json(audio, studio) -> None:
    report = run(audio, studio, ("a.wav", "PCM_16", LIMITED), pair=(audio.target, audio.mono_reference))
    data = report.to_dict()
    assert data["eq"]["side_db"] is None
    assert data["eq"]["mid_db"] is not None
    # Infinity has no place in JSON
    json.dumps(data, allow_nan=False)


def test_loudness_comes_only_on_request(audio, tmp_path, studio) -> None:
    silent = run(audio, studio, ("a.wav", "PCM_16", LIMITED))
    assert silent.target is None
    assert all(item.loudness is None for item in silent.results)

    report = run(
        audio,
        studio,
        ("limited.wav", "PCM_16", LIMITED),
        ("plain.wav", FLOAT, PLAIN),
        measure_loudness=True,
    )
    checked = matchering.check(*matchering.load(str(audio.target), "target", str(tmp_path)), Config(), "target")[0]
    # The input after check() and every master before it is written
    assert report.target is not None
    expected_target = measure(checked, 44100)
    assert report.target.integrated_lufs == pytest.approx(expected_target.integrated_lufs, abs=1e-9)
    assert report.target.true_peak_db == pytest.approx(expected_target.true_peak_db, abs=1e-9)
    for item, name in zip(report.results, ["limited.wav", "plain.wav"], strict=True):
        measured = measure(studio.of(name), 44100)
        assert item.loudness is not None
        assert item.loudness.integrated_lufs == pytest.approx(measured.integrated_lufs, abs=1e-9)
        assert item.loudness.true_peak_db == pytest.approx(measured.true_peak_db, abs=1e-9)
    assert report.results[0].loudness is not report.results[1].loudness


def test_only_the_masters_that_will_be_saved_are_measured(audio, studio, monkeypatch: pytest.MonkeyPatch) -> None:
    measured: list[np.ndarray] = []
    real = matchering.report.measure

    def spy(array: np.ndarray, sample_rate: int):
        measured.append(array)
        return real(array, sample_rate)

    monkeypatch.setattr(matchering.core, "measure", spy)
    plain_only = run(audio, studio, ("plain.wav", FLOAT, PLAIN), measure_loudness=True)
    assert plain_only.limiter is None
    assert plain_only.results[0].loudness is not None
    # The target and the plain master, nothing else
    assert len(measured) == 2
    measured.clear()
    run(
        audio,
        studio,
        ("a.wav", "PCM_16", LIMITED),
        ("b.wav", "PCM_24", LIMITED),
        ("plain.wav", FLOAT, PLAIN),
        measure_loudness=True,
    )
    assert len(measured) == 3


def test_to_dict_holds_json_types_only(audio, studio) -> None:
    report = run(
        audio,
        studio,
        ("a.wav", "PCM_16", LIMITED),
        ("norm.wav", FLOAT, NORMALIZED),
        measure_loudness=True,
    )
    data = report.to_dict()
    json.dumps(data, allow_nan=False)

    def walk(node: Any) -> None:
        assert node is None or isinstance(node, (dict, list, str, bool, int, float))
        children = list(node.values()) if isinstance(node, dict) else node if isinstance(node, list) else []
        for child in children:
            walk(child)

    walk(data)
    assert set(data) == {"eq", "levels", "limiter", "target", "results"}
    assert set(data["eq"]) == {"frequencies_hz", "mid_db", "side_db", "bypassed"}
    assert set(data["levels"]) == {"match_db", "corrections_db", "reference_db"}
    assert set(data["limiter"]) == {"reduction_db"}
    assert set(data["target"]) == {"integrated_lufs", "true_peak_db"}
    assert set(data["results"][0]) == {"file", "subtype", "use_limiter", "normalize", "dither", "gain_db", "loudness"}
    assert data["results"][0]["file"] == str(studio.folder / "a.wav")
    assert [item["dither"] for item in data["results"]] == [True, False]
    # Only the second output requests normalization without limiting
    assert [item["normalize"] for item in data["results"]] == [False, True]


def test_a_track_too_short_for_loudness_still_gets_its_true_peak(audio, studio) -> None:
    # 200 ms pass the minimum length of the track, but give no complete gating block
    short = studio.folder / "short.wav"
    data, sample_rate = sf.read(audio.target, always_2d=True)
    sf.write(short, data[: round(0.2 * sample_rate)], sample_rate, subtype=FLOAT)
    report = matchering.process(
        str(short), str(audio.reference), results(studio, ("a.wav", FLOAT, PLAIN)), measure_loudness=True
    )
    assert report.target is not None and report.target.integrated_lufs is None
    assert report.target.true_peak_db is not None
    loudness = report.results[0].loudness
    assert loudness is not None and loudness.integrated_lufs is None
    assert loudness.true_peak_db is not None
    json.dumps(report.to_dict(), allow_nan=False)


def test_loudness_without_a_finite_value_is_null_in_json(audio, studio) -> None:
    report = run(audio, studio, ("a.wav", FLOAT, PLAIN))
    # A master can be too short for a gating block or below the gate, silence has no true peak
    quiet = Loudness(-math.inf, math.nan)
    data = dataclasses.replace(
        report, target=quiet, results=(dataclasses.replace(report.results[0], loudness=quiet),)
    ).to_dict()
    assert data["target"] == {"integrated_lufs": None, "true_peak_db": None}
    assert data["results"][0]["loudness"] == {"integrated_lufs": None, "true_peak_db": None}
    # Zero gain means infinite gain reduction in dB
    assert dataclasses.replace(report, limiter=LimiterReport(math.inf)).to_dict()["limiter"] == {"reduction_db": None}
    json.dumps(data, allow_nan=False)
