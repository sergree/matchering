# -*- coding: utf-8 -*-

"""
Matchering - Audio Matching and Mastering Python Library
Copyright (C) 2016-2022 Sergree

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

# Synthetic audio for the regression stand. Every run writes the same files:
# fixed seeds, bar after bar, no FFT and no BLAS. The audio never enters git,
# only its hashes do (synthetic.toml, see --write-manifest).

import argparse
import hashlib
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import soundfile as sf
import tomllib
from scipy.signal import lfilter

MANIFEST = Path(__file__).with_name("synthetic.toml")
TAIL = 0.5
NOISE = 1e-5
CHORDS = ((45, 57, 60, 64), (41, 53, 57, 60), (48, 60, 64, 67), (43, 55, 59, 62))
BASS = (33, 29, 36, 31)
LEAD = (69, 72, 76, 74, 72, 69, 67, 69)


@dataclass(frozen=True)
class Track:
    name: str
    seconds: float
    samplerate: int
    style: str
    seed: int
    bpm: float = 120.0
    drive: float = 1.0
    level: float = 0.8
    bright: float = 1.0
    bass: float = 1.0
    boost: float = 1.0
    mono: bool = False
    notes: tuple = (110.0, 440.0, 1650.0)

    @property
    def beat(self) -> int:
        return round(60.0 / self.bpm * self.samplerate)

    @property
    def bar(self) -> int:
        return 4 * self.beat

    @property
    def frames(self) -> int:
        return round(self.seconds * self.samplerate)


FILES = (
    Track("t_elec_44100.wav", 240, 44100, "electronic", 11, level=0.42),
    Track("r_elec_44100.wav", 210, 44100, "electronic", 21, drive=2.5, level=0.98, bright=1.5),
    Track("t_rock_44100.wav", 240, 44100, "rock", 12, bpm=112.5, level=0.42),
    Track("r_rock_44100.wav", 210, 44100, "rock", 22, bpm=112.5, drive=2.5, boost=1.4, level=0.98, bright=1.3),
    Track("t_acou_44100.wav", 240, 44100, "acoustic", 13, bpm=90, level=0.8),
    Track("r_acou_44100.wav", 210, 44100, "acoustic", 23, bpm=90, drive=2.5, boost=2.2, level=0.98, bright=1.3),
    Track("t_sparse_44100.wav", 60, 44100, "drums", 41),
    Track("r_loud_44100.wav", 60, 44100, "electronic", 31, bpm=140, drive=3.0, boost=1.3, level=0.98, bright=1.2),
    Track("t_elec60_44100.wav", 60, 44100, "electronic", 17, level=0.42),
    Track("r_elec60_44100.wav", 60, 44100, "electronic", 27, drive=2.5, level=0.98, bright=1.5),
    Track("t_elec_48000.wav", 60, 48000, "electronic", 14, level=0.42),
    Track("r_elec_48000.wav", 60, 48000, "electronic", 24, drive=2.5, level=0.98, bright=1.5),
    Track("t_elec_96000.wav", 30, 96000, "electronic", 15, level=0.42),
    Track("t_mono_44100.wav", 60, 44100, "electronic", 16, level=0.42, mono=True),
    Track("r_mono_44100.wav", 60, 44100, "electronic", 26, drive=2.5, level=0.98, bright=1.5, mono=True),
    Track("t_long_44100.wav", 900, 44100, "electronic", 18, level=0.42),
    Track("t_short_44100.wav", 5000 / 44100, 44100, "burst", 51),
    Track("r_short_44100.wav", 6000 / 44100, 44100, "burst", 52, notes=(130.8, 523.3, 1975.5)),
)
# Files made from others, not rendered: name -> (source, kind)
DERIVED = (
    ("r_hot_44100.wav", "r_elec60_44100.wav", "hot"),
    ("t_elec60_44100.mp3", "t_elec60_44100.wav", "mp3"),
    ("r_elec60_44100.mp3", "r_elec60_44100.wav", "mp3"),
)
# mp3 bytes depend on the encoder build, so their hashes are informational only
EXACT = {track.name for track in FILES} | {name for name, _, kind in DERIVED if kind == "hot"}


def midi(note: int) -> float:
    return 440.0 * 2.0 ** ((note - 69) / 12.0)


def _rng(track: Track, *keys: int) -> np.random.Generator:
    return np.random.default_rng([track.seed, *keys])


def _lowpass(x: np.ndarray, cutoff: float, sr: int, state: dict, key: str) -> np.ndarray:
    a = np.exp(-2.0 * np.pi * cutoff / sr)
    y, state[key] = lfilter([1.0 - a], [1.0, -a], x, zi=state.get(key, np.zeros(1)))
    return y


def _kick(sr: int) -> np.ndarray:
    t = np.arange(int(0.35 * sr)) / sr
    sweep = np.exp(-t * 28.0)
    phase = 2.0 * np.pi * (48.0 * t + (110.0 / 28.0) * (1.0 - sweep))
    return np.sin(phase) * np.exp(-t * 11.0)


def _snare(sr: int, track: Track, bar: int, key: int) -> np.ndarray:
    t = np.arange(int(0.2 * sr)) / sr
    noise = _rng(track, bar, key, 1).standard_normal(t.size)
    return (0.8 * noise + 0.6 * np.sin(2.0 * np.pi * 185.0 * t) * np.exp(-t * 11.0)) * np.exp(-t * 17.0)


def _hat(sr: int, track: Track, bar: int, key: int, open_: bool = False) -> np.ndarray:
    t = np.arange(int((0.18 if open_ else 0.05) * sr)) / sr
    noise = _rng(track, bar, key, 2).standard_normal(t.size)
    a = np.exp(-2.0 * np.pi * 7000.0 / sr)
    gain = (1.0 + a) / 2.0
    return lfilter([gain, -gain], [1.0, -a], noise * np.exp(-t * (18.0 if open_ else 70.0)))


def _bass_note(freq: float, sr: int, amount: float, length: float = 0.24) -> np.ndarray:
    t = np.arange(int(length * sr)) / sr
    x = np.sin(2.0 * np.pi * freq * t) + 0.6 * amount * (2.0 * np.mod(freq * t, 1.0) - 1.0)
    a = np.exp(-2.0 * np.pi * 300.0 / sr)
    return lfilter([1.0 - a], [1.0, -a], x) * np.exp(-t * 5.0)


def _pluck(freq: float, sr: int, bright: float) -> np.ndarray:
    t = np.arange(int(1.4 * sr)) / sr
    out = np.zeros_like(t)
    for k in range(1, 9):
        out += (bright ** (k - 1) / k) * np.sin(2.0 * np.pi * freq * k * t) * np.exp(-t * (2.2 + 1.6 * k))
    return out * 0.55


def _osc(kind: str, freq: float, t: np.ndarray) -> np.ndarray:
    phase = np.mod(freq * t, 1.0)
    if kind == "sine":
        return np.sin(2.0 * np.pi * phase)
    if kind == "tri":
        return 1.0 - 4.0 * np.abs(phase - 0.5)
    return 2.0 * phase - 1.0


def _add(buf: np.ndarray, start: int, hit: np.ndarray) -> None:
    end = min(start + hit.size, buf.size)
    if start < end:
        buf[start:end] += hit[: end - start]


def _place(
    left: np.ndarray, right: np.ndarray, start: int, hit: np.ndarray, gl: float = 1.0, gr: float | None = None
) -> None:
    _add(left, start, hit * gl)
    _add(right, start, hit * (gl if gr is None else gr))


def _parts(track: Track, bar: int) -> tuple[int, float, float]:
    section = (bar // 8) % 4
    music = (0.6, 1.0, 0.8, 0.95)[section]
    drums = (0.75, 1.0, 0.85, 1.0)[section]
    return (bar // 2) % 4, music, drums


def _electronic(track: Track, bar: int, t: np.ndarray, state: dict) -> tuple[np.ndarray, np.ndarray]:
    sr, beat = track.samplerate, track.beat
    ci, music, drums = _parts(track, bar)
    chord = CHORDS[ci]
    left = np.zeros(t.size)
    right = np.zeros(t.size)
    kick = _kick(sr)
    for i in range(4):
        _place(left, right, i * beat, kick, 0.95 * drums)
    for i in (1, 3):
        _place(left, right, i * beat, _snare(sr, track, bar, i), 0.55 * drums)
    for i in range(8):
        gain = drums * (0.42 if i % 2 else 0.18)
        _place(left, right, i * beat // 2, _hat(sr, track, bar, i, open_=(bar % 2 == 1 and i == 7)), gain * 0.8, gain)
    root = midi(BASS[ci])
    for i in range(1, 8, 2):
        _place(left, right, i * beat // 2, _bass_note(root, sr, track.bass), 0.55 * music)
    pad_l = np.zeros(t.size)
    pad_r = np.zeros(t.size)
    for note in chord:
        freq = midi(note)
        pad_l += _osc("sine", freq * 1.003, t)
        pad_r += _osc("sine", freq * 0.997, t)
    pad = 0.075 * music * (1.0 + 0.25 * np.sin(2.0 * np.pi * 0.23 * t))
    left += pad_l * pad
    right += pad_r * pad
    for i in range(16):
        hit = _osc("sine", midi(chord[2 + i % 2] + 12 * ((i // 2) % 2)), t[: int(0.1 * sr)]) * np.exp(
            -np.arange(int(0.1 * sr)) / sr * 32.0
        )
        gain = 0.13 * track.bright * music
        _place(left, right, i * beat // 4, hit, gain * (0.9 if i % 2 else 0.4), gain * (0.4 if i % 2 else 0.9))
    return left, right


def _rock(track: Track, bar: int, t: np.ndarray, state: dict) -> tuple[np.ndarray, np.ndarray]:
    sr, beat = track.samplerate, track.beat
    ci, music, drums = _parts(track, bar)
    section = (bar // 8) % 4
    left = np.zeros(t.size)
    right = np.zeros(t.size)
    kick = _kick(sr)
    for pos in (0, 5, 7, 10):
        _place(left, right, pos * beat // 2, kick, 0.95 * drums)
    for i in (1, 3):
        _place(left, right, i * beat, _snare(sr, track, bar, i + 10), 0.7 * drums)
    for i in range(8):
        _place(left, right, i * beat // 2, _hat(sr, track, bar, i + 20), 0.2 * drums, 0.26 * drums)
    guitar = np.zeros(t.size)
    root = midi(CHORDS[ci][0] + 12)
    for i in range(8):
        open_ = i in (0, 4) or (bar % 2 == 0 and i == 6)
        n = int((0.45 if open_ else 0.12) * sr)
        tt = np.arange(n) / sr
        chord = _osc("saw", root, tt) + _osc("saw", root * 1.5, tt) + _osc("saw", root * 2.0, tt)
        _add(guitar, i * beat // 2, chord * np.exp(-tt * (4.0 if open_ else 45.0)))
    guitar = _lowpass(np.tanh(guitar * 3.0), 3400.0 * track.bright, sr, state, "guitar")
    left += guitar * 0.24 * music
    right += guitar * 0.28 * music
    low = midi(CHORDS[ci][0] - 12)
    for i in range(8):
        _place(left, right, i * beat // 2, _bass_note(low * (2.0 if i % 4 else 1.0), sr, track.bass, 0.2), 0.55 * music)
    if section in (1, 3):
        for i in range(4):
            n = int(0.4 * sr)
            tt = np.arange(n) / sr
            _place(
                left, right, i * beat, _osc("tri", midi(LEAD[(bar * 4 + i) % 8]), tt) * np.exp(-tt * 4.0), 0.2 * music
            )
    return left, right


def _acoustic(track: Track, bar: int, t: np.ndarray, state: dict) -> tuple[np.ndarray, np.ndarray]:
    sr, beat = track.samplerate, track.beat
    ci = (bar // 2) % 4
    section = (bar // 8) % 4
    music = (0.45, 1.0, 0.7, 0.9)[section]
    chord = CHORDS[ci]
    left = np.zeros(t.size)
    right = np.zeros(t.size)
    for i in range(8):
        note = chord[(0, 1, 2, 3, 2, 1, 3, 2)[i]] + 12 * ((bar + i) % 2)
        gain = 0.5 * music
        _place(
            left,
            right,
            i * beat // 2,
            _pluck(midi(note), sr, 0.7 * track.bright),
            gain * (0.8 if i % 2 else 0.35),
            gain * (0.35 if i % 2 else 0.8),
        )
    pad_l = np.zeros(t.size)
    pad_r = np.zeros(t.size)
    for note in chord[1:]:
        freq = midi(note)
        pad_l += _osc("sine", freq * 1.002, t)
        pad_r += _osc("sine", freq * 0.998, t)
    pad = 0.04 * music * (1.0 + 0.3 * np.sin(2.0 * np.pi * 0.17 * t))
    left += pad_l * pad
    right += pad_r * pad
    for i in (0, 2):
        _place(left, right, i * beat, _bass_note(midi(BASS[ci] + 12), sr, 0.0, 0.9), 0.5 * music)
    for i in (0, 2):
        n = int(0.25 * sr)
        tt = np.arange(n) / sr
        _place(
            left,
            right,
            i * beat,
            _lowpass(_rng(track, bar, i, 3).standard_normal(n), 5000.0, sr, {}, "x") * np.exp(-tt * 25.0),
            0.3,
        )
    return left, right


def _drums(track: Track, bar: int, t: np.ndarray, state: dict) -> tuple[np.ndarray, np.ndarray]:
    sr, beat = track.samplerate, track.beat
    left = np.zeros(t.size)
    right = np.zeros(t.size)
    n = int(0.06 * sr)
    tt = np.arange(n) / sr
    _place(left, right, 0, _kick(sr), 0.95)
    _place(left, right, 2 * beat, np.sin(2.0 * np.pi * 1700.0 * tt) * np.exp(-tt * 90.0), 0.5, 0.45)
    _place(left, right, 7 * beat // 2, _hat(sr, track, bar, 30), 0.3, 0.35)
    return left, right


def _burst(track: Track, bar: int, t: np.ndarray, state: dict) -> tuple[np.ndarray, np.ndarray]:
    low, mid, high = track.notes
    x = 0.6 * np.sin(2.0 * np.pi * low * t) + 0.3 * np.sin(2.0 * np.pi * mid * t) * (t > 0.03)
    x += 0.2 * np.sin(2.0 * np.pi * high * t) * (t > 0.06)
    x *= np.exp(-t * 8.0)
    return x, x * 0.9


STYLES: dict[str, Callable] = {
    "electronic": _electronic,
    "rock": _rock,
    "acoustic": _acoustic,
    "drums": _drums,
    "burst": _burst,
}


def _int16(x: np.ndarray) -> np.ndarray:
    return np.clip(np.rint(x * 32767.0), -32768.0, 32767.0).astype("<i2")


def _blocks(track: Track):
    """Yield (bar, block) with int16 samples; the last block may be shorter."""
    tail = int(TAIL * track.samplerate)
    carry = np.zeros((tail, 2))
    state: dict = {}
    done = bar = 0
    pre = track.boost * track.drive
    while done < track.frames:
        n = min(track.bar, track.frames - done)
        t = (bar * track.bar + np.arange(n + tail)) / track.samplerate
        left, right = STYLES[track.style](track, bar, t, state)
        stereo = np.stack([np.tanh(left * pre), np.tanh(right * pre)], axis=1) * track.level
        stereo += _rng(track, bar, 7).standard_normal(stereo.shape) * NOISE
        block = stereo[:n].copy()
        touch = min(n, carry.shape[0])
        block[:touch] += carry[:touch]
        carry = np.zeros_like(carry)
        carry[: stereo.shape[0] - n] = stereo[n:]
        if track.mono:
            block = (block[:, 0] + block[:, 1])[:, None] * 0.5
        yield bar, _int16(block)
        done += n
        bar += 1


def _write_wav(track: Track, path: Path) -> None:
    with sf.SoundFile(
        str(path), "w", samplerate=track.samplerate, channels=1 if track.mono else 2, subtype="PCM_16", format="WAV"
    ) as out:
        for _, block in _blocks(track):
            out.write(block)


def _read_int(path: Path) -> np.ndarray:
    with sf.SoundFile(str(path)) as f:
        return f.read(dtype="int16", always_2d=True)


def generate(folder: Path, only: set[str] | None = None) -> list[str]:
    """Write the files from `only` (default: every file) and return their names."""
    folder.mkdir(parents=True, exist_ok=True)
    wanted = {track.name for track in FILES} | {name for name, _, _ in DERIVED}
    only = wanted if only is None else only & wanted
    for track in FILES:
        if track.name in only:
            _write_wav(track, folder / track.name)
    data = {}
    for name, source, kind in DERIVED:
        if name not in only:
            continue
        if source not in data:
            data[source] = _read_int(folder / source).astype(np.float64) / 32767.0
        path = str(folder / name)
        if kind == "hot":
            x = data[source] / np.abs(data[source]).max()
            sf.write(path, _int16(x), 44100, subtype="PCM_16", format="WAV")
        else:
            sf.write(path, data[source], 44100, format="MP3", subtype="MPEG_LAYER_III")
    return sorted(only)


def sha256(path: Path) -> str:
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def manifest_text(folder: Path) -> str:
    lines = [
        "# Hashes of the synthetic audio. Written by:",
        "#     python tools/regress/synthetic.py <dir> --write-manifest",
        "# Rewrite it only together with an intended change of the generator.",
        "",
    ]
    names = [track.name for track in FILES] + [name for name, _, _ in DERIVED]
    for name in sorted(names):
        info = sf.info(str(folder / name))
        lines += ["[[file]]", f'name = "{name}"']
        if name not in EXACT:
            lines += ["# mp3 bytes depend on the encoder build: this hash is informational", "exact = false"]
        lines += [
            f'sha256 = "{sha256(folder / name)}"',
            f"frames = {info.frames}",
            f"samplerate = {info.samplerate}",
            f"channels = {info.channels}",
            f'subtype = "{info.subtype}"',
            "",
        ]
    return "\n".join(lines)


def verify(folder: Path, manifest: Path) -> tuple[list[str], list[str]]:
    """Return (problems, notes). The caller fails on any problem."""
    problems: list[str] = []
    notes: list[str] = []
    entries = tomllib.loads(manifest.read_text(encoding="utf-8"))["file"]
    listed = [entry["name"] for entry in entries]
    known = [track.name for track in FILES] + [name for name, _, _ in DERIVED]
    if sorted(listed) != sorted(known) or len(set(listed)) != len(listed):
        problems.append("the manifest lists other files than the generator does")
    for entry in entries:
        name = entry["name"]
        path = folder / name
        if not path.is_file():
            problems.append(f"{name}: missing")
            continue
        info = sf.info(str(path))
        facts = (info.frames, info.samplerate, info.channels, info.subtype)
        want = (entry["frames"], entry["samplerate"], entry["channels"], entry["subtype"])
        if facts != want:
            problems.append(f"{name}: is {facts}, the manifest says {want}")
            continue
        if sha256(path) != entry["sha256"]:
            if entry.get("exact", True):
                problems.append(f"{name}: sha256 differs from the manifest")
            else:
                notes.append(f"{name}: sha256 differs from the manifest (other encoder build, informational)")
    for path in sorted(folder.iterdir()) if folder.is_dir() else []:
        if path.is_file() and path.name not in listed:
            problems.append(f"{path.name}: not in the manifest")
    return problems, notes


def main() -> int:
    parser = argparse.ArgumentParser(description="Deterministic synthetic audio for the regression stand.")
    parser.add_argument("folder", type=Path)
    parser.add_argument("--force", action="store_true", help="rewrite every file even if they verify")
    parser.add_argument("--write-manifest", action="store_true", help="rewrite every file and synthetic.toml")
    args = parser.parse_args()
    folder: Path = args.folder
    if args.write_manifest or args.force:
        generate(folder)
    else:
        have = {track.name for track in FILES} | {name for name, _, _ in DERIVED}
        missing = {name for name in have if not (folder / name).is_file()}
        if missing:
            generate(folder, missing)
    if args.write_manifest:
        MANIFEST.write_text(manifest_text(folder), encoding="utf-8", newline="\n")
        print(f"wrote {MANIFEST.name}")
        return 0
    problems, notes = verify(folder, MANIFEST)
    if problems and not args.force:
        # One broken file is enough to doubt them all: build everything again and ask once more.
        print("synthetic audio does not match the manifest, regenerating...")
        generate(folder)
        problems, notes = verify(folder, MANIFEST)
    for note in notes:
        print(f"note: {note}")
    for problem in problems:
        print(f"PROBLEM: {problem}")
    print(f"synthetic audio in {folder}: {'OK' if not problems else 'FAILED'}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
