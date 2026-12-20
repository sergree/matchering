Recipes
========

Pick a recipe and use the command line or Python. See :doc:`installation`
for setup options. Choose fresh output names before you run the Python
examples. They overwrite existing files.

One reference for an album
--------------------------

Put your tracks in ``mixes/`` and keep ``reference.wav`` outside it.
This command includes subfolders and writes 16-bit and 24-bit WAVs to
``masters/``. Matchering analyzes the reference once per processing rate
and FFT size.

.. code-block:: shell

   matchering mixes/ reference.wav masters/ --recursive -b 16 -b 24

Working across sessions? Save a :class:`~matchering.Profile`. It holds
the measurements, so you can leave the reference track on the studio machine.

.. code-block:: shell

   matchering profile reference.wav -o album.mgprofile
   matchering mix.wav album.mgprofile track-01.wav -b 24

In Python, reuse the same profile for two mixes, ``a.wav`` and ``b.wav``.
The call to ``save`` keeps a copy for next time.

.. testcode::

   import matchering as mg

   profile = mg.analyze("reference.wav")
   profile.save("session.mgprofile")
   for name in ("a", "b"):
       mg.process(f"{name}.wav", profile, [mg.pcm24(f"masters/{name}.wav")])

To use the profile at a different sample rate, analyze the original audio
again. See :doc:`api/profiles` for a 96 kHz example.

.. _two-references:

Level from one track, EQ from another
-------------------------------------

Here ``level.wav`` sets the level and ``tone.wav`` supplies the EQ curve.
Weights follow the order of the tracks. Use ``1,0`` to take the level
from the first track and ``0,1`` to take the EQ from the second.

.. code-block:: shell

   matchering mix.wav level.wav split.wav -b 24 --reference tone.wav --weights-levels 1,0 --weights-frequencies 0,1

.. testcode::

   import matchering as mg

   report = mg.process(
       "mix.wav",
       ["level.wav", "tone.wav"],
       [mg.pcm24("split-python.wav")],
       reference_weights_levels=[1, 0],
       reference_weights_frequencies=[0, 1],
   )

A blend works too. ``[7, 3]`` gives the first track 70% of the weight.
If you omit either list, that part of the match uses equal weights.

Leave room for a DAW session
----------------------------

Export a 32-bit floating-point WAV with the limiter and final peak
normalization off. This keeps peaks above full scale intact for further
processing. Bring the level down in your DAW before converting to integer PCM.

.. code-block:: shell

   matchering mix.wav reference.wav session.wav -b 32 --no-limiter --dont-normalize

.. testcode::

   import matchering as mg

   output = mg.Result("session-python.wav", "FLOAT", use_limiter=False, normalize=False)
   report = mg.process("mix.wav", "reference.wav", [output])

With only ``--no-limiter``, Matchering still peak-normalizes the result.

Master a Suno track
-------------------

Use the highest-quality export you have. Start with the default EQ strength.

.. code-block:: shell

   matchering suno.wav reference.wav trial.wav --preview --report trial.json

Compare the preview with the same passage in the original at a similar
listening level. Listen to cymbal hits and the "s" sounds in the vocals.
If they sound harsher in the master, try ``--eq-strength 0.5``. Give both
the master and the report new names, such as ``gentler.wav`` and
``gentler.json``. If the original already sounds brittle, try a darker
reference. Mastering can't separate a glitch from the instrument that
plays over it.

To check loudness and peak gain reduction, open ``trial.json`` with
:ref:`the Python example for CLI reports <cli-reports>`.
