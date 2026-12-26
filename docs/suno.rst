:description: Master a Suno track on your computer with Matchering Web or the
    command line. Pick a reference, compare the chorus and adjust the EQ.

How to master a Suno track with Matchering
==========================================

Start with the highest-quality export you have. If you have a WAV, use it
directly. Keep the original so you can compare it with the master.

Pick a reference by ear
-----------------------

Say your song has a quiet verse and a big chorus with a bright vocal.
Choose a finished track with a similar chorus. Compare the kick, bass and
vocal at roughly the same listening level. If you like the punch of the
drums but the voice sounds too sharp, keep looking. Matchering measures
the tonal balance of the whole track, including that voice.

For more examples, see :doc:`reference`. Use audio you have permission to use.

Make a first pass
-----------------

**In your browser**, open
`Matchering Web <https://sergree.github.io/matchering-web/>`_.
Drop your export on the left and the reference on the right. Press
**Master** and save the WAV before refreshing or closing the tab.
For albums and longer tracks,
`run locally with uvx or Docker <https://github.com/sergree/matchering-web#run-locally>`_.

**In a terminal**, put the two files in the same folder, open a terminal
there and run the following command with
`uv <https://docs.astral.sh/uv/getting-started/installation/>`_ installed.
In this example, ``onomariko_wakaru_kana.wav`` is the mix. Replace
the first two filenames with yours.

.. code-block:: shell

   uvx matchering onomariko_wakaru_kana.wav reference.wav trial.wav --preview --report trial.json

You get the full master, a short preview and a report. The preview
comes from a loud passage. For a specific chorus, open the full master
and the original in your audio editor at the same timestamp.

Compare the chorus
------------------

Try it on `Wakaru Kana by ONOMARIKO <../#wakaru-kana>`_. Press Play,
then switch between **A** (original) and **B** (mastered) mid-phrase.

In your editor, turn down the louder version until the vocals sound equally loud.
Switch back and forth. Does the kick still cut through? Listen to the
cymbals and the "s" sounds in the vocals.

If the master sounds harsher than the original, try a gentler EQ match
from the command line. Keep the same reference and choose fresh filenames.

.. code-block:: shell

   uvx matchering onomariko_wakaru_kana.wav reference.wav gentler.wav --eq-strength 0.5 --report gentler.json

This reduces the EQ correction. Level matching still runs. Compare both
masters with the original before you choose. To check loudness and
peak gain reduction, see :ref:`cli-reports`.

If the original already sounds brittle, try a darker reference. A glitch
in the vocal itself is best fixed in the source. Mastering can't separate
it from the instrument playing underneath.
