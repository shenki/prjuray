.. SPDX-License-Identifier: Apache-2.0
.. Copyright 2020-2026 F4PGA Authors

==============================================
BSPI — BPI/SPI Control Register (11111)
==============================================

BSPI (address ``11111``) is a read/write register controlling BPI up-mode and
SPI bus width / sync (UG570 Tables 9-39/9-40).

Bit fields
==========

.. list-table::
   :header-rows: 1
   :widths: 12 26 62

   * - Bit(s)
     - Name
     - Description
   * - 27
     - BPI_SYNC_MODE
     - BPI synchronous mode enable.
   * - 26:12
     - BPI_SYNC_RCR
     - BPI sync refresh counter.
   * - 10
     - SPI_32BIT_ADDR
     - Use 32-bit SPI addresses.
   * - 9:8
     - SPI_BUSWIDTH
     - SPI bus width: ``00`` = x1, ``01`` = x2, ``10`` = x4, **``11`` = x8 dual-quad
       (new on UltraScale/UltraScale+)**.
   * - 7:0
     - SPI_READ_OPCODE
     - SPI read opcode.

Dual-quad SPI (x8)
==================

UltraScale/UltraScale+ add **master SPI x8 (dual-quad)** configuration as a
new capability (7-series did not support it).  This is selected via
``SPI_BUSWIDTH = 11``.  Note that master serial and SelectMAP configuration
are *not supported* on UltraScale+ (not merely discouraged).

See Also
========

* :doc:`/registers/index` — full register map
* :doc:`/registers/cmd` — BSPI_READ opcode
* UG570 Tables 9-39/9-40; XAPP1233 (SPI configuration)