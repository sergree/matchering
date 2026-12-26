"""Keep the level reference fixed and blend two EQ curves."""

from pathlib import Path

import matchering as mg

output = Path("masters/multiple_references")
if output.exists():
    raise SystemExit(f"Move {output} or choose a new output folder first.")

# Both sets of weights follow the order of the references
references = [mg.analyze("reference.wav"), mg.analyze("tone.wav")]
for name, eq_weights in [("split", [0, 100]), ("blend", [25, 75])]:
    master = output / f"{name}.wav"
    mg.process(
        target="mix.wav",
        reference=references,
        results=[mg.pcm24(master)],
        reference_weights_levels=[100, 0],
        reference_weights_frequencies=eq_weights,
    )
    print(master)
