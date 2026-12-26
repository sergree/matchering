:description: Run Matchering with uvx or install the Python library with uv or
    pip. Check your installation and find out when you need FFmpeg.

Installation
============

Matchering runs on **Python 3.11 or later**. The command line and Python
API ship together. Pick the setup that suits your workflow.

Run once
--------

With `uv <https://docs.astral.sh/uv/getting-started/installation/>`_
installed, check the version in an isolated environment.

.. code-block:: shell

   uvx matchering --version

Follow the :doc:`quick start <index>` to master your first track.

Install the command
-------------------

If you master tracks regularly, put the command on your path.

.. code-block:: shell

   uv tool install matchering
   matchering --help

Use Matchering in Python
------------------------

In your project's virtual environment, run the following command.

.. code-block:: shell

   python -m pip install matchering

Or, in a uv project, add the dependency to your project file.

.. code-block:: shell

   uv add matchering

Check the installed version with the same interpreter you use for your project.

.. code-block:: shell

   python -m matchering --version

You also get :doc:`packages/resampler` and :doc:`packages/lowess`. You can
install either one separately if you only need that part of the algorithm.

Audio formats
-------------

Start with two different mono or stereo WAV files.
`SoundFile <https://python-soundfile.readthedocs.io/>`_ reads and writes audio
through libsndfile. The available formats depend on your build.
On Linux, if the loader reports a missing libsndfile, install the system
package (``libsndfile1`` on Debian and Ubuntu).

For inputs that SoundFile cannot read, install
`FFmpeg <https://ffmpeg.org/download.html>`_ and make sure ``ffmpeg -version``
works in your terminal. Matchering can then decode files such as M4A to a
temporary WAV. This fallback requires a file path and only applies to input.

.. tip::

   Working from a checkout? Run ``uv sync`` at the repository root and use
   ``uv run matchering`` to try the code on your branch. ``uvx matchering``
   uses a published package, which can be an earlier version.
