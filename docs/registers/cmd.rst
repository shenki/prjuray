.. SPDX-License-Identifier: Apache-2.0
.. Copyright 2020-2026 F4PGA Authors

==============================
CMD — Command Register (00100)
==============================

The CMD register (address ``00100``) dispatches configuration commands.  A
command executes on **every FAR load**.  Opcode values are from UG570 Table
9-22.  Several codes differ from 7-series.

Opcode map
==========

.. list-table::
   :header-rows: 1
   :widths: 12 12 20 56

   * - Opcode
     - Code
     - 7-series equivalent
     - Meaning
   * - NULL
     - ``00000``
     - NULL
     - No command
   * - WCFG
     - ``00001``
     - WCFG
     - Write to configuration (frame write mode)
   * - MFW
     - ``00010``
     - MFW
     - MultiBoot / MFWR control
   * - DGHIGH/LFRM
     - ``00011``
     - DGHIGH
     - Drive DONE high / last frame
   * - RCFG
     - ``00100``
     - RCFG
     - Read from configuration (readback mode)
   * - START
     - ``00101``
     - *(startup)*
     - Begins the start-up sequence: starts after a successful CRC check
       and a DESYNC command are performed
   * - URAM
     - ``00110``
     - **RCAP** (different!)
     - Triggers clearing the URAM — new opcode; 7-series used this slot
       for RCAP
   * - RCRC
     - ``00111``
     - RCRC
     - Reset CRC — CRC coverage begins here
   * - AGHIGH
     - ``01000``
     - AGHIGH
     - Address generator high
   * - SWITCH
     - ``01001``
     - SWITCH
     - Switch clock source / re-frequency mid-stream
   * - GRESTORE
     - ``01010``
     - GRESTORE
     - Global set/restore — UltraScale: CLB FFs only; 7-series: IOB+CLB
   * - SHUTDOWN
     - ``01011``
     - SHUTDOWN
     - Enter shutdown / power-down
   * - *(unused)*
     - ``01100``
     - **GCAPTURE**
     - **Removed** on UltraScale/US+ (was global capture)
   * - DESYNC
     - ``01101``
     - DESYNC
     - Desynchroniseiser — clears CRC_ERROR; ends the packet stream
   * - IPROG
     - ``01111``
     - IPROG
     - Internal PROGRAM (warm boot trigger)
   * - CRCC
     - ``10000``
     - CRCC
     - Continuous readback CRC control
   * - LTIMER
     - ``10001``
     - LTIMER
     - Timer-related command
   * - BSPI_READ
     - ``10010``
     - —
     - BPI/SPI read command
   * - FALL_EDGE
     - ``10011``
     - FALL_EDGE
     - Negative-edge capture

Key differences from 7-series
=============================

* **URAM (``00110``)** is new; 7-series used this slot for ``RCAP``.
* **GCAPTURE (``01100``) and RCAP are gone.**  Readback capture on
  UltraScale/US+ is instead performed via ``CTL1`` bit 23 (CAPTURE) plus the
  MASK register — see :doc:`/registers/ctl1`.
* **GRESTORE** scope differs: UltraScale restores CLB flip-flops only,
  whereas 7-series restores IOB + CLB.

DESYNC in the parser
====================

The reference parser terminates the packet stream at DESYNC.  DESYNC is
written as a Type-2 packet to CMD with payload ``0x0D``::

    if reg == REG_CMD and op == 2 and cnt and int(payload[0]) == 0xd:
        break

See Also
========

* :doc:`/registers/index` — full register map
* :doc:`/registers/ctl1` — CAPTURE (replaces GCAPTURE)
* :doc:`/format/bitstream_container` — packet encoding
* UG570 Table 9-22