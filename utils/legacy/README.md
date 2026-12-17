.. SPDX-License-Identifier: Apache-2.0
.. Copyright 2020-2026 F4PGA Authors

Archived: the 2020-era Project U-Ray FASM tools
===============================================

These eight scripts are the legacy FASM stack of the old flow.  They
have been dead code since commit 869062a ("Stripped U-Ray db access
code", 2020-09-01) deleted the ``prjuray`` Python package they import
(``prjuray.db`` / ``prjuray.grid`` / ``prjuray.bitstream`` no longer
exist), and they assume the old database layout (part.yaml, the
``bitread`` / ``xcframes2bit`` binaries).  They are kept here for
reference only -- their design informed the rebuild, which lives in
the generic flow:

* ``generic/python/fasmnames.py`` -- the FASM naming layer (line
  parser / emitter / canonical form, the ``--standard`` escape map,
  tilegrid + site-key + DB-key resolution)
* ``generic/python/bit2fasm.py`` -- bitstream disassembly to FASM

What the move breaks, precisely (verified at HEAD ``14efabe``)
==============================================================

``roi.py`` itself has no imports, so one helper chain was still
*importable* at HEAD and the move makes it unimportable:
``utils/util.py`` does ``from utils.roi import Roi``, and through
``util`` the prjuray-free text helpers ``mergedb.py`` (+
``mergedb.sh`` / ``URAY_MERGEDB``), ``dbfixup.py``
(``URAY_DBFIXUP``), ``segmaker.py``, ``parsedb.py`` (``URAY_PARSEDB``),
``io_utils.py`` -> ``output_io_configs.py`` and
``fuzzers/002-tilegrid``'s local ``util`` were importable too.

That chain was nonetheless functionally dead: every one of its
consumers belongs to the 2020 flow, which needs the deleted
``prjuray`` package, Vivado 2019 and the old ``database/zynqusp``
layout, and the ``Roi`` class only worked with the deleted db object's
``.grid()``.  The move changes their failure mode from "importable but
purpose-defunct" to "file not found" -- legacy-only impact: the
generic flow, the tests and the CI reference none of these files
(swept the tree).

The remaining old-stack references were already failing at HEAD and
were left untouched: ``utils/environment.sh``'s ``URAY_BIT2FASM`` /
``URAY_FASM2FRAMES`` / ``URAY_FASM2BIT`` exports and the Makefile
targets using them (``utils/top_generate.mk``,
``fuzzers/{014,020,021,050,070}``, ``minitests/zynqmp_blinky``), the
prjuray-importing helpers left in ``utils/`` (``checkdb.py``,
``create_segdata_from_features.py``, ``bitstream.py``, ``spec/*.py``),
``tools/tilegrid_report.py`` and the fuzzers' ``top.py`` generators.