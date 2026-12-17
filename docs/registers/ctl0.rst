.. SPDX-License-Identifier: Apache-2.0
.. Copyright 2020-2026 F4PGA Authors

============================================
CTL0 — Control Register 0 (00101)
============================================

CTL0 (address ``00101``) is a read/write control register.  Its default value
on UltraScale/UltraScale+ is ``0x00000501``.  **A write to the MASK register
must precede every CTL0/CTL1 write** (UG570 §9).

Bit fields
==========

.. list-table::
   :header-rows: 1
   :widths: 10 22 12 56

   * - Bit
     - Name
     - Default
     - Description
   * - 31
     - EFUSE_KEY
     - 0
     - Select AES key source from eFUSE (latched at DEC).  0 = BBRAM, 1 = eFUSE.
   * - 30
     - ICAP_SELECT
     - 0
     - Select top/bottom ICAPE3 (UltraScale/US+ have two ICAPE3 per die).
   * - 12
     - OverTempShutDown
     - 0
     - Over-temperature shutdown.  (7-series bit 12 was XADC OverTempPowerDown.)
   * - 10
     - ConfigFallback
     - 0
     - Enable configuration fallback on watchdog expiry.
   * - 8
     - GLUTMASK_B
     - 1
     - Global write mask, active low.  **Default flipped vs 7-series.**
   * - 6
     - DEC
     - 0
     - Decryption enable (AES-GCM on US/US+).
   * - 5:4
     - SBITS
     - 01
     - Readback control: ``00`` = readback enabled, ``01`` = no readback,
       ``1x`` = all readback off.
   * - 3
     - PERSIST
     - 0
     - Persist setting for multi-function pins.
   * - 0
     - GTS_USR_B
     - 1
     - User global set, active low.

Removed vs 7-series
===================

* **Bit 7 FARSRC** is removed on UltraScale/US+.

Default value ``0x00000501``
============================

Decoding ``0x00000501``:

* bit 0 (GTS_USR_B) = 1
* bit 8 (GLUTMASK_B) = 1  (flipped vs 7-series default)
* bit 10 (ConfigFallback) = 1

which sets ``0x00000501`` = ``0001 0100 0000 0001`` in the low 16 bits.

MASK prerequisite
=================

UG570 §9 requires that the MASK register be written before CTL0/CTL1.  The
canonical bitstream sequence writes MASK, then CTL0, then MASK again, then
CTL1::

    MASK     (3000C001)
    CTL0     (3000A001, 00000501)
    MASK
    CTL1     (30030001)

See Also
========

* :doc:`/registers/index` — full register map
* :doc:`/registers/mask` — MASK register
* :doc:`/registers/ctl1` — CTL1 (also MASK-gated)
* :doc:`/registers/stat` — SECURITY_ERROR / DEC interaction
* UG570 Tables 9-23/9-24