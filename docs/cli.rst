Command line
============

Pass the mix, the reference and the output path, in that order. The
extension of the output file selects the format.

.. code-block:: shell

   matchering mix.wav reference.wav demo.wav

Replace ``matchering`` with ``uvx matchering`` to run without a permanent
installation. If you have the library in a Python environment, you can
also use ``python -m matchering``.

Folders
-------

.. code-block:: shell

   matchering mixes/ reference.wav batch/ --recursive -b 16 -b 24 --preview

For ``mixes/disc1/song.wav`` this writes three files under ``batch/disc1/``.
You get ``song.16.wav``, ``song.24.wav`` and ``song.preview.wav``.
Keep the output folder separate from the input folder.

- The scan skips hidden paths, the output tree and the supplied reference files.
- If every output for a track exists, the track is skipped. A partial set
  counts as a conflict. Other tracks can still finish.
- For a single track, an existing output stops the command.
  Use ``--force`` only if you intend to replace existing files.

References and matching
-----------------------

.. program:: matchering

.. option:: --reference FILE

   Append another track or profile. Repeat for more references.

.. option:: --weights-levels LIST, --weights-frequencies LIST

   Set independent weights for level and EQ. Use comma-separated numbers,
   one per reference, including the first one. Each list must contain
   nonnegative finite numbers with a positive sum. Omitted lists default
   to equal weights. See :ref:`two-references`.

.. option:: --eq-strength STRENGTH

   Use a value from 0 to 1. The default is 1. At 0, level matching
   still runs and EQ is off.

.. option:: --sample-rate RATE

   Choose an :doc:`output rate in Hz <export>` or use ``auto`` to match each
   input track. Defaults to 44100. With ``auto``, an unsupported input rate
   requires an explicit rate.

Output
------

.. option:: -b BITS, --bit BITS

   Choose 16 (default), 24 or 32 (float). Repeat for multiple versions.
   Use WAV for float. FLAC accepts 16 or 24. Omit this option for MP3
   and Ogg Vorbis.

.. option:: --preview

   Save a WAV excerpt of up to 30 seconds from the loudest part of the
   master. The preview uses the highest requested bit depth.

.. option:: --report FILE

   Measure integrated loudness and true peak. Write one :ref:`JSON report
   <cli-reports>` for the run, including failed and skipped tracks.

.. option:: --dither, --no-dither

   Enable or disable :ref:`TPDF dither <dither>`. On by default for
   16-bit and 24-bit PCM masters. CLI previews use no dither.

.. option:: --no-limiter

   Skip limiting. The result is peak-normalized unless you also pass
   ``--dont-normalize``.

.. option:: --dont-normalize

   With ``--no-limiter``, skip peak normalization too. For a
   :doc:`DAW session <recipes>`, use WAV with ``-b 32`` to preserve peaks
   above 0 dBFS. Integer PCM, MP3 and Ogg Vorbis exports reject those
   peaks (error 4203).

.. option:: --recursive

   Include subfolders and preserve their structure in the output folder.

.. option:: --format FORMAT

   For a folder, choose ``wav`` (default), ``flac``, ``aiff``, ``mp3`` or
   ``ogg``. Codec availability depends on libsndfile.

.. option:: --force

   Replace existing outputs. For a batch, this also reprocesses tracks
   that would otherwise be skipped. Input paths remain protected.

Creating a profile
------------------

.. code-block:: shell

   matchering profile a.wav b.wav -o blend.mgprofile --weights-levels 70,30
   matchering mix.wav blend.mgprofile blended.wav

Pass one or more **audio files** after ``profile``. The required
``-o FILE`` (or ``--output FILE``) must end in ``.mgprofile``. Both weight
options work here. For a specific rate, pass a number with ``--sample-rate``.
A profile has a fixed rate, so ``auto`` only applies when mastering.
See :doc:`api/profiles` to reuse the result in Python.

Console and exit status
-----------------------

Both commands accept ``--force`` and these options.

.. option:: --log FILE

   Append the full log to a file.

.. option:: -q, --quiet

   Print errors only.

.. option:: -v, --verbose

   Show the full log and tracebacks.

.. option:: --no-color

   Disable color in terminal output.

.. option:: -h, --help

   Show usage for the current command. Try ``matchering profile --help``
   for profile options.

Run ``matchering --version`` to check the installed version.

.. list-table::
   :widths: 12 88

   * - ``0``
     - Completed successfully, including batches with skipped tracks.
   * - ``1``
     - Processing or export failed for at least one track, or the report failed.
   * - ``2``
     - Invalid command or conflicting paths detected before processing.
   * - ``130``
     - Interrupted. A requested report can still contain completed tracks.
