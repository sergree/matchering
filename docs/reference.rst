:description: Choose a reference track for mastering by comparing bass,
    arrangement and stereo width. Listen to the results at the same volume.

Choosing a reference
====================

Pick a finished track that sounds the way you want your mix to sound.
Listen to the busiest 20 seconds of each track. If one is a wall of
guitars and the other is mostly vocal and piano, keep looking.

What makes a good match?
------------------------

**Listen to the low end.**
    Compare the kick and bass at the same playback level. A similar key
    can help if both tracks lean on a sustained bass note. Matching keys
    is optional.

**Compare the arrangement.**
    Listen for similar amounts of vocal, percussion and sustained sound.
    A sparse verse and a dense drop play different roles in an average
    spectrum. Compare whole tracks with similar dynamics.

**Check the sides.**
    To keep a stereo mix wide, start with a stereo reference. With a single
    mono reference, full EQ strength collapses the stereo image to mono.
    A wide reference can bring up background noise in a nearly mono mix.
    See :ref:`how stereo width works <stereo-width>`.

A quick listening test
----------------------

Have two references in mind? Try them separately with the same mix and settings.
If you used ``uvx`` in the quick start, run ``uvx matchering`` here too.

.. code-block:: shell

   matchering mix.wav warm.wav warm-master.wav --preview
   matchering mix.wav bright.wav bright-master.wav --preview

Listen to ``warm-master.preview.wav`` and ``bright-master.preview.wav``.
Matchering picks the loudest part of each master, so the two excerpts
can start at different times.
For a closer comparison, line up the full masters in your digital audio
workstation (DAW) and match their playback levels.

Like the tone of one and the loudness of the other?
:ref:`Use separate references for level and EQ <two-references>`.

Even in `Benn Jordan's blind test <https://www.youtube.com/watch?v=wZRV2H4PK0Q&t=1061s>`_,
finding a suitable reference took some work. It's worth auditioning a few
before changing the settings.
