.. SPDX-License-Identifier: Apache-2.0
.. Copyright 2020-2026 F4PGA Authors

========================================
WBSTAR — Warm Boot START Address (10000)
========================================

WBSTAR (address ``10000``, ``REG_WBSTAR``) holds the warm-boot START address
used by MultiBoot and the IPROG (internal PROGRAM) mechanism.

* **Access**: Read/Write
* **Address**: ``10000``

Bit fields
==========

.. list-table::
   :header-rows: 1
   :widths: 12 24 64

   * - Bit(s)
     - Name
     - Description
   * - 31:30
     - RS[1:0]
     - Reset source indicators.
   * - 29
     - RS_TS_B
     - Reset source temperature-sensor flag (active low).
   * - 28:0
     - START_ADDR
     - Warm boot start address (29 bits).

In the canonical bitstream flow, WBSTAR is written early::

    WBSTAR   (30020001)

See Also
========

* :doc:`/registers/index` — full register map
* :doc:`/registers/cmd` — IPROG opcode
* :doc:`/registers/mfwr` — MultiBoot control
* UG570 §9; XAPP1280 (MultiBoot + fallback)