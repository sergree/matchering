# Matchering examples

Put your tracks in the repository root and run the commands below with
[uv](../CONTRIBUTING.md#set-up-your-environment). Each script writes to its
own folder under `masters/`. To run it again, move that folder or change
`output` in the script.

| Script | Inputs | Run |
| --- | --- | --- |
| [Export](export.py) | `mix.wav`, `reference.wav` | `uv run examples/export.py` |
| [Master an album](album.py) | `mixes/*.wav`, `reference.wav` | `uv run examples/album.py` |
| [Use two references](multiple_references.py) | `mix.wav`, `reference.wav`, `tone.wav` | `uv run examples/multiple_references.py` |
| [Compare EQ strengths](compare_eq.py) | `mix.wav`, `reference.wav` | `uv run examples/compare_eq.py` |

Already have Matchering 2.1 installed? Copy a script into your session folder
and run it there with Python, for example `python export.py`.

## What you get

- **Export.** Compare `before.flac` and `after.flac` at similar playback levels.
  They cover the same passage. You also get 16-bit and 24-bit WAVs, a 24-bit FLAC
  and a 32-bit float `session.wav` with the limiter and peak normalization off.
  Turn down `session.wav` in your DAW if it peaks above full scale.
- **Album.** Keep `reference.wav` outside `mixes/`. Each mix gets a 24-bit master.
  The script analyzes the reference once. Load `masters/album/album.mgprofile`
  with `mg.Profile.load()` to reuse it in your next session.
- **Two references.** Both masters take their level from `reference.wav`.
  For EQ, `split.wav` uses only `tone.wav`. In `blend.wav`, the EQ weights
  are 25% for `reference.wav` and 75% for `tone.wav`.
- **EQ strength.** Compare the same chorus at 0, 0.5 and 1. At zero, level
  matching and limiting still apply. The script prints integrated loudness
  (LUFS) and true peak (dBTP) before encoding. Match playback levels by ear.
  Louder has a way of winning.
