.. SPDX-License-Identifier: Apache-2.0
.. Copyright 2020-2026 F4PGA Authors

====================
CRC-32C Algorithm
====================

This document specifies the bitstream CRC used by Xilinx UltraScale /
UltraScale+ (and 7-series).  UG570 documents the *mechanism* (the CRC
register, the RCRC reset command, and the two checkpoints) but **not** the
polynomial.  The algorithm below is the reverse-engineered one, verified
against the reference implementation in prjxray
(``lib/include/prjxray/xilinx/xc7series/crc.h`` and
``tools/bits2rbt/configuration_packets.cc``).

Algorithm
=========

The bitstream CRC is **CRC-32C (Castagnoli)**:

.. list-table::
   :header-rows: 1
   :widths: 35 65

   * - Property
     - Value
   * - Polynomial (reflected)
     - ``0x82F63B78``
   * - Polynomial (normal)
     - ``0x1EDC6F41``
   * - Seed
     - ``0x00000000``
   * - Bit order
     - LSB-first (reflected / reversed input and output)
   * - Final XOR
     - none
   * - Hashing unit
     - ``(5-bit register address, 32-bit data word)`` pair

The hashing unit is the key detail: the CRC covers the **Type-1 register
address** together with each 32-bit data word, not just the payload.  NOOP
packets are excluded from the CRC.

Checksum locations
==================

Per UG570 §9 there are two CRC checkpoints in a typical bitstream:

1. **After the frame data** — the running CRC over all packets since the
   ``RCRC`` command, covering the bulk configuration frames.
2. **After the startup packets** — a second CRC after the startup arming
   sequence (GTS/GWE/DONE/EOS).

CRC coverage begins at the ``RCRC`` command (CMD opcode ``00111`` = ``0x07``).
Before RCRC, the CRC register is reset and coverage does not apply.  A CRC
mismatch drives ``INIT_B`` low and triggers abort or fallback.

The CRC register is address ``00000`` (``REG_CRC``).  Writing to it stores
the computed checksum.  Disabling is via the Vivado bitstream property
``BITSTREAM.GENERAL.CRC DISABLE``.

Per-frame CRC (SEM golden signature)
====================================

Separately from the bitstream CRC, UltraScale/UltraScale+ support a
**per-frame CRC** used by the SEM IP as a golden signature for scrubbing.
The per-frame CRC additionally hashes:

* ``CMD=WCFG``
* ``FAR`` (the frame address)
* each ``FDRI`` data word
* ``FAR`` again

The golden CRC must be recomputed after partial reconfiguration
(UG570 Chapter 10, XAPP1261).  This is the ``FRAME_ECCE3`` / ``FRAME_ECCE4``
adjacent mechanism; it is distinct from the frame ECC bits documented in
:doc:`/format/frames`.

Encrypted bitstreams
====================

For encrypted bitstreams the CRC is replaced/augmented by AES-GCM
authentication (UltraScale/UltraScale+ use AES-GCM, unlike 7-series AES-CBC).
A decryption/authentication failure sets ``STAT`` bit 16
(``SECURITY_ERROR``).  See :doc:`/registers/stat`.

Reference implementation notes
==============================

prjxray's ``bits2rbt`` tool implements the full CRC scheme and uses it for
``.bit`` → ``.rbt`` (reverse-bitstream) conversion.  A practical insight
recorded in prjxray's documentation: **CRC writes can simply be deleted from a
bitstream rather than recomputed** — the device recomputes and compares on the
fly, so a documentation/extraction tool may strip CRC packets entirely.

Python sketch (LSB-first CRC-32C over address+data pairs)::

    CRC32C_POLY = 0x82F63B78   # reflected

    def crc32c_update(crc, data_word, reg_addr5):
        """Hash one (address, word) pair into the CRC.

        The 5-bit register address is hashed first, then the 32-bit data
        word, both LSB-first, over the reflected CRC-32C polynomial.
        """
        crc ^= 0xFFFFFFFF
        for _ in range(5 + 32):
            # ... bit-serial reflected CRC-32C update ...
        return crc ^ 0xFFFFFFFF

See Also
========

* :doc:`/format/bitstream_container` — packet stream and checkpoints
* :doc:`/format/frames` — frame ECC (distinct from CRC)
* :doc:`/registers/crc` — CRC register
* :doc:`/registers/cmd` — RCRC command
* UG570 Chapter 9, Chapter 10
* prjxray ``lib/include/prjxray/xilinx/xc7series/crc.h``