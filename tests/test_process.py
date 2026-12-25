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
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import soundfile as sf
from scipy import signal

import matchering
from matchering import Config, Result
from matchering.log import Code, ModuleError
from matchering.stage_helpers import analyze_levels, get_rms_c_and_amplify_pair, match_frequencies, normalize_reference
from matchering.stage_helpers.match_frequencies import average_fft
from matchering.stages import _normalize_weights, _run_stages, main

SAMPLE_RATE = 44100
TARGET_SAMPLES = 132300
SHORT_LIMITS: dict[str, Any] = {"max_length": 1.0, "max_piece_size": 0.5}


def read(path: Path) -> tuple[np.ndarray, int]:
    data, sample_rate = sf.read(path, always_2d=True)
    return data, sample_rate


def test_process_writes_a_stereo_result_at_the_internal_rate(audio, tmp_path) -> None:
    result = tmp_path / "result.wav"
    matchering.process(str(audio.target), str(audio.reference), [matchering.pcm16(str(result))])
    data, sample_rate = read(result)
    assert sample_rate == SAMPLE_RATE
    assert data.shape == (TARGET_SAMPLES, 2)
    assert 0.05 < np.abs(data).max() <= 1.0


RESULT_FORMATS = [
    pytest.param("wav", "WAV", "PCM_16", id="wav-pcm16"),
    pytest.param("wav", "WAV", "PCM_24", id="wav-pcm24"),
    pytest.param("wav", "WAV", "FLOAT", id="wav-float"),
    pytest.param("wavex", "WAVEX", "PCM_16", id="wavex"),
    pytest.param("rf64", "RF64", "PCM_16", id="rf64"),
    pytest.param("aiff", "AIFF", "PCM_16", id="aiff"),
    pytest.param("caf", "CAF", "PCM_16", id="caf"),
    pytest.param("flac", "FLAC", "PCM_24", id="flac-pcm24"),
    pytest.param("mp3", "MP3", "MPEG_LAYER_III", id="mp3"),
    pytest.param("ogg", "OGG", "VORBIS", id="ogg-vorbis"),
]


@pytest.mark.parametrize(("extension", "container", "subtype"), RESULT_FORMATS)
def test_result_formats(audio, tmp_path, extension: str, container: str, subtype: str) -> None:
    result = tmp_path / f"result.{extension}"
    matchering.process(str(audio.target), str(audio.reference), [Result(str(result), subtype)])
    comment = f"Track mastered with Matchering {matchering.__version__} https://github.com/sergree/matchering"
    with sf.SoundFile(result) as master:
        assert (master.format, master.subtype) == (container, subtype)
        assert (master.samplerate, master.channels) == (SAMPLE_RATE, 2)
        assert master.comment == comment
        data = master.read()
    assert abs(data.shape[0] - TARGET_SAMPLES) < SAMPLE_RATE // 20
    if container not in {"MP3", "OGG"}:
        assert np.abs(data).max() <= 1.0


def test_formats_without_comments_keep_the_complete_master(audio, tmp_path) -> None:
    paths = [tmp_path / f"master.{ext}" for ext in ("wav", "au", "w64", "ircam", "nist", "voc")]
    matchering.process(audio.target, audio.reference, [matchering.pcm16(path, dither=False) for path in paths])
    with sf.SoundFile(paths[0]) as wav:
        assert wav.comment
        expected = wav.read()
    for path in paths[1:]:
        data, rate = read(path)
        assert rate == SAMPLE_RATE
        np.testing.assert_array_equal(data, expected)


@pytest.mark.parametrize("with_profile", [False, True])
def test_plain_pcm_over_full_scale_leaves_the_whole_group_untouched(audio, tmp_path, with_profile: bool) -> None:
    reference = matchering.analyze(audio.reference) if with_profile else audio.reference
    first = tmp_path / "first.wav"
    first.write_bytes(b"keep this master")
    plain = tmp_path / "plain.wav"
    results = [
        matchering.pcm24(first),
        Result(plain, "pcm_16", use_limiter=False, normalize=False),
        Result(tmp_path / "edit.wav", "FLOAT", use_limiter=False, normalize=False),
    ]
    with pytest.raises(ModuleError, match=r"^4203: "):
        matchering.process(audio.target, reference, results)
    assert first.read_bytes() == b"keep this master"
    assert list(tmp_path.iterdir()) == [first]


def test_limited_plain_and_normalized_results_from_one_call(audio, tmp_path) -> None:
    limited = tmp_path / "limited.wav"
    plain = tmp_path / "plain.wav"
    normalized = tmp_path / "normalized.wav"
    matchering.process(
        str(audio.target),
        str(audio.reference),
        [
            Result(str(limited), "FLOAT"),
            Result(str(plain), "FLOAT", use_limiter=False, normalize=False),
            Result(str(normalized), "FLOAT", use_limiter=False, normalize=True),
        ],
    )
    plain_peak = np.abs(read(plain)[0]).max()
    normalized_peak = np.abs(read(normalized)[0]).max()
    assert np.abs(read(limited)[0]).max() <= 1.0
    assert plain_peak > 1.0
    assert normalized_peak == pytest.approx(Config().threshold, abs=1e-3)


def test_result_is_the_same_on_every_run(audio, tmp_path) -> None:
    first = tmp_path / "first.wav"
    second = tmp_path / "second.wav"
    for result in (first, second):
        matchering.process(str(audio.target), [str(audio.reference)], [matchering.pcm16(str(result))])
    assert np.array_equal(read(first)[0], read(second)[0])


def test_positional_arguments_match_keyword_arguments(audio, tmp_path) -> None:
    positional = [tmp_path / f"positional_{number}.wav" for number in range(3)]
    keyword = [tmp_path / f"keyword_{number}.wav" for number in range(3)]
    results = [matchering.pcm16(str(positional[0]))]
    previews = [matchering.pcm16(str(positional[1])), matchering.pcm16(str(positional[2]))]
    config = Config()
    matchering.process(str(audio.target), str(audio.reference), results, config, previews[0], previews[1])
    matchering.process(
        target=str(audio.target),
        reference=str(audio.reference),
        results=[matchering.pcm16(str(keyword[0]))],
        config=config,
        preview_target=matchering.pcm16(str(keyword[1])),
        preview_result=matchering.pcm16(str(keyword[2])),
    )
    for left, right in zip(positional, keyword, strict=True):
        assert np.array_equal(read(left)[0], read(right)[0])


def load_checked(path: Path, config: Config) -> tuple[np.ndarray, int]:
    sound, sample_rate = matchering.load(str(path), "target", str(path.parent))
    return matchering.check(sound, sample_rate, config, "target")


def test_stages_main_positional_arguments(audio) -> None:
    config = Config()
    target = load_checked(audio.target, config)
    reference = load_checked(audio.reference, config)
    positional = main(target[0], reference[0], config, True, True, True)
    keyword = main(
        target[0],
        reference[0],
        config,
        need_default=True,
        need_no_limiter=True,
        need_no_limiter_normalized=True,
    )
    for left, right in zip(positional, keyword, strict=True):
        assert left is not None
        assert right is not None
        assert np.array_equal(left, right)
    assert main(target[0], reference[0], config, False, False, False) == (None, None, None)


def test_stages_take_the_inputs_and_give_the_target_back_for_a_preview(audio) -> None:
    config = Config()
    target = load_checked(audio.target, config)[0]
    references = [load_checked(audio.reference, config)[0]]
    needs: dict[str, Any] = {
        "need_default": True,
        "need_no_limiter": True,
        "need_no_limiter_normalized": True,
        "reference_weights_levels": [1.0],
        "reference_weights_frequencies": [1.0],
    }
    inputs = [target, references]
    taken = _run_stages(inputs, config, keep_target=False, **needs)
    assert inputs == []
    assert taken[3] is None
    inputs = [target, references]
    kept = _run_stages(inputs, config, keep_target=True, **needs)
    assert inputs == []
    assert kept[3] is target
    expected = main(target, references[0], config, True, True, True)
    for own, given in zip(kept[:3], expected, strict=True):
        assert own is not None
        assert given is not None
        assert np.array_equal(own, given)


def test_rms_correction_in_place_gives_the_same_values() -> None:
    rng = np.random.default_rng(5)
    main_array, additional = rng.standard_normal(50), rng.standard_normal((50, 2))
    copies = main_array.copy(), additional.copy()
    in_place = get_rms_c_and_amplify_pair(main_array, additional, 0.5, 0.25, 1e-6, "result", in_place=True)
    copied = get_rms_c_and_amplify_pair(copies[0], copies[1], 0.5, 0.25, 1e-6, "result")
    assert in_place[1] is main_array
    assert in_place[2] is additional
    assert in_place[1].tolist() == copied[1].tolist()
    assert in_place[2].tolist() == copied[2].tolist()


def test_pathlib_paths(audio, tmp_path) -> None:
    from_path = tmp_path / "from_path.wav"
    from_string = tmp_path / "from_string.wav"
    matchering.process(audio.target, audio.reference, [matchering.pcm16(from_path)])
    matchering.process(str(audio.target), str(audio.reference), [matchering.pcm16(str(from_string))])
    assert np.array_equal(read(from_path)[0], read(from_string)[0])


def test_result_folder_is_created(audio, tmp_path) -> None:
    result = tmp_path / "new" / "folder" / "result.wav"
    matchering.process(str(audio.target), str(audio.reference), [matchering.pcm16(str(result))])
    assert result.is_file()


@pytest.mark.parametrize("dtype", ["float32", "float64"])
@pytest.mark.parametrize(("width", "frames"), [(8, 8), (64, 191), (4096, 12600), (np.int16(4096), 32768)])
def test_average_fft_matches_the_boxcar_stft(dtype: str, width: int, frames: int) -> None:
    pieces = np.random.default_rng(42).standard_normal((3, frames)).astype(dtype)
    _, _, spectra = signal.stft(
        pieces, SAMPLE_RATE, window="boxcar", nperseg=width, noverlap=0, boundary=None, padded=False
    )
    expected = np.abs(spectra).mean(axis=(0, 2))
    actual = average_fft(pieces, SAMPLE_RATE, width)
    assert actual.dtype == expected.dtype
    np.testing.assert_array_equal(actual, expected)


def test_the_eq_is_made_from_the_amplified_loudest_pieces(audio, tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    config = Config()
    target, sample_rate = matchering.load(audio.target, "target", str(tmp_path))
    target, _ = matchering.check(target, sample_rate, config, "target")
    reference, _ = matchering.load(audio.reference, "reference", str(tmp_path))
    reference, _ = matchering.check(reference, sample_rate, config, "reference")
    reference, _ = normalize_reference(reference, config)
    _, _, target_mid_loudest, target_side_loudest, target_rms, *_ = analyze_levels(target, "target", config)
    _, _, mid_loudest, side_loudest, reference_rms, *_ = analyze_levels(reference, "reference", config)
    gain = reference_rms / max(config.min_value, target_rms)

    seen: list[tuple[str, np.ndarray, np.ndarray]] = []
    fir_from_spectrum = match_frequencies.fir_from_spectrum

    def spy(target_fft: np.ndarray, reference_fft: np.ndarray, name: str, config: Config) -> np.ndarray:
        seen.append((name, target_fft.copy(), reference_fft.copy()))
        return fir_from_spectrum(target_fft, reference_fft, name, config)

    monkeypatch.setattr(match_frequencies, "fir_from_spectrum", spy)
    matchering.process(str(audio.target), str(audio.reference), [matchering.pcm16(str(tmp_path / "result.wav"))])

    # Mid and side pieces are moved to the reference level before the spectra are compared
    assert [name for name, _, _ in seen] == ["mid", "side"]
    np.testing.assert_array_equal(seen[0][1], average_fft(target_mid_loudest * gain, sample_rate, config.fft_size))
    np.testing.assert_array_equal(seen[1][1], average_fft(target_side_loudest * gain, sample_rate, config.fft_size))
    np.testing.assert_array_equal(seen[0][2], average_fft(mid_loudest, sample_rate, config.fft_size))
    np.testing.assert_array_equal(seen[1][2], average_fft(side_loudest, sample_rate, config.fft_size))


def test_one_reference_can_be_selected_by_weights(audio, tmp_path) -> None:
    selected = tmp_path / "selected.wav"
    alone = tmp_path / "alone.wav"
    references = [str(audio.reference), str(audio.other_reference)]
    matchering.process(
        str(audio.target),
        references,
        [matchering.pcm16(str(selected))],
        reference_weights_levels=[1.0, 0.0],
        reference_weights_frequencies=[1, 0],
    )
    matchering.process(str(audio.target), references[0], [matchering.pcm16(str(alone))])
    assert np.array_equal(read(selected)[0], read(alone)[0])


def test_repeating_a_reference_with_default_weights_preserves_the_output(audio, tmp_path) -> None:
    doubled = tmp_path / "doubled.wav"
    alone = tmp_path / "alone.wav"
    matchering.process(
        str(audio.target), [str(audio.reference), str(audio.reference)], [matchering.pcm16(str(doubled))]
    )
    matchering.process(str(audio.target), str(audio.reference), [matchering.pcm16(str(alone))])
    assert np.array_equal(read(doubled)[0], read(alone)[0])


def test_weights_are_normalized_and_equal_by_default() -> None:
    assert _normalize_weights([1, 3], 2) == [0.25, 0.75]
    assert _normalize_weights(None, 4) == [0.25, 0.25, 0.25, 0.25]

    # With 49 references, the default weights don't add up to exactly 1.0
    defaults = [1.0 / 49] * 49
    assert _normalize_weights(None, 49) == _normalize_weights(defaults, 49)


@pytest.mark.parametrize("weights", [[1, 1, 1], [0, 0], [math.nan, 1], [-1, 2]])
def test_stages_check_both_sets_of_weights(weights: list[float]) -> None:
    x, y, z = np.random.default_rng(42).normal(size=(3, 5000, 2))
    references = [y, z]
    with pytest.raises(ModuleError, match=r"^4105: "):
        main(x, references, Config(), reference_weights_levels=weights)
    with pytest.raises(ModuleError, match=r"^4105: "):
        main(x, references, Config(), reference_weights_frequencies=weights)


def test_stages_accept_weight_sequences() -> None:
    x, y, z = np.random.default_rng(42).normal(size=(3, 5000, 2))
    result = main(x, [y, z], Config(), reference_weights_levels=range(2))
    expected = main(x, [y, z], Config(), reference_weights_levels=[0, 1])
    assert result[0] is not None and expected[0] is not None
    np.testing.assert_array_equal(result[0], expected[0])


BAD_WEIGHTS = [
    pytest.param([1.0], id="wrong-length"),
    pytest.param([0.0, 0.0], id="zero-sum"),
    pytest.param([-1.0, 2.0], id="negative"),
    pytest.param([math.nan, 1.0], id="nan"),
    pytest.param([math.inf, 1.0], id="infinite"),
    pytest.param(["1", 1.0], id="not-numbers"),
    pytest.param([np.timedelta64(1, "D"), 1.0], id="duration"),
    pytest.param(1.0, id="not-a-list"),
]

WEIGHT_ARGUMENTS = ["reference_weights_levels", "reference_weights_frequencies"]


@pytest.mark.parametrize("argument", WEIGHT_ARGUMENTS)
@pytest.mark.parametrize("weights", BAD_WEIGHTS)
def test_bad_reference_weights_are_reported_before_loading(audio, tmp_path, argument: str, weights: Any) -> None:
    result = tmp_path / "result.wav"
    references = [str(audio.reference), str(audio.other_reference)]
    # Loading the missing target first would raise error 4001 instead of 4105
    missing_target = str(audio.folder / "missing.wav")
    with pytest.raises(ModuleError) as caught:
        matchering.process(missing_target, references, [matchering.pcm16(str(result))], **{argument: weights})
    assert str(caught.value).startswith(f"{Code.ERROR_REFERENCE_WEIGHTS.value}: ")
    assert not result.exists()


def audio_file(audio, name: str) -> Path:
    if name == "missing":
        return audio.folder / "missing.wav"
    return getattr(audio, name)


PROCESS_ERRORS = [
    pytest.param("missing", "reference", {}, Code.ERROR_TARGET_LOADING, id="target-missing"),
    pytest.param("broken", "reference", {}, Code.ERROR_TARGET_LOADING, id="target-unreadable"),
    pytest.param("target", "reference", SHORT_LIMITS, Code.ERROR_TARGET_LENGTH_IS_EXCEEDED, id="target-too-long"),
    pytest.param("tiny", "short", {}, Code.ERROR_TARGET_LENGTH_IS_TOO_SMALL, id="target-too-short"),
    pytest.param("quad", "reference", {}, Code.ERROR_TARGET_NUM_OF_CHANNELS_IS_EXCEEDED, id="target-channels"),
    pytest.param("target", "target", {}, Code.ERROR_TARGET_EQUALS_REFERENCE, id="same-files"),
    pytest.param("short", "missing", {}, Code.ERROR_REFERENCE_LOADING, id="reference-missing"),
    pytest.param("short", "broken", {}, Code.ERROR_REFERENCE_LOADING, id="reference-unreadable"),
    pytest.param(
        "short", "reference", SHORT_LIMITS, Code.ERROR_REFERENCE_LENGTH_LENGTH_IS_EXCEEDED, id="reference-too-long"
    ),
    pytest.param("short", "tiny", {}, Code.ERROR_REFERENCE_LENGTH_LENGTH_TOO_SMALL, id="reference-too-short"),
    pytest.param("short", "quad", {}, Code.ERROR_REFERENCE_NUM_OF_CHANNELS_IS_EXCEEDED, id="reference-channels"),
]


@pytest.mark.parametrize(("target", "reference", "settings", "code"), PROCESS_ERRORS)
def test_process_reports_the_error_code(
    audio, tmp_path, target: str, reference: str, settings: dict[str, Any], code: Code
) -> None:
    with pytest.raises(ModuleError) as caught:
        matchering.process(
            str(audio_file(audio, target)),
            str(audio_file(audio, reference)),
            [matchering.pcm16(str(tmp_path / "result.wav"))],
            Config(**settings),
        )
    assert str(caught.value).startswith(f"{code.value}: ")


@pytest.mark.parametrize(("frames", "rate"), [(4096, 44100), (4458, 48000), (4459, 48000)])
def test_length_check_uses_the_resampled_frame_count(audio, tmp_path, frames: int, rate: int) -> None:
    samples = np.random.default_rng(42).normal(0, 0.1, size=(frames, 2))
    tiny = tmp_path / "short.wav"
    sf.write(tiny, samples, rate)
    with pytest.raises(ModuleError, match=r"^4003: "):
        matchering.process(tiny, audio.reference, [matchering.pcm16(tmp_path / "master.wav")])
    with pytest.raises(ModuleError, match=r"^4103: "):
        matchering.analyze(tiny)


def test_shortest_resampled_track_still_works() -> None:
    samples = np.ones((4460, 2))
    checked, _ = matchering.check(samples, 48000, Config(), "target")
    assert len(checked) == 4097


def test_too_short_pieces_are_reported_only_when_a_spectrum_is_needed(audio, tmp_path) -> None:
    track = tmp_path / "loop.wav"
    sf.write(track, sf.read(audio.short, frames=6659)[0], SAMPLE_RATE)
    result = matchering.pcm16(tmp_path / "master.wav")
    settings = Config(max_piece_size=0.15)
    with pytest.raises(matchering.ConfigError, match="max_piece_size"):
        matchering.process(track, audio.reference, [result], settings)
    with pytest.raises(matchering.ConfigError, match="max_piece_size"):
        matchering.process(audio.short, track, [result], settings)
    with pytest.raises(matchering.ConfigError, match="max_piece_size"):
        matchering.analyze(track, settings)

    without_eq = Config(max_piece_size=0.15, eq_strength=0)
    matchering.process(track, audio.short, [result], without_eq)
    levels = matchering.process(audio.short, track, [result], without_eq)

    # Only the first reference needs a spectrum. The short loop still sets the level.
    mixed = matchering.process(
        audio.short,
        [audio.reference, track],
        [result],
        settings,
        reference_weights_levels=[0, 1],
        reference_weights_frequencies=[1, 0],
    )
    assert not mixed.eq.bypassed
    assert mixed.levels.match_db == levels.levels.match_db


def test_empty_reference_list_is_reported(audio, tmp_path) -> None:
    result = tmp_path / "result.wav"
    with pytest.raises(ModuleError) as caught:
        matchering.process(str(audio.target), [], [matchering.pcm16(str(result))])
    assert str(caught.value).startswith(f"{Code.ERROR_REFERENCE_IS_MISSING.value}: ")
    assert not result.exists()


def test_same_files_are_allowed_on_request(audio, tmp_path) -> None:
    result = tmp_path / "result.wav"
    matchering.process(
        str(audio.target),
        str(audio.target),
        [matchering.pcm16(str(result))],
        Config(allow_equality=True),
    )
    assert result.is_file()


def test_empty_results_are_rejected(audio) -> None:
    with pytest.raises(RuntimeError, match="The result list is empty"):
        matchering.process(str(audio.target), str(audio.reference), [])


def test_results_may_be_a_tuple(audio, tmp_path) -> None:
    result = tmp_path / "result.wav"
    matchering.process(str(audio.target), str(audio.reference), (matchering.pcm16(str(result)),))
    assert result.is_file()


def test_mono_audio_is_converted_to_stereo(audio, tmp_path, log) -> None:
    result = tmp_path / "result.wav"
    matchering.process(str(audio.mono_target), str(audio.mono_reference), [matchering.pcm16(str(result))])
    assert read(result)[0].shape == (TARGET_SAMPLES, 2)
    assert "2101: The TARGET audio is mono. Converting it to stereo..." in log.info
    assert "2201: The REFERENCE audio is mono. Converting it to stereo..." in log.info


def test_other_sample_rates_are_resampled(audio, tmp_path, log) -> None:
    result = tmp_path / "result.wav"
    matchering.process(str(audio.target_48k), str(audio.reference_48k), [matchering.pcm16(str(result))])
    data, sample_rate = read(result)
    assert sample_rate == SAMPLE_RATE
    assert abs(data.shape[0] - TARGET_SAMPLES) < 100
    assert "3003: The TARGET audio sample rate and internal sample rate were different. " in log.warning[0]
    assert "2202: The REFERENCE audio was resampled" in log.info


def test_log_messages_of_a_finished_task(audio, tmp_path, log) -> None:
    result = tmp_path / "result.wav"
    matchering.process(str(audio.target), str(audio.reference), [matchering.pcm16(str(result))])
    assert log.info == [
        "2003: Loading and analysis",
        "2004: Matching levels",
        "2005: Matching frequencies",
        "2006: Correcting levels",
        "2007: Final processing and saving",
        "2008: Exporting various audio formats",
        "2010: The task is completed",
    ]
    assert log.warning == []
    assert any(f"'{result}' is saved" in str(item) for item in log.debug)
