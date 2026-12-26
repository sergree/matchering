:description: Learn how to prepare a mix for mastering, tame a bright result
    and work with mono mixes and stereo reference tracks.

Frequently asked questions
==========================

What does Matchering actually match?
------------------------------------

It measures a reference track and adjusts the level and frequency balance
of your mix. It processes the center and sides separately, so the stereo
image can change too. It uses digital signal processing throughout.
There's no neural network to train or model to download.

The reference gives Matchering a goal. It can't tell you which settings
the original mastering engineer used or fix the balance between individual
instruments in a finished mix.

How should I prepare my mix?
----------------------------

Export a clean WAV or FLAC at the session's sample rate. Leave a few dB
of headroom if you can. If the final limiter is only there to make the
rough mix louder, try bypassing it. Turning down an already clipped file
won't bring back the peaks.

What genres work best?
----------------------

Listen for similarities in the arrangement and dynamics. A club mix with
a long quiet intro and a dense drop can behave very differently from a
steady loop in the same genre. The :doc:`reference` guide gives you a quick
way to compare candidates.

What if the master sounds too bright?
-------------------------------------

Try a reference with a balance closer to your mix. Then reduce the EQ
strength. For example, try ``--eq-strength 0.5`` on the command line or
``mg.Config(eq_strength=0.5)`` in Python. Setting it to 0 keeps the level
match and skips EQ.

.. _stereo-width:

Why is my mono mix still mono?
------------------------------

The side signal comes from the difference between the left and right
channels. A true mono source has none. Matching a wide reference can't
create stereo detail from silence. With :doc:`dither <export>`, the two
PCM channels can still differ in their least significant bits.

On a **nearly** mono source, the tiny difference may be mostly noise.
EQ can amplify it. If you hear that noise or see warning 3005, reduce
the EQ strength and compare again.

What if the reference is mono?
------------------------------

With one mono reference, a stereo mix approaches mono as the EQ strength
approaches 1. At full strength the side signal disappears. Half strength
doesn't guarantee half the width. The level adjustment of the center
signal affects the balance too.

Can I run it without installing a package into my project?
----------------------------------------------------------

Yes. Use ``uvx matchering`` as shown in :doc:`installation`. It downloads
the tools into an isolated environment and processes the files locally.

Can I release the result?
-------------------------

Matchering adds no usage restrictions to the audio you export. Make sure
you have the rights to the material you release.

Where do I start with an error?
-------------------------------

Check the :doc:`four-digit code <codes>`. If you're reporting a bug,
include the command or Python call, the version and the error message.
Review any paths in your log before posting it publicly.

Is there a paper or a video?
----------------------------

For the algorithm, see Sergey's
`technical article in Russian <https://habr.com/ru/articles/709120/>`_
and `How It Works <https://www.youtube.com/watch?v=pHYQpIBDVzg>`_.
The older `walkthrough <https://www.youtube.com/watch?v=uK93kOWCyMI>`_
shows an earlier interface. See :doc:`the CLI reference <cli>` for current commands.
