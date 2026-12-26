:description: Choose a sample rate, bit depth and file format for your master.
    Learn when Matchering applies dither and how to turn it off.

Export settings
===============

Choose the format for the next person in the chain. For a listening copy,
start with 16-bit WAV. For more processing, see :doc:`the DAW recipe <recipes>`.

Format and bit depth
--------------------

.. list-table::
   :class: export-formats
   :header-rows: 1

   * - Output
     - CLI
     - Python
   * - 16-bit WAV
     - ``master.wav -b 16``
     - ``mg.pcm16("master.wav")``
   * - 24-bit FLAC
     - ``master.flac -b 24``
     - ``mg.pcm24("master.flac")``
   * - 32-bit float WAV
     - ``master.wav -b 32``
     - ``mg.Result("master.wav", "FLOAT")``

The filename selects the format. Check :class:`~matchering.Result` for
the processing options. The API and CLI write the Matchering version and
project link to the master's ``comment`` field in supported formats.
Previews omit this field.

Sample rate
-----------

The default is **44,100 Hz**. Use ``--sample-rate auto`` to follow the mix
or pass a specific rate in Hz. Both inputs are converted to the processing
rate as needed. Upsampling cannot recover missing high frequencies and
can change the upper end of the EQ curve.

For EQ, Matchering analyzes short windows of audio. The FFT size is the
number of samples in each window. The CLI picks it for you.

.. list-table::
   :header-rows: 1

   * - CLI sample rates (Hz)
     - Automatic FFT size (samples)
   * - 32000, 44100, 48000
     - 4096
   * - 88200, 96000
     - 8192
   * - 176400, 192000
     - 16384

MP3 output supports only the first row. Python defaults to a fixed FFT
size of 4096. Use ``mg.Config(internal_sample_rate=96000, fft_size="auto")``
to match the CLI at 96 kHz. A :doc:`saved profile <api/profiles>` needs
the same rate and FFT size for analysis and mastering.

Budget memory for both tracks. In a Windows benchmark at 96 kHz, mastering
15 minutes took about 20 seconds. Peak memory was 6.67 GiB without a
preview and 7.96 GiB with one. Your session may differ.

.. _dither:

Dither
------

By default, Matchering adds a tiny amount of triangular noise (TPDF dither)
before rounding to 16-bit or 24-bit PCM. This reduces distortion in quiet
passages. It changes the least significant bits, with independent noise in
each channel. A fixed seed makes the PCM reproducible for identical input
and settings in the same environment.

Dither comes **after** the limiter. A 16-bit sample can land one step above
the default limiter threshold. The default still leaves room below full scale.
Floating-point, MP3 and Ogg Vorbis exports ignore the switch.

To disable dither for a comparison, use ``--no-dither`` or ``dither=False``.

.. code-block:: shell

   matchering mix.wav reference.wav no-dither.wav --no-dither

.. testcode::

   import matchering as mg

   output = mg.pcm16("no-dither-python.wav", dither=False)
   report = mg.process("mix.wav", "reference.wav", [output])
