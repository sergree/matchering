Recipes
========

These commands assume you have :doc:`installed Matchering <installation>`.
The Python examples use fresh output names. Choose your own paths before
running them on a real session.

One reference for an album
--------------------------

For one batch, point the command at a folder. Matchering reuses the
reference analysis for each processing rate and FFT size.

.. code-block:: shell

   matchering mixes/ reference.wav masters/ --recursive -b 16 -b 24

For sessions on different days, save a :class:`~matchering.Profile`. You
can leave the reference track on the studio machine.

.. code-block:: shell

   matchering profile reference.wav -o album.mgprofile
   matchering mix.wav album.mgprofile track-01.wav -b 24

In Python the profile can stay in memory. This example also saves it for
the next session.

.. testcode::

   import matchering as mg

   profile = mg.analyze("reference.wav")
   profile.save("album.mgprofile")
   for name in ("a", "b"):
       mg.process(f"{name}.wav", profile, [mg.pcm24(f"masters/{name}.wav")])

To use the profile at a different sample rate, analyze the original audio
again. See :doc:`api/profiles` for a 96 kHz example.

.. _two-references:

Level from one track, EQ from another
-------------------------------------

Here ``level.wav`` sets the level and ``tone.wav`` supplies the EQ curve.
Weights follow the order of the references, starting with the positional one.

.. code-block:: shell

   matchering mix.wav level.wav master.wav --reference tone.wav --weights-levels 1,0 --weights-frequencies 0,1

.. testcode::

   import matchering as mg

   report = mg.process(
       "mix.wav",
       ["level.wav", "tone.wav"],
       [mg.pcm24("master.wav")],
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

   output = mg.Result("session.wav", "FLOAT", use_limiter=False, normalize=False)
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

Use :doc:`the report <api/reports>` to check loudness and peak reduction.
