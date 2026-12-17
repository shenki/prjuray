.. SPDX-License-Identifier: Apache-2.0
.. Copyright 2020-2026 F4PGA Authors

======================================
BOOTSTS — Boot Status Register (10110)
======================================

BOOTSTS (address ``10110``, ``REG_BOOTSTS``) is a read-only register holding
two 7-bit boot-status histories.

* **Access**: Read
* **Address**: ``10110``

Bit fields
==========

The register holds two identical 7-bit histories:

* ``_1`` at bits ``[14:8]``
* ``_0`` at bits ``[6:0]``

Each 7-bit field encodes:

.. list-table::
   :header-rows: 1
   :widths: 20 80

   * - Flag
     - Meaning
   * - WRAP_ERROR
     - BPI address-counter wraparound
   * - CRC_ERROR
     - CRC error during boot
   * - ID_ERROR
     - ID code error
   * - WTO_ERROR
     - Watchdog timeout error
   * - INTERNAL_PROG
     - Internal program (IPROG) occurred
   * - FALLBACK
     - Fallback boot occurred
   * - STATUS_VALID
     - Status valid

BOOTSTS is reset only by POR, ``PROGRAM_B`` or ``JPROGRAM``.

See Also
========

* :doc:`/registers/index` — full register map
* :doc:`/registers/crc` — CRC_ERROR
* :doc:`/registers/cmd` — IPROG opcode
* UG570 Table 9-36