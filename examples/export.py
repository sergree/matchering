"""Export listening copies, a DAW track and matching previews in one pass."""

from pathlib import Path

import matchering as mg

output = Path("masters/export")
if output.exists():
    raise SystemExit(f"Move {output} or choose a new output folder first.")

mg.process(
    target="mix.wav",
    reference="reference.wav",
    results=[
        mg.pcm16(output / "master-16.wav"),
        mg.pcm24(output / "master-24.wav"),
        mg.pcm24(output / "master.flac"),
        # Keep peaks above full scale intact for the limiter in your DAW
        mg.Result(output / "session.wav", "FLOAT", use_limiter=False, normalize=False),
    ],
    preview_target=mg.pcm16(output / "before.flac"),
    preview_result=mg.pcm16(output / "after.flac"),
)
print(f"Saved four exports and two previews in {output}")
