:description: Set EQ strength and sample rate with matchering.Config in
    Python. Tune the limiter or turn it off for a single output.

Processing settings
===================

Start with the defaults. If you like the level but the EQ moves too far,
pass ``config=mg.Config(eq_strength=0.5)`` to :func:`~matchering.process`.
At zero, Matchering skips the EQ entirely. See :doc:`../export` for sample
rates, bit depths and dither.

.. autoclass:: matchering.Config

Limiter
-------

To skip the limiter for one output, pass ``use_limiter=False`` to
:class:`~matchering.Result`. To tune the limiter for the whole run, pass a
``LimiterConfig`` to ``Config(limiter=...)``.

.. autoclass:: matchering.LimiterConfig

.. autoexception:: matchering.ConfigError
