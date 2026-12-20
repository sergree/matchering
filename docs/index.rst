Master your first track
=======================

Give Matchering your **mix** and a **reference** track. It adjusts the level,
tone and stereo width of your mix, then writes a new master. Both files stay
on your machine.

.. toctree::
   :hidden:
   :caption: Start here

   Quick start <self>
   installation
   reference
   recipes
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

From the command line
---------------------

With `uv <https://docs.astral.sh/uv/>`_ installed, open a terminal in the
folder containing ``mix.wav`` and ``reference.wav``.

.. code-block:: shell

   uvx matchering mix.wav reference.wav master.wav

That's it. Open ``master.wav``. The defaults are 44.1 kHz, 16-bit PCM,
limiting and dither. See :doc:`installation` for setup options or browse
:doc:`the full list of flags <cli>`.

From Python
-----------

Install Matchering in your Python environment.

.. code-block:: shell

   python -m pip install matchering

Run this in the folder with your tracks.

.. testcode::

   import matchering as mg

   report = mg.process("mix.wav", "reference.wav", [mg.pcm24("master-24.wav")])

The result is a 24-bit WAV. The :class:`~matchering.Report` tells you what
changed. The CLI protects existing masters by default. In Python,
:func:`~matchering.process` **overwrites output paths**, so give each output
a fresh name.

What to listen for
------------------

Turn down the louder version until the two sound equally loud. Switch
between them on the same chorus. Does the kick still land? Is the vocal
where you want it? Louder tends to win when you let it.

If the balance feels off, try :doc:`a different reference <reference>`.
If you like the sound, :doc:`use it across an album <recipes>`.

Prefer a graphical interface? See
`Matchering Web <https://github.com/sergree/matchering-web>`_.
