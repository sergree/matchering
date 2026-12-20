Choosing a reference
====================

Pick a finished track that sounds the way you want your mix to sound.
Start with the busiest 20 seconds of each track. If one is a wall of guitars
and the other is mostly vocal and piano, keep looking.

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
    A wide chorus can be a great reference for a wide mix. On a nearly
    mono recording, the same reference may bring up background noise.
    See :ref:`stereo-width`.

A quick listening test
----------------------

Try two references separately. Keep the mix and export settings the same.

.. code-block:: shell

   matchering mix.wav warm.wav warm-master.wav --preview
   matchering mix.wav bright.wav bright-master.wav --preview

The previews are handy for a first listen. Matchering picks the loudest
window of each master, so the two excerpts can start at different times.
For a closer comparison, line up the full masters in your DAW and match
their playback levels.

Like the bass balance of one and the loudness of the other?
:ref:`Use separate references for level and EQ <two-references>`.

Even in `Benn Jordan's blind test <https://www.youtube.com/watch?v=wZRV2H4PK0Q>`_,
finding a suitable reference took some work. It's worth auditioning a few
before changing the settings.
