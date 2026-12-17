.. SPDX-License-Identifier: Apache-2.0
.. Copyright 2020-2026 F4PGA Authors

===================================
IDCODE — Device ID Register (01100)
===================================

IDCODE (address ``01100``, ``REG_IDCODE``) is a read-only register holding the
device identification code.

* **Access**: Read
* **Address**: ``01100``

FDRI (frame data write) is **illegal until IDCODE matches** the device's
expected code (UG570 Table 9-15).  A mismatch sets ``STAT`` bit 15
(``IDCODE_ERROR``).

Examples (UG570 Table 9-15):

* KU040 (UltraScale): ``0x03822093``
* VU9P (UltraScale+): ``0x04B31093``

All UltraScale/UltraScale+ JTAG IDCODEs end in ``0x093``.

The bitstream writes IDCODE early in the configuration sequence::

    IDCODE   (30018001)

See Also
========

* :doc:`/registers/fdri` — frame write prerequisite
* :doc:`/registers/stat` — IDCODE_ERROR bit
* UG570 Table 9-15, Chapter 6 (JTAG)