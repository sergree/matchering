:description: Call matchering.process in Python to master audio with a
    reference track. Export multiple WAV files and previews in one pass.

Mastering
=========

Import Matchering as ``mg``. A single :func:`~matchering.process` call can
export several versions of a mix and a pair of previews at the same time.

.. testcode::

   import matchering as mg

   report = mg.process(
       "mix.wav",
       "reference.wav",
       [mg.pcm16("listening.wav"), mg.pcm24("archive.wav")],
       preview_target=mg.pcm16("before.wav"),
       preview_result=mg.pcm16("after.wav"),
   )

You can :doc:`adjust the settings <settings>`, :doc:`save a reference
profile <profiles>` or :doc:`inspect the report <reports>`.

.. warning::

   Python writes directly to the paths you provide. Keep all output and
   preview paths distinct from each other and from the input files.

.. autofunction:: matchering.process

Output files
------------

.. autofunction:: matchering.pcm16

.. autofunction:: matchering.pcm24

.. autoclass:: matchering.Result
   :members: dithered
