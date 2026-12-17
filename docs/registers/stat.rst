.. SPDX-License-Identifier: Apache-2.0
.. Copyright 2020-2026 F4PGA Authors

==========================================
STAT — Status Register (00111)
==========================================

STAT (address ``00111``) is a read-only status register.  Its bit layout on
UltraScale/UltraScale+ differs from 7-series in several places (UG570 Tables
9-25/9-26).

Bit fields
==========

.. list-table::
   :header-rows: 1
   :widths: 12 30 58

   * - Bit(s)
     - Name
     - Description
   * - 26:25
     - CFG_BUS_WIDTH_DETECTION
     - Detected config bus width: ``00`` = x1, ``01`` = x8, ``10`` = x16, ``11`` = x32.
   * - 20:18
     - Startup phase (M[2:0])
     - Grey-coded startup phase 0-7: ``000,001,011,010,110,111,101,100``.
   * - 17
     - SYSTEM_MONITOR_OVER_TEMP
     - **New on US/US+.** System monitor over-temperature flag.
   * - 16
     - SECURITY_ERROR
     - Security error.  (7-series bit 16 was DEC_ERROR.)
   * - 15
     - IDCODE_ERROR
     - ID code mismatch (FDRI illegal until IDCODE matches).
   * - 14
     - DONE_PIN
     - DONE pin state.
   * - 13
     - DONE_INTERNAL
     - Internal DONE state.
   * - 12
     - INIT_B_PIN
     - INIT_B pin state.
   * - 11
     - INIT_B_INTERNAL
     - Internal INIT_B state.
   * - 10:8
     - M[2:0]
     - Mirror of the startup phase field.
   * - 7
     - GHIGH_B_STATUS
     - Global write high status.
   * - 6
     - GWE_STATUS
     - Global write enable status.
   * - 5
     - GTS_CFG_B_STATUS
     - Global set status (config), active low.
   * - 4
     - EOS
     - End of startup sequence.
   * - 3
     - DCI_MATCH
     - DCI match status.
   * - 2
     - MMCM_PLL_LOCKED
     - MMCM/PLL lock status.
   * - 1
     - DECRYPTOR_ENABLED
     - Decryption enabled.  (7-series bit 1 was PART_SECURED.)
   * - 0
     - CRC_ERROR
     - CRC error flag (cleared by DESYNC).

Key differences from 7-series
=============================

* **Bit 17 SYSTEM_MONITOR_OVER_TEMP** is new (no 7-series equivalent; the
  closest 7-series concept was the XADC over-temperature path).
* **Bit 16** is ``SECURITY_ERROR`` on US/US+ (reflecting AES-GCM/RSA
  authentication), whereas 7-series used ``DEC_ERROR`` (AES-CBC only).
* **Bit 1** is ``DECRYPTOR_ENABLED`` vs 7-series ``PART_SECURED``.
* **Startup phase (bits 20:18 / 10:8)** uses a grey-code sequence rather than
  a binary count.

Startup phases
==============

The eight startup phases (UG570 Tables 9-8/9-9) are reported in grey code:

.. list-table::
   :header-rows: 1
   :widths: 20 20 60

   * - Phase
     - Grey M[2:0]
     - Default action
   * - 0
     - ``000``
     - (initial)
   * - 1
     - ``001``
     - —
   * - 2
     - ``011``
     - —
   * - 3
     - ``010``
     - —
   * - 4
     - ``110``
     - Release DONE
   * - 5
     - ``111``
     - Negate GTS
   * - 6
     - ``101``
     - Assert GWE
   * - 7
     - ``100``
     - EOS (always last)

DONE is open-drain; the sequencer waits for the pin to go high.

See Also
========

* :doc:`/registers/index` — full register map
* :doc:`/registers/ctl0` — DEC / security enable
* :doc:`/format/crc` — CRC_ERROR
* UG570 Tables 9-25/9-26, 9-8/9-9