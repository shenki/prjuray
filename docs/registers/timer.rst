.. SPDX-License-Identifier: Apache-2.0
.. Copyright 2020-2026 F4PGA Authors

=========================================
TIMER — Watchdog / Fallback Timer (10001)
=========================================

TIMER (address ``10001``, ``REG_TIMER``) is the watchdog / configuration
fallback timer.

* **Access**: Read/Write
* **Address**: ``10001``

Bit fields
==========

.. list-table::
   :header-rows: 1
   :widths: 12 24 64

   * - Bit
     - Name
     - Description
   * - 31
     - USR_MON
     - User monitor enable.
   * - 30
     - CFG_MON
     - Configuration monitor enable.
   * - 29:0
     - Value
     - Timer value (30 bits).

The timer is **automatically disabled for fallback bitstreams** (UG570 §9).
In the canonical bitstream flow, TIMER is written first::

    TIMER    (30022001)

See Also
========

* :doc:`/registers/index` — full register map
* :doc:`/registers/ctl0` — ConfigFallback bit
* :doc:`/registers/cmd` — LTIMER opcode
* UG570 §9; XAPP1280 (MultiBoot + fallback)