:description: Smooth evenly spaced samples in Python with Matchering LOWESS,
    NumPy and SciPy. See how the smoother handles gaps and outliers.

Matchering LOWESS
=================

Version |lowess-version|. Fit a smooth trend to evenly spaced samples with
NumPy and SciPy. Matchering uses it on a logarithmic frequency grid to
smooth the mid and side EQ curves. To adjust the smoothing when mastering,
see ``lowess_frac``, ``lowess_it`` and ``lowess_delta`` in
:class:`~matchering.Config`.

.. code-block:: shell

   python -m pip install matchering-lowess

Working with gaps
-----------------

Keep missing values in place when you fit. Dropping them first would change
the distance between the remaining points. Filter the coordinates afterward
to line them up with the output.

.. testcode::

   import numpy as np
   from matchering_lowess import smooth

   x = np.linspace(0, 1, 257)
   y = np.sin(2 * np.pi * x)
   y[80:90] = np.nan
   trend = smooth(y, frac=0.1, it=2)
   positions = x[np.isfinite(y)]
   assert trend.shape == positions.shape

Choosing a fit
--------------

- Increase ``frac`` for a broader trend. Use ``it=2`` to reduce the
  influence of outliers.
- For long curves, try ``delta=0.001``. The smoother can interpolate
  between fits up to 0.1% of the full grid span apart.
- For several curves on the same grid, the fastest path can reuse
  weights. See the conditions below.
- For irregularly spaced data, use a smoother that accepts explicit
  coordinates.

API
---

.. autofunction:: matchering_lowess.smooth
