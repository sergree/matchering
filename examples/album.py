"""Master a folder of mixes with one reference profile."""

from pathlib import Path

import matchering as mg

output = Path("masters/album")
if output.exists():
    raise SystemExit(f"Move {output} or choose a new output folder first.")

mixes = sorted(path for path in Path("mixes").glob("*") if path.is_file() and path.suffix.lower() == ".wav")
if not mixes:
    raise SystemExit("Put your WAV files in mixes/ first.")

# In your next session, load the saved profile with mg.Profile.load()
profile = mg.analyze("reference.wav")
profile.save(output / "album.mgprofile")

for mix in mixes:
    master = output / mix.name
    mg.process(mix, profile, [mg.pcm24(master)])
    print(master)
