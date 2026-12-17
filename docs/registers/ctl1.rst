.. SPDX-License-Identifier: Apache-2.0
.. Copyright 2020-2026 F4PGA Authors

================================================
CTL1 — Control Register 1 (11000)
================================================

CTL1 (address ``11000``) is a read/write control register.  **A write to the
MASK register must precede every CTL1 write** (UG570 §9).

Bit fields
==========

.. list-table::
   :header-rows: 1
   :widths: 10 26 64

   * - Bit
     - Name
     - Description
   * - 23
     - CAPTURE
     - Readback capture of CLB FF / BRAM / SRL / DRAM content.  This
       **replaces the 7-series CAPTUREE2 primitive**, which is removed on
       UltraScale/US+.

CAPTURE (bit 23)
================

On 7-series, readback capture was performed by the ``CAPTUREE2`` primitive.
UltraScale/UltraScale+ remove CAPTUREE2 and instead use ``CTL1`` bit 23 plus
the MASK register to select which configuration memory regions are captured
during readback.  The ``.ll`` (logic location) mapping is produced by Vivado's
``write_bitstream -logic_location``; see XAPP1230.

Canonical sequence
==================

In the standard bitstream flow, CTL1 is written after a MASK write, following
the CTL0 write::

    MASK     (3000C001)
    CTL0     (3000A001, 00000501)
    MASK
    CTL1     (30030001)

See Also
========

* :doc:`/registers/index` — full register map
* :doc:`/registers/mask` — MASK prerequisite
* :doc:`/registers/cmd` — GCAPTURE/RCAP removal
* :doc:`/registers/fdro` — readback data output
* UG570 §9, XAPP1230