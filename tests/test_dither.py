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

from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

import matchering
import matchering.saver
from matchering import Result, pcm16, pcm24
from matchering.saver import save

RATE = 44100
# Half a second of silence followed by a fade from 0 to 0.4 LSB
FADE = np.linspace(0.0, 0.4, RATE)[..., None].repeat(2, axis=1)
SILENCE = slice(0, RATE // 2)
QUIET = slice(RATE // 2, RATE // 2 + RATE)
OUTPUTS = [
    pytest.param("PCM_16", "wav", id="16-bit-wav"),
    pytest.param("PCM_24", "wav", id="24-bit-wav"),
    pytest.param("PCM_16", "flac", id="16-bit-flac"),
    pytest.param("PCM_24", "flac", id="24-bit-flac"),
]
SCALES = {"PCM_16": 2**15, "PCM_24": 2**23}


def steps(subtype: str) -> int:
    return SCALES[subtype]


def unit(subtype: str) -> int:
    # libsndfile stores 24-bit samples in the high bits of an int32
    return 256 if subtype == "PCM_24" else 1


def one_shot(master: np.ndarray, subtype: str) -> np.ndarray:
    """Quantize the entire signal in one pass for comparison with blockwise output."""
    scale = steps(subtype)
    pair = np.random.RandomState(matchering.saver.DITHER_SEED).random_sample((*master.shape, 2))
    integers = np.floor(master * scale + 0.5 + (pair[..., 0] - pair[..., 1]))
    integers = np.clip(integers, -scale, scale - 1).astype(np.int32)
    # A 24-bit sample occupies the high bits of an int32
    return integers * unit(subtype) if subtype == "PCM_24" else integers.astype(np.int16)


def integers(path, subtype: str) -> np.ndarray:
    if subtype == "PCM_24":
        data, _ = sf.read(path, dtype="int32", always_2d=True)
        return data
    data, _ = sf.read(path, dtype="int16", always_2d=True)
    return data


def quiet_signal(subtype: str) -> np.ndarray:
    # Both channels carry the same fade below half an LSB
    return np.vstack((np.zeros((RATE // 2, 2)), FADE / steps(subtype), np.zeros((RATE // 2, 2))))


def saved(tmp_path, signal: np.ndarray, subtype: str, extension: str, dither: bool, name: str = "out") -> np.ndarray:
    """Read back the quantized samples in units of one LSB."""
    path = tmp_path / f"{name}.{extension}"
    save(path, signal, RATE, subtype, dither=dither)
    return integers(path, subtype) / unit(subtype)


@pytest.mark.parametrize(("subtype", "extension"), OUTPUTS)
def test_dithered_output_is_rounding_plus_tpdf_noise(audio, studio, subtype: str, extension: str) -> None:
    plain, dithered = studio.folder / f"plain.{extension}", studio.folder / f"dithered.{extension}"
    matchering.process(
        str(audio.target),
        str(audio.reference),
        [Result(str(plain), subtype), Result(str(dithered), subtype, dither=True)],
    )
    master = studio.of(f"plain.{extension}")
    assert np.array_equal(integers(dithered, subtype), one_shot(master, subtype))
    # The quantization error should have zero mean and an RMS of 0.5 LSB
    error = integers(dithered, subtype) / unit(subtype) - master * steps(subtype)
    assert np.sqrt(np.mean(error**2)) == pytest.approx(0.5, abs=0.01)
    assert abs(error.mean()) < 0.01


@pytest.mark.parametrize("block", (997, 12345))
def test_dither_does_not_depend_on_the_block_size(audio, monkeypatch, tmp_path, block: int) -> None:
    monkeypatch.setattr(matchering.saver, "DITHER_BLOCK", block)
    small = tmp_path / "small.wav"
    matchering.process(str(audio.target), str(audio.reference), [pcm16(str(small), dither=True)])
    monkeypatch.setattr(matchering.saver, "DITHER_BLOCK", 2**16)
    big = tmp_path / "big.wav"
    matchering.process(str(audio.target), str(audio.reference), [pcm16(str(big), dither=True)])
    # Check repeatability as well as block size independence
    again = tmp_path / "again.wav"
    matchering.process(str(audio.target), str(audio.reference), [pcm16(str(again), dither=True)])
    assert small.read_bytes() == big.read_bytes() == again.read_bytes()


@pytest.mark.parametrize(("subtype", "extension"), OUTPUTS)
def test_dither_changes_integer_samples(audio, tmp_path, subtype: str, extension: str) -> None:
    plain, dithered = tmp_path / f"plain.{extension}", tmp_path / f"dithered.{extension}"
    for path, dither in ((plain, False), (dithered, True)):
        matchering.process(str(audio.target), str(audio.reference), [Result(str(path), subtype, dither=dither)])

    assert not np.array_equal(integers(plain, subtype), integers(dithered, subtype))


@pytest.mark.parametrize(("subtype", "extension"), OUTPUTS)
def test_dither_on_silence_has_an_rms_of_half_an_lsb(tmp_path, subtype: str, extension: str) -> None:
    signal = quiet_signal(subtype)
    assert not saved(tmp_path, signal, subtype, extension, False)[SILENCE].any()
    noise = saved(tmp_path, signal, subtype, extension, True)[SILENCE]
    # -1, 0 and +1 with probabilities 1/8, 3/4 and 1/8
    assert set(np.unique(noise)) == {-1, 0, 1}
    assert np.sqrt(np.mean(noise**2)) == pytest.approx(0.5, abs=0.05)
    assert abs(noise.mean()) < 0.05


@pytest.mark.parametrize(("subtype", "extension"), OUTPUTS)
def test_a_quiet_fade_keeps_its_average_level(tmp_path, subtype: str, extension: str) -> None:
    signal = quiet_signal(subtype)
    level = (FADE / steps(subtype))[..., 0].mean() * steps(subtype)
    # Without dither this fade quantizes to silence
    assert not saved(tmp_path, signal, subtype, extension, False)[QUIET].any()
    assert saved(tmp_path, signal, subtype, extension, True)[QUIET].mean() == pytest.approx(level, abs=0.01)


@pytest.mark.parametrize(("subtype", "extension"), OUTPUTS)
def test_left_and_right_get_different_noise(tmp_path, subtype: str, extension: str) -> None:
    signal = quiet_signal(subtype)
    plain = saved(tmp_path, signal, subtype, extension, False)
    dithered = saved(tmp_path, signal, subtype, extension, True)
    assert np.array_equal(plain[:, 0], plain[:, 1])
    assert not np.array_equal(dithered[QUIET, 0], dithered[QUIET, 1])


@pytest.mark.parametrize(("subtype", "extension"), OUTPUTS)
def test_a_signal_above_full_scale_saturates_instead_of_wrapping(tmp_path, subtype: str, extension: str) -> None:
    signal = np.vstack((np.full((1000, 2), 1.5), np.full((1000, 2), -1.5)))
    written = saved(tmp_path, signal, subtype, extension, True)
    assert (written[:1000] == steps(subtype) - 1).all()
    assert (written[1000:] == -steps(subtype)).all()


@pytest.mark.parametrize("subtype", ["pcm_16", "Pcm_24"])
def test_dither_accepts_the_same_subtype_spellings_as_soundfile(audio, tmp_path: Path, subtype: str) -> None:
    mixed = Result(tmp_path / "mixed.wav", subtype, dither=True)
    upper = Result(tmp_path / "upper.wav", subtype.upper(), dither=True)
    report = matchering.process(audio.target, audio.reference, [mixed, upper])
    assert [r.dither for r in report.results] == [True, True]
    assert Path(mixed.file).read_bytes() == Path(upper.file).read_bytes()


def test_save_can_dither_a_mono_array(tmp_path: Path) -> None:
    path = tmp_path / "mono.wav"
    save(path, np.zeros(RATE), RATE, "PCM_16", dither=True)
    values, rate = sf.read(path, dtype="int16")
    assert rate == RATE and values.shape == (RATE,)
    assert set(np.unique(values)) == {-1, 0, 1}


def test_save_leaves_the_audio_as_it_was(tmp_path) -> None:
    signal = quiet_signal("PCM_16")
    before = signal.copy()
    save(tmp_path / "out.wav", signal, RATE, "PCM_16", dither=True)
    assert np.array_equal(signal, before)


def test_dither_has_a_fixed_seed(tmp_path) -> None:
    # Pin the first six frames of a constant 0.25 LSB signal
    signal = np.full((6, 2), 0.25 / 2**15)
    assert saved(tmp_path, signal, "PCM_16", "wav", True).astype(int).T.tolist() == [
        [0, 0, 0, 0, -1, 1],
        [0, 0, 1, 0, 0, 0],
    ]


@pytest.mark.parametrize(("extension", "subtype"), [("wav", "FLOAT"), ("mp3", "MPEG_LAYER_III"), ("ogg", "VORBIS")])
def test_float_and_lossy_outputs_ignore_the_dither_flag(audio, tmp_path, extension: str, subtype: str) -> None:
    if not sf.check_format(extension, subtype):
        pytest.skip(f"this libsndfile cannot write {subtype}")
    plain, flagged = tmp_path / f"plain.{extension}", tmp_path / f"flagged.{extension}"
    for path, dither in ((plain, False), (flagged, True)):
        matchering.process(str(audio.target), str(audio.reference), [Result(str(path), subtype, dither=dither)])

    # A float WAV header can include a timestamp, so compare the decoded samples
    assert np.array_equal(sf.read(plain)[0], sf.read(flagged)[0])


def test_the_report_says_where_dither_was_applied(audio, tmp_path) -> None:
    outputs = [
        pcm16(str(tmp_path / "16.wav"), dither=True),
        pcm24(str(tmp_path / "24.flac"), dither=True),
        Result(str(tmp_path / "32.wav"), "FLOAT", dither=True),
    ]
    report = matchering.process(str(audio.target), str(audio.reference), outputs, measure_loudness=True)
    assert [item.dither for item in report.results] == [True, True, False]
    assert [item["dither"] for item in report.to_dict()["results"]] == [True, True, False]
    # Measure loudness before adding dither
    plain = matchering.process(
        str(audio.target), str(audio.reference), [pcm16(str(tmp_path / "plain.wav"))], measure_loudness=True
    )
    assert (plain.target, plain.results[0].loudness) == (report.target, report.results[0].loudness)


def test_results_of_one_call_match_separate_calls(audio, tmp_path) -> None:
    outputs = [
        pcm16(str(tmp_path / "16.wav"), dither=True),
        pcm24(str(tmp_path / "24.wav"), dither=True),
        Result(str(tmp_path / "32.wav"), "FLOAT"),
    ]
    matchering.process(str(audio.target), str(audio.reference), outputs)
    for number, output in enumerate(outputs):
        alone = tmp_path / f"alone{number}{Path(output.file).suffix}"
        matchering.process(
            str(audio.target), str(audio.reference), [Result(str(alone), output.subtype, dither=output.dither)]
        )
        assert np.array_equal(sf.read(output.file)[0], sf.read(alone)[0])


@pytest.mark.parametrize("which", ["preview_target", "preview_result"])
def test_a_preview_follows_the_dither_setting_of_its_result(audio, tmp_path, which: str) -> None:
    previews = []
    for dither in (False, True, False):
        preview = pcm16(str(tmp_path / f"{which}{len(previews)}.wav"), dither=dither)
        matchering.process(
            str(audio.target),
            str(audio.reference),
            [pcm16(str(tmp_path / "master.wav"))],
            preview_target=preview if which == "preview_target" else None,
            preview_result=preview if which == "preview_result" else None,
        )
        previews.append(Path(preview.file).read_bytes())
    assert previews[0] == previews[2]
    assert previews[1] != previews[0]


def test_dither_applies_to_16_and_24_bit_integer_output_only() -> None:
    assert not Result("out.wav", "PCM_16").dithered
    assert not Result("out.wav", "PCM_16").dither
    assert pcm16("out.wav", dither=True).dithered
    assert pcm24("out.flac", dither=True).dithered
    assert not Result("out.wav", "FLOAT", dither=True).dithered
    assert not Result("out.mp3", "MPEG_LAYER_III", dither=True).dithered


def test_the_log_names_the_dither(audio, tmp_path, log) -> None:
    matchering.process(
        str(audio.target),
        str(audio.reference),
        [pcm16(str(tmp_path / "plain.wav")), pcm16(str(tmp_path / "dithered.wav"), dither=True)],
    )
    assert log.debug_text().count("Dithering the RESULT with TPDF noise before PCM_16...") == 1
