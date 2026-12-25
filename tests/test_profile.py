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
import os
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import soundfile as sf

import matchering
import matchering.core
from matchering import Config, Profile
from matchering.log import Code, ModuleError
from matchering.profile import ANALYSIS_FIELDS, FIELDS, FORMAT_VERSION
from matchering.stage_helpers import ReferenceAnalysis

PROFILE_KINDS = ["object", "string", "path", "bytes", "uppercase", "in-a-list", "first-in-a-list-with-audio"]

COMPOSITES = [
    pytest.param([70, 30], [40, 60], 1.0, id="both-weights-full-strength"),
    pytest.param([1, 2], None, 0.7, id="levels-only-07"),
    pytest.param(None, [3, 1], 0.25, id="frequencies-only-025"),
    pytest.param(None, None, 0.0, id="defaults-no-eq"),
    pytest.param([0, 1], None, 1.0, id="second-reference-only"),
]


def process(target: Path, reference: Any, result: Path, config: Config | None = None, **weights: Any) -> None:
    matchering.process(str(target), reference, [matchering.pcm16(str(result))], config, **weights)


@pytest.mark.parametrize("kind", PROFILE_KINDS)
def test_profile_gives_the_same_master_as_the_audio(audio, tmp_path, studio, kind: str) -> None:
    file = tmp_path / "REFERENCE.MGPROFILE" if kind == "uppercase" else tmp_path / "reference.mgprofile"
    profile = matchering.analyze(audio.reference)
    profile.save(file)
    reference: Any = {
        "object": profile,
        "string": str(file),
        "path": file,
        "bytes": os.fsencode(file),
        "uppercase": str(file),
        "in-a-list": [profile],
        "first-in-a-list-with-audio": [profile, audio.reference],
    }[kind]

    studio.master(audio.target, audio.reference, "audio.wav")
    studio.master(audio.target, reference, "profile.wav")
    studio.assert_same("audio.wav", "profile.wav")


@pytest.mark.parametrize("kind", ["hot", "mono", "resampled"])
def test_profile_of_a_special_reference_matches_the_audio(audio, tmp_path, studio, kind: str) -> None:
    reference: Path = audio.mono_reference if kind == "mono" else audio.reference_48k
    if kind == "hot":
        # Louder than full scale, so the limiter has work to do
        reference = tmp_path / "hot.wav"
        data, sample_rate = sf.read(audio.reference, always_2d=True)
        sf.write(reference, data * 2, sample_rate, subtype="FLOAT")
    matchering.analyze(reference).save(tmp_path / "special.mgprofile")

    studio.master(audio.target, reference, "audio.wav")
    studio.master(audio.target, str(tmp_path / "special.mgprofile"), "profile.wav")
    studio.assert_same("audio.wav", "profile.wav")


def test_saved_profile_round_trips_bit_for_bit(audio, tmp_path) -> None:
    profile = matchering.analyze([str(audio.reference), str(audio.other_reference)], reference_weights_levels=[70, 30])
    # Values a lossy conversion would move
    awkward = np.array([0.1 + 0.2, 1e-300, 1e300, 4.9e-324, np.nextafter(1.0, 2.0), 2**53 + 1.0] + [0.125] * 2043)
    profile = dataclasses.replace(
        profile,
        analyses=(
            dataclasses.replace(
                profile.analyses[0],
                final_amplitude_coefficient=4.9e-324,
                match_rms=2**53 + 1.0,
                mid_average_fft=awkward,
            ),
            profile.analyses[1],
        ),
    )
    file = tmp_path / "new folder" / "mix.mgprofile"
    profile.save(file)

    loaded = Profile.load(file)
    for saved, read_back in zip(profile.analyses, loaded.analyses, strict=True):
        assert saved.final_amplitude_coefficient == read_back.final_amplitude_coefficient
        assert saved.match_rms == read_back.match_rms
        assert np.array_equal(saved.mid_average_fft, read_back.mid_average_fft)
        assert np.array_equal(saved.side_average_fft, read_back.side_average_fft)
        assert read_back.mid_average_fft.dtype == np.float64
    assert loaded.reference_weights_levels == (70.0, 30.0)
    assert loaded.reference_weights_frequencies is None
    assert (loaded.internal_sample_rate, loaded.fft_size) == (44100, 4096)
    assert loaded.max_piece_size == Config().max_piece_size
    assert loaded.threshold == Config().threshold
    assert loaded.matchering_version == matchering.__version__

    data = json.loads(file.read_text(encoding="utf-8"))
    assert data["format_version"] == FORMAT_VERSION
    assert set(data) == FIELDS
    assert [set(item) for item in data["references"]] == [ANALYSIS_FIELDS, ANALYSIS_FIELDS]
    assert data["reference_weights_levels"] == [70, 30]

    again = tmp_path / "again.mgprofile"
    loaded.save(again)
    assert again.read_bytes() == file.read_bytes()


@pytest.mark.parametrize(("levels", "frequencies", "strength"), COMPOSITES)
def test_composite_profile_equals_the_list_of_references(
    audio, tmp_path, studio, levels: list[int] | None, frequencies: list[int] | None, strength: float
) -> None:
    references = [str(audio.reference), str(audio.other_reference)]
    weights = {"reference_weights_levels": levels, "reference_weights_frequencies": frequencies}
    config = Config(eq_strength=strength)
    matchering.analyze(references, config, **weights).save(tmp_path / "mix.mgprofile")

    studio.master(audio.target, references, "list.wav", config, **weights)
    studio.master(audio.target, str(tmp_path / "mix.mgprofile"), "profile.wav", config)
    studio.assert_same("list.wav", "profile.wav")


def test_reference_invariants_hold_for_profiles(audio, tmp_path, studio) -> None:
    a, b = audio.reference, audio.other_reference
    first = {"reference_weights_levels": [1, 0], "reference_weights_frequencies": [1, 0]}
    profiles: list[tuple[str, list[Any], dict[str, Any]]] = [
        ("a", [a], {}),
        ("ab", [a, b], {}),
        ("ba", [b, a], {}),
        ("first", [a, b], first),
    ]
    for name, references, weights in profiles:
        matchering.analyze(references, **weights).save(tmp_path / f"{name}.mgprofile")

    studio.master(audio.target, a, "alone.wav")
    for name, _, _ in profiles:
        studio.master(audio.target, str(tmp_path / f"{name}.mgprofile"), f"{name}.wav")

    # [A] is A, [A, B] is [B, A], and the weights [1, 0] leave A only
    studio.assert_same("alone.wav", "a.wav")
    studio.assert_same("alone.wav", "first.wav")
    studio.assert_same("ab.wav", "ba.wav")


def test_composite_profile_in_a_list_shares_its_weight(audio, tmp_path, studio) -> None:
    a, b, c = str(audio.reference), str(audio.other_reference), str(audio.long_reference)
    matchering.analyze([a, b], reference_weights_levels=[70, 30], reference_weights_frequencies=[40, 60]).save(
        tmp_path / "mix.mgprofile"
    )
    mix = str(tmp_path / "mix.mgprofile")
    # 0.7 of the weight goes to the profile, which splits it 70/30 for levels and 40/60 for frequencies
    mixed = [mix, c]
    flat = [a, b, c]
    cases: list[tuple[list[str], list[int], list[int], list[str], list[int], list[int]]] = [
        (mixed, [70, 30], [70, 30], flat, [49, 21, 30], [28, 42, 30]),
        ([c, mix], [30, 70], [30, 70], [c, a, b], [30, 49, 21], [30, 28, 42]),
    ]
    for references, levels, frequencies, tracks, flat_levels, flat_frequencies in cases:
        studio.master(
            audio.target,
            references,
            "mixed.wav",
            reference_weights_levels=levels,
            reference_weights_frequencies=frequencies,
        )
        studio.master(
            audio.target,
            tracks,
            "flat.wav",
            reference_weights_levels=flat_levels,
            reference_weights_frequencies=flat_frequencies,
        )
        # 0.7 * 0.7 is a hair away from 0.49, so the last bits of the weights differ
        np.testing.assert_allclose(studio.of("mixed.wav"), studio.of("flat.wav"), rtol=1e-9, atol=1e-12)


def test_zero_weight_leaves_only_the_other_reference(audio, tmp_path, studio) -> None:
    a, b, c = str(audio.reference), str(audio.other_reference), str(audio.long_reference)
    matchering.analyze([a, b], reference_weights_levels=[70, 30], reference_weights_frequencies=[40, 60]).save(
        tmp_path / "mix.mgprofile"
    )
    mix = str(tmp_path / "mix.mgprofile")
    studio.master(audio.target, mix, "profile.wav")
    studio.master(audio.target, c, "audio.wav")
    # The weights [1, 0] leave the profile, the weights [0, 1] leave the track
    studio.master(
        audio.target,
        [mix, c],
        "profile-only.wav",
        reference_weights_levels=[1, 0],
        reference_weights_frequencies=[1, 0],
    )
    studio.master(
        audio.target, [mix, c], "audio-only.wav", reference_weights_levels=[0, 1], reference_weights_frequencies=[0, 1]
    )
    studio.assert_same("profile.wav", "profile-only.wav")
    studio.assert_same("audio.wav", "audio-only.wav")


def test_profile_must_match_the_settings(audio, tmp_path, studio) -> None:
    other_fft = Config(fft_size=2048)
    at_48k = Config(internal_sample_rate=48000)
    matchering.analyze(audio.reference, other_fft).save(tmp_path / "fft.mgprofile")
    matchering.analyze(audio.reference_48k, at_48k).save(tmp_path / "48k.mgprofile")

    for name, config in (("fft", other_fft), ("48k", at_48k)):
        path = tmp_path / f"{name}.mgprofile"
        profile = Profile.load(path)
        assert profile.validate(config) is None
        with pytest.raises(ModuleError) as caught:
            profile.validate(Config())
        assert caught.value.code is Code.ERROR_REFERENCE_PROFILE_DOES_NOT_MATCH
        with pytest.raises(ModuleError) as caught:
            process(audio.target, path, tmp_path / "unused.wav")
        assert caught.value.code is Code.ERROR_REFERENCE_PROFILE_DOES_NOT_MATCH
    assert not (tmp_path / "unused.wav").exists()

    # With the settings they were made for, both give the master of the audio
    studio.master(audio.target, audio.reference, "fft-audio.wav", other_fft)
    studio.master(audio.target, str(tmp_path / "fft.mgprofile"), "fft-profile.wav", other_fft)
    studio.assert_same("fft-audio.wav", "fft-profile.wav")
    studio.master(audio.target_48k, audio.reference_48k, "48k-audio.wav", at_48k)
    studio.master(audio.target_48k, str(tmp_path / "48k.mgprofile"), "48k-profile.wav", at_48k)
    studio.assert_same("48k-audio.wav", "48k-profile.wav")


DAMAGE = [
    "not-json",
    "empty",
    "array-instead-of-object",
    "unknown-version",
    "no-version",
    "missing-field",
    "extra-field",
    "float-sample-rate",
    "no-references",
    "short-spectrum",
    "nan-in-spectrum",
    "infinite-in-spectrum",
    "negative-spectrum",
    "zero-coefficient",
    "nan-rms",
    "string-coefficient",
    "spectrum-is-a-number",
    "weights-length",
    "weights-zero-sum",
    "weights-negative",
    "weights-are-a-number",
    "weights-boolean",
]
DAMAGED_TEXT = {"not-json": b"this is not json", "empty": b"", "array-instead-of-object": b"[]"}


def damaged(data: dict[str, Any], how: str) -> bytes:
    if how in DAMAGED_TEXT:
        return DAMAGED_TEXT[how]
    first = data["references"][0]
    match how:
        case "unknown-version":
            data["format_version"] = FORMAT_VERSION + 1
        case "no-version":
            del data["format_version"]
        case "missing-field":
            del data["threshold"]
        case "extra-field":
            data["notes"] = "made by hand"
        case "float-sample-rate":
            data["internal_sample_rate"] = 44100.0
        case "no-references":
            data["references"] = []
        case "short-spectrum":
            first["mid_average_fft"] = first["mid_average_fft"][:-1]
        case "nan-in-spectrum":
            first["side_average_fft"][100] = math.nan
        case "infinite-in-spectrum":
            first["mid_average_fft"][100] = math.inf
        case "negative-spectrum":
            first["mid_average_fft"][100] = -1.0
        case "zero-coefficient":
            first["final_amplitude_coefficient"] = 0.0
        case "nan-rms":
            first["match_rms"] = math.nan
        case "string-coefficient":
            first["final_amplitude_coefficient"] = "1.0"
        case "spectrum-is-a-number":
            first["mid_average_fft"] = 1.0
        case "weights-length":
            data["reference_weights_levels"] = [1.0, 1.0]
        case "weights-zero-sum":
            data["reference_weights_frequencies"] = [0.0]
        case "weights-negative":
            data["reference_weights_levels"] = [-1.0]
        case "weights-boolean":
            data["reference_weights_levels"] = [True]
        case "weights-are-a-number":
            data["reference_weights_frequencies"] = 1.0
        case _:
            raise AssertionError(how)
    return json.dumps(data).encode("utf-8")


@pytest.fixture(scope="module")
def profile_json(audio, tmp_path_factory: pytest.TempPathFactory) -> bytes:
    file = tmp_path_factory.mktemp("profile") / "reference.mgprofile"
    matchering.analyze(audio.reference).save(file)
    return file.read_bytes()


@pytest.mark.parametrize("how", DAMAGE)
def test_damaged_profile_file_is_reported(profile_json: bytes, tmp_path, how: str) -> None:
    file = tmp_path / "reference.mgprofile"
    file.write_bytes(damaged(json.loads(profile_json), how))

    with pytest.raises(ModuleError) as caught:
        Profile.load(file)
    assert str(caught.value).startswith(f"{Code.ERROR_REFERENCE_PROFILE_IS_DAMAGED.value}: ")


def test_unreadable_profile_is_reported_by_load_and_process(audio, tmp_path) -> None:
    for content in (None, b"this is not json"):
        file = tmp_path / "reference.mgprofile"
        if content is not None:
            file.write_bytes(content)
        with pytest.raises(ModuleError) as caught:
            Profile.load(file)
        assert str(caught.value).startswith(f"{Code.ERROR_REFERENCE_PROFILE_IS_DAMAGED.value}: ")
        with pytest.raises(ModuleError) as caught:
            process(audio.target, str(file), tmp_path / "result.wav")
        assert str(caught.value).startswith(f"{Code.ERROR_REFERENCE_PROFILE_IS_DAMAGED.value}: ")
    assert not (tmp_path / "result.wav").exists()


def test_invalid_profile_objects_are_rejected(audio) -> None:
    profile = matchering.analyze(audio.reference)
    analysis = profile.analyses[0]

    def built(analyses: tuple[ReferenceAnalysis, ...], levels: Any, frequencies: Any) -> Profile:
        return Profile(
            analyses,
            levels,
            frequencies,
            profile.internal_sample_rate,
            profile.fft_size,
            profile.max_piece_size,
            profile.threshold,
            "",
        )

    with pytest.raises(ModuleError) as caught:
        built((), None, None)
    assert str(caught.value).startswith(f"{Code.ERROR_REFERENCE_PROFILE_IS_DAMAGED.value}: ")
    # A JSON file may hold an integer too large for a float
    for weights in ([1.0, 1.0], [0.0], [-1.0], [math.nan], [10**500]):
        with pytest.raises(ModuleError):
            built((analysis,), weights, None)
    for broken in (
        dataclasses.replace(analysis, mid_average_fft=analysis.mid_average_fft[:-1]),
        dataclasses.replace(analysis, side_average_fft=analysis.side_average_fft.astype(np.float32)),
        dataclasses.replace(analysis, match_rms=math.inf),
        dataclasses.replace(analysis, final_amplitude_coefficient=math.nan),
        dataclasses.replace(analysis, final_amplitude_coefficient=4.0),
        dataclasses.replace(analysis, match_rms=10**500),
        dataclasses.replace(analysis, final_amplitude_coefficient=10**500),
    ):
        with pytest.raises(ModuleError):
            built((broken,), None, None)
    assert repr(profile) == "Profile(1 reference, 44100 Hz, fft_size=4096)"


def test_profile_file_name_needs_its_extension(audio, tmp_path) -> None:
    profile = matchering.analyze(audio.reference)
    with pytest.raises(ValueError, match=r"must end with \.mgprofile"):
        profile.save(tmp_path / "reference.json")
    assert not (tmp_path / "reference.json").exists()
    profile.save(tmp_path / "reference.MGPROFILE")
    assert (tmp_path / "reference.MGPROFILE").is_file()


def test_missing_reference_is_reported(audio, tmp_path) -> None:
    rejected: list[Any] = [None, [], 42, ("reference.wav",), matchering.analyze(audio.reference)]
    for bad in rejected:
        with pytest.raises(ModuleError) as caught:
            matchering.analyze(bad)
        assert str(caught.value).startswith(f"{Code.ERROR_REFERENCE_IS_MISSING.value}: ")
    with pytest.raises(ModuleError) as caught:
        matchering.analyze(audio.reference, reference_weights_levels=[1.0, 2.0])
    assert str(caught.value).startswith(f"{Code.ERROR_REFERENCE_WEIGHTS.value}: ")


def test_scalar_weights_survive_profile_round_trip(audio, tmp_path, studio) -> None:
    references = [audio.reference, audio.other_reference]
    path = tmp_path / "weights.mgprofile"
    levels = [np.float32(1), np.float32(2)]
    frequencies = [np.int64(2**53 + 1), True]
    profile = matchering.analyze(references, reference_weights_levels=levels, reference_weights_frequencies=frequencies)
    profile.save(path)
    saved = Profile.load(path)
    assert saved.reference_weights_levels == (1, 2)
    assert saved.reference_weights_frequencies == (2**53 + 1, 1)
    studio.master(
        audio.target,
        references,
        "direct.wav",
        reference_weights_levels=levels,
        reference_weights_frequencies=frequencies,
    )
    studio.master(
        audio.target,
        references,
        "python.wav",
        reference_weights_levels=[1.0, 2.0],
        reference_weights_frequencies=[2**53 + 1, 1],
    )
    studio.master(audio.target, profile, "object.wav")
    studio.master(audio.target, path, "disk.wav")
    for result in ("python.wav", "object.wav", "disk.wav"):
        studio.assert_same("direct.wav", result)


def test_analyze_logs_the_start_and_the_end(audio, log) -> None:
    matchering.analyze(audio.reference)
    assert log.info == [
        f"{Code.INFO_LOADING.value}: Loading and analysis",
        f"{Code.INFO_COMPLETED.value}: The task is completed",
    ]


@pytest.mark.parametrize("levels", [[70, 20, 10], [4, 1, 9], [2**53 + 1, 1, 0]])
def test_three_references_keep_the_exact_weighted_levels(audio, tmp_path, studio, levels: list[int]) -> None:
    references = [audio.reference, audio.other_reference, audio.long_reference]
    path = tmp_path / "mix.mgprofile"
    profile = matchering.analyze(references, reference_weights_levels=levels)
    profile.save(path)
    assert Profile.load(path).reference_weights_levels == tuple(levels)
    config = Config(eq_strength=0.7)
    studio.master(audio.target, references, "raw.wav", config, reference_weights_levels=levels)
    studio.master(audio.target, profile, "object.wav", config)
    studio.master(audio.target, path, "disk.wav", config)
    studio.assert_same("raw.wav", "object.wav")
    studio.assert_same("raw.wav", "disk.wav")


@pytest.mark.parametrize("field", ["post_gain", "zero_rms", "huge_int", "overflow", "weights", "spectrum"])
def test_profile_values_that_break_processing_are_rejected(audio, tmp_path, field: str) -> None:
    path = tmp_path / "broken.mgprofile"
    result = tmp_path / "result.wav"
    matchering.analyze([audio.reference, audio.other_reference]).save(path)
    data = json.loads(path.read_text(encoding="utf-8"))
    first = data["references"][0]
    if field == "post_gain":
        first["final_amplitude_coefficient"] = 4
    elif field == "zero_rms":
        first["match_rms"] = 0
    elif field == "huge_int":
        first["match_rms"] = 10**500
    elif field == "overflow":
        first["match_rms"] = 1e100
    elif field == "weights":
        data["reference_weights_levels"] = [1e308, 1e308]
    else:
        first["mid_average_fft"][52] = 1e308
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ModuleError, match=r"^4107: "):
        process(audio.target, path, result)
    assert not result.exists()


@pytest.mark.parametrize(("extension", "subtype"), [("mp3", "MPEG_LAYER_III"), ("ogg", "VORBIS"), ("wav", "PCM_24")])
def test_runaway_profile_never_reaches_the_encoder(audio, tmp_path, monkeypatch, extension: str, subtype: str) -> None:
    profile = matchering.analyze(audio.reference)
    analysis = dataclasses.replace(profile.analyses[0], match_rms=1000.0)
    profile = dataclasses.replace(profile, analyses=(analysis,))
    normalized = matchering.Result(tmp_path / "normalized.wav", "FLOAT", use_limiter=False)
    plain = matchering.Result(tmp_path / f"plain.{extension}", subtype, use_limiter=False, normalize=False)

    # A regression must fail the test without sending extreme levels to a native encoder
    monkeypatch.setattr(matchering.core, "save", lambda *args, **kwargs: pytest.fail("unexpected write"))
    with pytest.raises(ModuleError, match=r"^4203: "):
        matchering.process(audio.target, profile, [normalized, plain])


def test_profile_validation_checks_each_reference_with_the_requested_settings(audio) -> None:
    profile = matchering.analyze(audio.reference)
    first = profile.analyses[0]
    for field in ("mid_average_fft", "side_average_fft"):
        spectrum = getattr(first, field).copy()
        spectrum[-1] = 1e300
        second = dataclasses.replace(first, **{field: spectrum})
        pair = dataclasses.replace(profile, analyses=(first, second))
        pair.validate(Config())
        with pytest.raises(ModuleError) as caught:
            pair.validate(Config(min_value=1e-10))
        assert caught.value.code is Code.ERROR_REFERENCE_PROFILE_IS_DAMAGED


@pytest.mark.parametrize("level", [1e-200, 1e200])
def test_profile_validation_rejects_an_rms_that_cannot_be_squared(audio, level: float) -> None:
    profile = matchering.analyze(audio.reference)
    analysis = dataclasses.replace(profile.analyses[0], match_rms=level)
    profile = dataclasses.replace(profile, analyses=(analysis,))
    with pytest.raises(ModuleError) as caught:
        profile.validate(Config())
    assert caught.value.code is Code.ERROR_REFERENCE_PROFILE_IS_DAMAGED


@pytest.mark.parametrize("level", [1e-300, 1e32])
def test_profile_must_allow_a_representable_gain(audio, tmp_path, level: float) -> None:
    profile = matchering.analyze(audio.reference)
    analysis = dataclasses.replace(profile.analyses[0], match_rms=level)
    profile = dataclasses.replace(profile, analyses=(analysis,))
    master = tmp_path / "master.wav"
    with pytest.raises(ModuleError, match=r"^4107: "):
        matchering.process(audio.target, profile, [matchering.pcm16(master)])
    assert not master.exists()


def test_float_overflow_is_caught_before_any_master_is_written(audio, tmp_path) -> None:
    profile = matchering.analyze(audio.reference)
    spectrum = np.full_like(profile.analyses[0].mid_average_fft, 1e100)
    analysis = dataclasses.replace(profile.analyses[0], mid_average_fft=spectrum)
    profile = dataclasses.replace(profile, analyses=(analysis,))
    normalized = matchering.Result(tmp_path / "normalized.wav", "FLOAT", use_limiter=False)
    plain = matchering.Result(tmp_path / "plain.wav", "FLOAT", use_limiter=False, normalize=False)
    with pytest.raises(ModuleError, match=r"^4107: "):
        matchering.process(audio.target, profile, [normalized, plain])
    assert not list(tmp_path.iterdir())


def test_reference_lists_are_checked_before_loading(audio, tmp_path) -> None:
    profile = matchering.analyze(audio.reference)
    for invalid in ([None], [tmp_path / "missing.wav", None]):
        with pytest.raises(ModuleError, match=r"^4106: "):
            process(audio.target, invalid, tmp_path / "out.wav")
    bad: list[Any] = [[None], [profile], tmp_path / "mix.mgprofile", [tmp_path / "mix.MGPROFILE"]]
    for reference in bad:
        with pytest.raises(ModuleError, match=r"^4106: "):
            matchering.analyze(reference)


def test_profile_keeps_a_read_only_snapshot(audio) -> None:
    profile = matchering.analyze(audio.reference)
    analysis = profile.analyses[0]
    source = analysis.mid_average_fft.copy()
    other = dataclasses.replace(profile, analyses=(dataclasses.replace(analysis, mid_average_fft=source),))
    source.fill(0)
    assert np.array_equal(other.analyses[0].mid_average_fft, analysis.mid_average_fft)
    for spectrum in (analysis.mid_average_fft, analysis.side_average_fft):
        assert not spectrum.flags.writeable


def test_analyze_rejects_nonfinite_audio_before_building_a_profile(audio, tmp_path, log) -> None:
    broken = tmp_path / "infinite.wav"
    data, sample_rate = sf.read(audio.reference, always_2d=True)
    data[100, 0] = math.inf
    sf.write(broken, data, sample_rate, subtype="FLOAT")

    with pytest.raises(ModuleError) as caught:
        matchering.analyze(broken)
    assert str(caught.value).startswith(f"{Code.ERROR_REFERENCE_LOADING.value}: ")
    assert log.info == [f"{Code.INFO_LOADING.value}: Loading and analysis"]


def test_a_loaded_profile_keeps_numpy_scalars(audio, tmp_path) -> None:
    file = tmp_path / "types.mgprofile"
    matchering.analyze([audio.reference, audio.other_reference]).save(file)

    # JSON gives native floats back, and Python's sum() rounds them differently from NumPy scalars
    for analysis in Profile.load(file).analyses:
        assert type(analysis.match_rms) is np.float64
