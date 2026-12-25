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

# Executed by check_wasm.py in Pyodide's in-memory filesystem

import sys
from contextlib import chdir
from tempfile import TemporaryDirectory

if sys.platform != "emscripten" or not __debug__:
    raise RuntimeError("Run this test through check_wasm.py in Pyodide with assertions enabled.")

import numpy as np
import soundfile as sf

import matchering as mg
from matchering.preview_creator import create_preview

RATE = 44_100


def read_wav(path: str, bits: int, seconds: int) -> np.ndarray:
    with sf.SoundFile(path) as audio:
        assert (audio.format, audio.subtype, audio.samplerate) == ("WAV", f"PCM_{bits}", RATE), path
        samples = audio.read()
    assert samples.shape == (RATE * seconds, 2), path
    assert np.isfinite(samples).all() and np.max(np.abs(samples)) > 0.01, path
    return samples


def master_pair() -> None:
    rng = np.random.default_rng(42)
    mix = rng.normal(0, 0.02, (48_000 * 35, 2))
    mix[: 48_000 * 5] = 0
    sf.write("mix.wav", mix, 48_000)
    sf.write("reference.wav", rng.normal(0, 0.08, (RATE * 30, 2)), RATE)
    mg.process(
        "mix.wav",
        "reference.wav",
        [mg.pcm16("16.wav"), mg.pcm24("24.wav")],
        preview_target=mg.pcm16("a.wav"),
        preview_result=mg.pcm16("b.wav"),
    )
    master = read_wav("24.wav", 24, 35)
    np.testing.assert_allclose(read_wav("16.wav", 16, 35), master, atol=2 / 32768)
    original, _ = mg.check(*sf.read("mix.wav"), mg.Config(), "target")
    assert np.max(np.abs(master - original)) > 0.01, "The master sounds identical to the mix"

    # Only the last window skips the silence. Compare both sources between the one-second fades.
    for path, source in (("a.wav", original), ("b.wav", master)):
        preview = read_wav(path, 16, 30)
        expected = source[-len(preview) :]
        np.testing.assert_allclose(preview[RATE:-RATE], expected[RATE:-RATE], atol=2 / 32768, err_msg=path)


def long_preview() -> None:
    # At 8:55 the 102 overlapping stereo windows would exceed the wasm32 index limit
    track = np.zeros((535 * RATE, 2))
    track[-5 * RATE :] = 0.5
    create_preview(track, track, mg.Config(), None, mg.pcm16("last.wav", dither=False))
    preview = read_wav("last.wav", 16, 30)
    assert (preview[-2 * RATE] == 0.5).all(), "Expected the last window"


assert np.dtype(np.intp).itemsize == 4, "Expected 32-bit NumPy indices"
with TemporaryDirectory() as folder, chdir(folder):
    master_pair()
    long_preview()
