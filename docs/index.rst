:description: Master a mix with a reference track using the Matchering command
    line or Python API. Export 16-bit and 24-bit WAV files in one pass.

Master your first track
=======================

Start with two tracks. Your **mix** is the one you want to master. Your
:doc:`reference <reference>` is a finished track with the sound you're after.
Matchering uses it to adjust the level, tone and stereo width of your mix.
Both tracks stay on your machine.

Want to hear it first? `Compare the original and the master <../#listen>`_.

`Open Matchering in your browser <https://sergree.github.io/matchering-web/>`_
or `run it locally <https://github.com/sergree/matchering-web#run-locally>`_
for albums and longer tracks. See
`how to master a track <https://github.com/sergree/matchering-web#how-it-works>`_
or `compare file limits <https://github.com/sergree/matchering-web#browser-or-local>`_.

Already made a master from the README or website? Skip to :ref:`listening`.
Otherwise, replace ``mix.wav`` and ``reference.wav`` with your own filenames.

.. toctree::
   :hidden:
   :caption: Start here

   Quick start <self>
   installation
   reference
   recipes
   suno
   export

.. toctree::
   :hidden:
   :caption: Command line

   Usage and options <cli>

.. toctree::
   :hidden:
   :caption: Python API

   api/mastering
   api/profiles
   api/settings
   api/reports
   api/io
   api/types

.. toctree::
   :hidden:
   :caption: Packages

   packages/resampler
   packages/lowess

.. toctree::
   :hidden:
   :caption: Help

   codes
   faq
   research

From the command line
---------------------

With `uv <https://docs.astral.sh/uv/getting-started/installation/>`_ installed,
open a terminal in the folder with your tracks. Put filenames with spaces
in double quotes, like ``"my mix.wav"``.

.. code-block:: shell

   uvx matchering mix.wav reference.wav master.wav

Your master is in ``master.wav``. By default you get a 44.1 kHz, 16-bit
WAV with limiting and :ref:`dither <dither>`. If ``master.wav`` already exists,
the command stops. Pick a fresh name to keep both versions.

To keep using ``uvx`` in the rest of these guides, replace ``matchering``
with ``uvx matchering``. You can also :doc:`install the command <installation>`
or browse :doc:`the full list of flags <cli>`.

From Python
-----------

Install Matchering in your project's virtual environment.

.. code-block:: shell

   python -m pip install matchering

Run this in the folder with your tracks. Choose fresh names for both
masters. The Python API **overwrites existing files**.

.. testcode::

   import matchering as mg

   mg.log(print)

   report = mg.process(
       target="mix.wav",
       reference="reference.wav",
       results=[
           mg.pcm16("master-16.wav"),
           mg.pcm24("master-24.wav"),
       ],
   )

.. testoutput::
   :hide:

   ...Loading and analysis...
   ...master-16.wav...
   ...master-24.wav...
   The task is completed

.. testcleanup::

   mg.log()

Matchering writes a 16-bit WAV and a 24-bit WAV in one pass.
The :class:`~matchering.Report` has one entry per file in ``report.results``.

``mg.log(print)`` shows progress, warnings and debug messages. Leave it out
for a quiet run, or call ``mg.log()`` to turn logging off again.

.. _listening:

What to listen for
------------------

Compare your original mix with one of the masters. Play the same chorus
in both and turn down the louder version until they sound equally loud.
Does the kick still land? Is the vocal where you want it? Louder tends
to win when you let it.

If the balance feels off, try :doc:`a different reference <reference>`.
If you like the sound, :doc:`use it across an album <recipes>`.
