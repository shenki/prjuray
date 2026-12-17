.. SPDX-License-Identifier: Apache-2.0
.. Copyright 2020-2026 F4PGA Authors

==========================
CRC — CRC Register (00000)
==========================

The CRC register (address ``00000``, ``REG_CRC``) holds the bitstream
CRC-32C checkpoint value.  Writing to it stores the running checksum computed
over all covered packets since the last ``RCRC`` command.

* **Access**: Write
* **Address**: ``00000``
* **Checkpoints**: Two per typical bitstream — after frame data and after
  startup packets (UG570 §9).
* **Disable**: Vivado property ``BITSTREAM.GENERAL.CRC DISABLE``.

The CRC-32C algorithm (reflected polynomial ``0x82F63B78``, LSB-first, hashing
``(5-bit address, 32-bit word)`` pairs) is documented in :doc:`/format/crc`.

See Also
========

* :doc:`/format/crc` — full algorithm
* :doc:`/registers/cmd` — RCRC (reset CRC) opcode
* :doc:`/registers/stat` — CRC_ERROR bit
* UG570 §9