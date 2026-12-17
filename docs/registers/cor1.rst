.. SPDX-License-Identifier: Apache-2.0
.. Copyright 2020-2026 F4PGA Authors

================================================
COR1 — Configuration Options Register 1 (01110)
================================================

COR1 (address ``01110``) is a read/write register controlling readback-CRC
behaviour and BPI page size (UG570 Tables 9-29/9-30).

Bit fields
==========

.. list-table::
   :header-rows: 1
   :widths: 12 26 62

   * - Bit(s)
     - Name
     - Description
   * - 17:15
     - RBCRC_ACTION
     - Readback-CRC action on mismatch.
   * - 9
     - RBCRC_NO_PIN
     - Readback-CRC: do not drive a pin on mismatch.
   * - 8
     - RBCRC_EN
     - Enable continuous readback CRC.  **Only available via the SEM IP** —
       the classic readback CRC is removed on UltraScale/US+.
   * - 3:2
     - BPI_1ST_READ_CYCLE
     - BPI first read cycle count.
   * - 1:0
     - BPI_PAGE_SIZE
     - BPI page size select.

Readback CRC removal
====================

UltraScale/UltraScale+ **remove the classic readback CRC** of 7-series.  It is
replaced by the SEM IP (UG570 Chapter 10, PG187), which uses an enhanced
FRAME_ECCE3 (UltraScale) / FRAME_ECCE4 (UltraScale+) mechanism.  Continuous
readback CRC (``RBCRC_EN``) is therefore only reachable through the SEM IP,
and is not available on XCKU025.

See Also
========

* :doc:`/registers/index` — full register map
* :doc:`/registers/cor0` — COR0 clock/startup control
* :doc:`/format/crc` — per-frame CRC / SEM golden signature
* :doc:`/registers/cmd` — CRCC opcode
* UG570 Tables 9-29/9-30, Chapter 10; PG187