:description: Load and check audio in Python, route Matchering log messages to
    your own handler and catch processing errors with ModuleError.

Audio input and logging
=======================

Normally :func:`~matchering.process` loads and checks your files for you.
Use these functions to inspect the prepared stereo samples yourself.

.. autofunction:: matchering.load

.. autofunction:: matchering.check

Logging
-------

.. autofunction:: matchering.log

Handling errors
---------------

.. autoexception:: matchering.ModuleError

Use ``error.code`` to handle a specific :doc:`error <../codes>` and
``error.message`` to show the description. For example, here's what
happens if you pick the same file twice.

.. testcode::

   import matchering as mg

   try:
       mg.process("mix.wav", "mix.wav", [mg.pcm16("checked.wav")])
   except mg.ModuleError as error:
       if error.code != mg.Code.ERROR_TARGET_EQUALS_REFERENCE:
           raise
       print(error.message)

.. testoutput::

   The TARGET and REFERENCE files are the same. They must be different so that Matchering makes sense

For invalid processing settings, catch :exc:`~matchering.ConfigError`.
