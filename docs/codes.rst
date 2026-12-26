:description: Look up a four-digit Matchering code to track progress,
    understand a warning or find out why a track failed to load.

Message codes
=============

To print progress and warnings with their codes, set up
:func:`matchering.log` before you master a track.

.. code-block:: python

   import matchering as mg

   mg.log(info_handler=print, warning_handler=print, show_codes=True)

In Python, catch :exc:`~matchering.ModuleError` and check ``error.code``.
Printing the exception includes the four-digit code. Use ``error.message``
for the description alone. In the CLI, look for warning and error codes
in the :ref:`JSON report <cli-reports>`.

The CLI and Python API process audio locally. They skip codes 2001
(uploading) and 2002 (queued).

.. autoclass:: matchering.Code

Troubleshooting
---------------

**3004**
   The mix may have been compressed with a lossy codec. If you have the
   original WAV, AIFF or FLAC, use it. Converting an MP3 to WAV won't
   bring back the missing detail. Code 2203 refers to a reference track.

**3005**
   The mix has very little stereo information. If the sides sound noisy,
   try ``--eq-strength 0.5``. See :ref:`how stereo width works <stereo-width>`.

**4001 or 4101**
   Check that the file exists, opens in a player and contains an audio
   stream. For formats such as M4A, check :doc:`your FFmpeg setup <installation>`.

**4002 or 4102**
   The CLI and Python default to 15 minutes per file. In Python, set
   ``max_length`` in seconds on :class:`~matchering.Config`. Check
   :doc:`memory use <export>` before raising the limit. In Matchering Web,
   `compare Browser and Local limits <https://github.com/sergree/matchering-web#browser-or-local>`_.

**4005**
   Choose a different reference. A second copy of the mix with a clever
   filename is still the mix.

**4006 or 4109**
   Check for silence or cancellation when the channels are summed to mono.
   If a short clip has sound only at the very end, try a longer excerpt.

**4107 or 4108**
   For 4107, check the profile path and file contents. For 4108, match
   the sample rate and FFT size or :doc:`rebuild the profile <api/profiles>`.

**4203**
   A sample in a master or preview exceeds 0 dBFS. Matchering stops before
   writing any audio for that mix. Leave peak normalization on or use a
   :doc:`32-bit float WAV <recipes>` for the output that needs the extra
   headroom. In the CLI, omit ``--dont-normalize`` or use WAV with ``-b 32``.
