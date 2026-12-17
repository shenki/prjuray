.. SPDX-License-Identifier: Apache-2.0
.. Copyright 2020-2026 F4PGA Authors

===========================
Configuration Register Map
===========================

UltraScale and UltraScale+ use a 20-register configuration space (UG570
Table 9-19).  The **register addresses are identical to 7-series**; what
differs is the *content* of several registers (CMD, CTL0, STAT, COR0, COR1,
CTL1, BSPI) and the addition of UltraScale-specific behaviour.

The canonical address map is recorded in two places in this repository:

* :source:`tools/registers.inc` — the C/C++ macro table
* :data:`generic.python.regdb.REG_NAMES` — the Python parser table

Register map
============

.. list-table::
   :header-rows: 1
   :widths: 12 12 12 64

   * - Name
     - Address
     - Access
     - Purpose
   * - :doc:`crc`
     - ``00000``
     - W
     - Bitstream CRC checkpoint value
   * - :doc:`far`
     - ``00001``
     - R/W
     - Frame Address Register
   * - :doc:`fdri`
     - ``00010``
     - W
     - Frame Data Input Register (write frames)
   * - :doc:`fdro`
     - ``00011``
     - R
     - Frame Data Output Register (readback)
   * - :doc:`cmd`
     - ``00100``
     - W
     - Command register (opcode dispatch)
   * - :doc:`ctl0`
     - ``00101``
     - R/W
     - Control Register 0
   * - :doc:`mask`
     - ``00110``
     - R/W
     - Write Mask Register
   * - :doc:`stat`
     - ``00111``
     - R
     - Status Register
   * - LOUT
     - ``01000``
     - R
     - LOUT register (readback of config memory)
   * - :doc:`cor0`
     - ``01001``
     - R/W
     - Configuration Options Register 0
   * - MFWR
     - ``01010``
     - W
     - MultiBoot / MFWR control
   * - CBC
     - ``01011``
     - R/W
     - CBC / AES IV register (text calls it AES_IV)
   * - :doc:`idcode`
     - ``01100``
     - R
     - Device ID code
   * - AXSS
     - ``01101``
     - R/W
     - USR_ACCESSE2 bitstream ID (XAPP1232)
   * - :doc:`cor1`
     - ``01110``
     - R/W
     - Configuration Options Register 1
   * - WBSTAR
     - ``10000``
     - R/W
     - Warm Boot START address (MultiBoot/IPROG)
   * - TIMER
     - ``10001``
     - R/W
     - Watchdog / fallback timer
   * - BOOTSTS
     - ``10110``
     - R
     - Boot status (two 7-bit histories)
   * - :doc:`ctl1`
     - ``11000``
     - R/W
     - Control Register 1 (readback capture)
   * - BSPI
     - ``11111``
     - R/W
     - BPI / SPI sync and bus-width control

.. note::
   ``regdb.REG_NAMES`` additionally lists address ``10011`` as ``RBCRC_SW``
   (readback-CRC software control), which is not in the UG570 Table 9-19
   public map but appears in bitstreams that use the SEM IP readback-CRC path.

Registers that differ most from 7-series
========================================

The following registers have materially different content on UltraScale /
UltraScale+ and are documented in detail:

* :doc:`/registers/cmd` — opcode set changes (URAM added; GCAPTURE/RCAP gone)
* :doc:`/registers/ctl0` — bit 31 EFUSE_KEY, bit 30 ICAP_SELECT, bit 7 FARSRC removed
* :doc:`/registers/stat` — new SYSTEM_MONITOR_OVER_TEMP, SECURITY_ERROR; startup phase grey-code
* :doc:`/registers/cor0` — OSCFSEL range, ECLK_EN added; SSCLKSRC/PWRDWN_STAT removed
* :doc:`/registers/cor1` — RBCRC control fields
* :doc:`/registers/ctl1` — bit 23 CAPTURE replaces CAPTUREE2
* :doc:`/registers/bspi` — dual-quad SPI (x8) support

Startup-clock changes
=====================

The 7-series startup-clock select is **removed** on UltraScale/UltraScale+:

* 7-series ``COR0[16:15]`` ``SSCLKSRC`` (``00`` = CCLK, ``01`` = UserClk,
  ``1x`` = JTAGClk) plus STARTUPE2 CLK input — **gone**.
* UltraScale STARTUPE3 instead exposes **CFGCLK** (CCLK-pin echo, active
  during config and master modes with Persist) and **CFGMCLK** (internal
  oscillator, nominal 50 MHz ±15%; the watchdog is CFGMCLK/256 ≈ 166-225 kHz
  in user mode).

Master CCLK frequency (``COR0.OSCFSEL[22:17]``):

* 7-series: 2-60 MHz
* UltraScale: 3-148 MHz
* UltraScale+: 2.7-170 MHz

External clock via ``COR0`` bit 26 ``ECLK_EN``; the CMD ``SWITCH`` opcode
(``01001``) re-frequencies mid-stream.

See Also
========

* :doc:`/format/bitstream_container` — how registers are written
* :doc:`/format/frames` — FAR addressing
* :doc:`/registers/far`, :doc:`/registers/cmd`, etc. — per-register detail
* UG570 Tables 9-19 through 9-40
* :source:`tools/registers.inc`
* :source:`generic/python/regdb.py`