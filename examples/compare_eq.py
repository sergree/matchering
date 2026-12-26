"""Compare loudness and true peak at three EQ strengths."""

from pathlib import Path

import matchering as mg


def reading(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.2f}"


output = Path("masters/compare_eq")
if output.exists():
    raise SystemExit(f"Move {output} or choose a new output folder first.")

profile = mg.analyze("reference.wav")
for strength in (0.0, 0.5, 1.0):
    master = output / f"eq-{strength}.wav"
    report = mg.process(
        target="mix.wav",
        reference=profile,
        results=[mg.pcm24(master)],
        config=mg.Config(eq_strength=strength),
        measure_loudness=True,
    )
    loudness = report.results[0].loudness
    if loudness is not None:
        print(f"{master}  {reading(loudness.integrated_lufs):>6} LUFS  {reading(loudness.true_peak_db):>6} dBTP")
