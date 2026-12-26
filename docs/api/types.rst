:description: Check which paths, binary streams, reference profiles and
    weights you can pass to matchering.process and matchering.analyze.

Reading type hints
==================

Pass paths, open files and numbers directly. You don't need to import any
of the names below. They describe what you can pass to
:func:`matchering.analyze` and :func:`matchering.process`.

.. py:currentmodule:: matchering.core

.. py:type:: _FileT

   A file path (a string, bytes or a path-like object) or a readable,
   seekable binary file. Matchering treats bytes as a path. To pass
   audio from memory, use a binary stream such as ``io.BytesIO``.

.. py:type:: _RefT

   Any input accepted by :py:type:`_FileT` or a :class:`matchering.Profile`.
   Use a profile to reuse the analysis of one or more tracks.

.. py:type:: _LevelT
             _FrequencyT

   Numeric weights for level and EQ. For example, pass ``[3, 1]`` to
   give the first of two references three times as much weight.
   The two lists are normalized independently.

.. py:currentmodule:: None

.. py:class:: ReferenceAnalysis
   :canonical: matchering.stage_helpers.match_levels.ReferenceAnalysis

   The measurements for one track in :class:`matchering.Profile`.
   They include the matching level and the mid and side spectra.
   Use :func:`matchering.analyze` to create a profile from audio.
