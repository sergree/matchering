Reading a report
================

A report describes one mastering run. Each requested output has its own
entry in ``report.results``. To measure loudness and true peak, opt in with
``measure_loudness=True``. These measurements take extra time.

.. testcode::

   import matchering as mg

   report = mg.process(
       "mix.wav", "reference.wav", [mg.pcm24("master.wav")], measure_loudness=True
   )
   before = report.target.integrated_lufs
   after = report.results[0].loudness.integrated_lufs
   peak = report.results[0].loudness.true_peak_db

Matchering measures integrated loudness in **LUFS** and estimates true
peak in **dBTP**. A sample limiter can leave peaks above 0 dBTP between
samples. Output measurements precede file encoding and dither.

CLI reports
-----------

.. code-block:: shell

   matchering mix.wav reference.wav master.wav --report session.json

The CLI wraps each successful report in a track entry. A folder gets one
JSON file for the whole run. Check the status before reading measurements.

.. testsetup:: cli

   from matchering.cli import main
   assert main(["mix.wav", "reference.wav", "master.wav", "--report", "session.json", "-q"]) == 0

.. testcode:: cli

   import json
   from pathlib import Path

   session = json.loads(Path("session.json").read_text(encoding="utf-8"))
   for track in session["tracks"]:
       if track["status"] == "ok":
           outputs = track["report"]["results"]

The top level includes ``format_version``, ``matchering_version``, ``settings``,
``references``, ``weights`` and ``tracks``. A track can be ``ok``, ``skipped``
or ``error``. On failure, check ``error.message`` and the optional numeric
:doc:`code <../codes>`. In JSON, unavailable measurements appear as ``null``.

Python report
-------------

.. autoclass:: matchering.Report
   :members: to_dict

Reading the fields
------------------

.. autoclass:: matchering.report.ResultReport

.. autoclass:: matchering.report.Loudness

.. autoclass:: matchering.report.EqReport

.. autoclass:: matchering.report.LevelsReport

.. autoclass:: matchering.report.LimiterReport
