:description: Resample mono or multichannel audio in Python with Matchering
    Resampler. Convert a stereo NumPy array from 48 kHz to 44.1 kHz.

Matchering Resampler
====================

Version |resampler-version|. Convert mono or multichannel audio to another
sample rate with NumPy. The filter design follows
`resampy's kaiser_best <https://github.com/bmcfee/resampy/blob/0.4.3/resampy/filters.py#L10-L18>`_.

.. code-block:: shell

   python -m pip install matchering-resampler

Matchering includes this package. :func:`~matchering.process` resamples
both inputs as needed. Use ``resample`` directly to convert a NumPy array.

A stereo example
----------------

.. testcode::

   import numpy as np
   from matchering_resampler import resample

   t = np.arange(48_000) / 48_000
   stereo = np.column_stack([np.sin(2 * np.pi * hz * t) for hz in (440, 660)])
   converted = resample(stereo, 48_000, 44_100)
   assert converted.shape == (44_100, 2)

Put time on the first axis. Transpose arrays shaped ``(channels, frames)``
before passing them in. Pass the whole track at once. Separate calls pad
their own edges, which can create discontinuities at joins.

API
---

.. autofunction:: matchering_resampler.resample
