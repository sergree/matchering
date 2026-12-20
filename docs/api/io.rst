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

Catch a processing error by type and use its :doc:`message code <../codes>`
to decide what to do next.

.. testcode::

   import matchering as mg

   try:
       mg.process("mix.wav", "reference.wav", [mg.pcm16("checked.wav")])
   except mg.ModuleError as error:
       print(error)

For invalid processing settings, catch :exc:`~matchering.ConfigError`.
