.. SPDX-License-Identifier: Apache-2.0
.. Copyright 2020-2026 F4PGA Authors

================================================
COR0 — Configuration Options Register 0 (01001)
================================================

COR0 (address ``01001``) is a read/write register controlling clock, startup
timing and Done behaviour.  Its content differs significantly from 7-series
(UG570 Tables 9-27/9-28).

Bit fields
==========

.. list-table::
   :header-rows: 1
   :widths: 12 26 62

   * - Bit(s)
     - Name
     - Description
   * - 26
     - ECLK_EN
     - **New on US/US+.** Enable external clock (EMCCLK) input.
   * - 24
     - DRIVE_DONE
     - Drive DONE pin.
   * - 22:17
     - OSCFSEL
     - Internal oscillator CCLK frequency select: 3-148 MHz (UltraScale),
       2.7-170 MHz (UltraScale+).  (7-series: 2-60 MHz.)
   * - 14:12
     - DONE_CYCLE
     - DONE wait cycle count.
   * - 11:9
     - MATCH_CYCLE
     - IDCODE match cycle count.
   * - 8:6
     - LOCK_CYCLE
     - MMCM/PLL lock cycle count.
   * - 5:3
     - GTS_CYCLE
     - GTS release cycle count.
   * - 2:0
     - GWE_CYCLE
     - GWE assert cycle count.  ``110`` = track DONE.

Removed vs 7-series
===================

* **Bit 27 PWRDWN_STAT** — removed.
* **Bit 25 DONE_PIPE** — removed.
* **Bit 23 SINGLE** — removed.
* **Bits 16:15 SSCLKSRC** — removed.  The 7-series startup-clock select
  (``00`` = CCLK, ``01`` = UserClk, ``1x`` = JTAGClk) no longer exists; UltraScale
  STARTUPE3 exposes CFGCLK/CFGMCLK instead (see :doc:`/registers/index`).

External clock (ECLK_EN)
========================

Bit 26 ``ECLK_EN`` enables an external clock (EMCCLK) as the configuration
clock source.  Combined with the CMD ``SWITCH`` opcode (``01001``), the clock
can be re-frequencyed mid-bitstream.

See Also
========

* :doc:`/registers/index` — full register map; startup-clock changes
* :doc:`/registers/cor1` — COR1 readback-CRC control
* :doc:`/registers/cmd` — SWITCH opcode
* UG570 Tables 9-27/9-28, 7-11