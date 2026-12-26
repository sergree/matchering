:description: Read a Matchering report in Python or JSON. Compare loudness in
    LUFS, check true peaks and see the limiter's peak gain reduction.

Reading a report
================

In Python, ``report.results`` lists the masters in the order you requested
them. Previews are excluded. Pass ``measure_loudness=True`` to measure
loudness and true peak. These measurements take extra time.

.. testcode::

   import matchering as mg

   report = mg.process(
       "mix.wav", "reference.wav", [mg.pcm24("measured.wav")], measure_loudness=True
   )
   before = report.target.integrated_lufs
   after = report.results[0].loudness.integrated_lufs
   peak = report.results[0].loudness.true_peak_db

Matchering measures integrated loudness in **LUFS** and estimates true
peak in **dBTP**. A sample limiter can leave peaks above 0 dBTP between
samples. Output measurements precede file encoding and dither.

.. _cli-reports:

CLI reports
-----------

Already have a report? Skip the command and use your file's path in
place of ``session.json`` in the Python example.

.. code-block:: shell

   matchering mix.wav reference.wav cli-master.wav --report session.json

The CLI writes one JSON file for the whole run, even for a folder.
This example prints the loudness of each master and the peak gain reduction
for each track that used the limiter.

.. testsetup:: cli

   from matchering.cli import main
   assert main(["mix.wav", "reference.wav", "cli-master.wav", "--report", "session.json", "-q"]) == 0

.. testcode:: cli

   import json
   from pathlib import Path

   def reading(value, unit):
       return "n/a" if value is None else f"{value:z.1f} {unit}"

   session = json.loads(Path("session.json").read_text(encoding="utf-8"))
   for track in session["tracks"]:
       if track["status"] != "ok":
           continue
       details = track["report"]
       for output in details["results"]:
           lufs = output["loudness"]["integrated_lufs"]
           print(output["file"], reading(lufs, "LUFS"))
       if details["limiter"] is not None:
           reduction = details["limiter"]["reduction_db"]
           print("Peak gain reduction", reading(reduction, "dB"))

.. testoutput:: cli
   :hide:

   cli-master.wav ... LUFS
   Peak gain reduction ... dB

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
