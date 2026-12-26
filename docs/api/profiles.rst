:description: Analyze one or more reference tracks in Python. Save the
    measurements in a .mgprofile file and reuse them without the original
    audio.

Reference profiles
==================

A profile is a snapshot of a reference analysis. It stores measurements
in a ``.mgprofile`` JSON file. You can apply one to a new mix without the
original audio.

From the CLI to Python
----------------------

.. code-block:: shell

   matchering profile reference.wav -o studio-96k.mgprofile --sample-rate 96000

Use the same sample rate and FFT size in Python. Setting ``fft_size="auto"``
selects the same window as the CLI.

.. testsetup::

   from matchering.cli import main
   assert main(["profile", "reference.wav", "-o", "studio-96k.mgprofile", "--sample-rate", "96000", "-q"]) == 0

.. testcode::

   import matchering as mg

   settings = mg.Config(internal_sample_rate=96000, fft_size="auto")
   profile = mg.Profile.load("studio-96k.mgprofile")
   report = mg.process("mix.wav", profile, [mg.pcm24("studio-96k.wav")], config=settings)

You can also pass the profile path directly as the reference. If you get
:doc:`error 4108 <../codes>`, compare ``profile.internal_sample_rate`` and
``profile.fft_size`` with the settings used for the mix.

Only the rate and FFT size are checked for a 4108 mismatch. The original
``threshold`` and ``max_piece_size`` already shaped the saved analysis.
To change their effect on the reference, create a new profile.

Checking a profile before a batch
---------------------------------

If you're about to queue an album, you can check the profile before
loading the first mix.

.. testcode::

   profile.validate(settings)

The check returns ``None`` on success and raises :exc:`~matchering.ModuleError`
on a mismatch or unusable measurement. :func:`~matchering.process` checks
the profile automatically. It can still encounter errors specific to a mix.

Combining references
--------------------

Suppose a profile gives track A 70% of the level weight and track B 30%.
Pass ``[profile, "c.wav"]`` with equal weights and the profile gets half
the total. A contributes 35%, B contributes 15% and C contributes 50%.
EQ weights work independently.

.. autofunction:: matchering.analyze

.. autoclass:: matchering.Profile
   :members: load, validate, save
