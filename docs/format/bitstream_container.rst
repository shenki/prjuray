.. SPDX-License-Identifier: Apache-2.0
.. Copyright 2020-2026 F4PGA Authors

==========================
Bitstream Container Format
==========================

This document describes the outer container of a Xilinx UltraScale /
UltraScale+ bitstream: the preamble, the synchronisation word, the
configuration packet stream, and the CRC checkpoints.  It is derived from
UG570 (UltraScale Architecture Configuration) Chapter 9 and cross-checked
against the reference parser in :mod:`generic.python.bitstream`.

The container is architecture-independent: the same packet grammar is used
by 7-series, UltraScale and UltraScale+.  Only the *payload* semantics
(frame sizes, register contents, FAR field widths) vary by architecture;
those are documented in :doc:`/format/frames` and :doc:`/registers/index`.

Overview
========

A bitstream file (``.bit``) is a sequence of 32-bit big-endian words.  After
an implementation-dependent header (the Vivado ``.bit`` wrapper) and the
preamble, the configuration data begins with a synchronisation word
``0xAA995566`` followed by a stream of configuration packets.  The parser in
:func:`generic.python.bitstream.read_words` locates the sync word by scanning
for the byte pattern ``AA 99 55 66`` and treats everything after it as
32-bit big-endian words::

    sync = data.find(b'\xaa\x99\x55\x66')
    body = data[sync + 4:]
    body = body[:len(body) // 4 * 4]          # truncate to whole words
    words = np.frombuffer(body, dtype='>u4').astype(np.uint32)

Preamble and bus-width detection
================================

Before the sync word, UltraScale/UltraScale+ emit a preamble that lets the
device detect the configuration bus width (x1, x8, x16, x32).  Per UG570
Table 9-15 (KU040 example) the preamble is::

    16 x 0xFFFFFFFF          (dummy words)
    0x000000BB               (bus-width detect: 0xBB on D[7:0])
    0x11220044               (bus-width detect: 0x11 / 0x22 / 0x44)
    2 x 0xFFFFFFFF           (dummy words)
    0xAA995566               (sync word)

The pin-side detection pattern is:

* x8  bus: ``0xBB`` then ``0x11`` on D[0:7]
* x16 bus: ``0x22``
* x32 bus: ``0x44``

The detected width is latched until power-cycle, ``PROGRAM_B``,
``JPROGRAM`` or ``IPROG`` (UG570 Table 9-13).  On parallel pins the
configuration data is bit-swapped within each byte (D0 = byte LSB), so the
sync word appears on the pins as ``0x55 0x99 0xAA 0x66`` (UG570 §9,
Tables 9-2/9-3).

.. note::
   The reference parser does not decode the preamble; it simply scans for the
   sync word.  This is sufficient for documentation purposes because the
   preamble carries no configuration state.

Configuration packets
=====================

There are exactly two packet types (UG570 Tables 9-16 to 9-18).  There is
**no Type 5** and no other packet type in UltraScale/UltraScale+.

Type 1 packet (register access, with address)
    .. code-block:: text

         31 29 28 27    26        13 12 11 10              0
        +------+-+---------+--------+------+----------------+
        | type |op |  rsvd  |  reg   | rsvd |   word count   |
        | 001  |   |        | addr   |      |                |
        +------+-+---------+--------+------+----------------+

    * ``[31:29] = 001`` — packet type 1
    * ``[28:27]`` — opcode: ``00`` = NOOP, ``01`` = Read, ``10`` = Write,
      ``11`` = reserved
    * ``[17:13]`` — 5-bit register address (bits 26:18 are reserved/zero)
    * ``[10:0]`` — word count of the payload that follows

Type 2 packet (long write, no address)
    .. code-block:: text

         31 29 28 27                          0
        +------+-+-----------------------------+
        | type |op |        word count          |
        | 010  |   |                             |
        +------+-+-----------------------------+

    * ``[31:29] = 010`` — packet type 2
    * ``[28:27]`` — opcode (as above)
    * ``[26:0]`` — 27-bit word count

    A Type 2 packet **must** follow a Type 1 packet writing to the same
    register; it inherits that register's address (no address field).  This is
    how large frame-data writes (FDRI) and long register writes are encoded.

The reference parser implements this in :func:`generic.python.bitstream.iter_packets`::

    typ = h >> 29
    if typ == 1:
        op  = (h >> 27) & 3
        reg = (h >> 13) & 0x3fff
        cnt = h & 0x7ff
    elif typ == 2:
        op  = (h >> 27) & 3
        reg = last_reg          # inherited from preceding Type 1
        cnt = h & 0x7ffffff

The constant ``NOOP = 0x20000000`` (Type 1, opcode NOOP, zero word count) is
used as padding between packets.

Opcode values
-------------

.. list-table::
   :header-rows: 1
   :widths: 20 15 65

   * - Opcode
     - Value
     - Meaning
   * - NOOP
     - ``00``
     - No operation; payload ignored
   * - Read
     - ``01``
     - Read register (FDRO, STAT, BOOTSTS, IDCODE)
   * - Write
     - ``10``
     - Write register / frame data
   * - Reserved
     - ``11``
     - Reserved

DESYNC handling
---------------

The parser stops the packet stream at the ``DESYNC`` command.  ``DESYNC`` is
**not** a register — it is CMD opcode ``01101`` (``0x0D``) written to the CMD
register (address ``00100``).  In :func:`iter_packets` this is detected by::

    if reg == REG_CMD and op == 2 and cnt and int(payload[0]) == 0xd:
        break   # DESYNC

Two CRC checkpoints
===================

UG570 documents **two** CRC-32 checkpoints in a typical bitstream:

1. After the frame data (the bulk configuration frames written via FDRI).
2. After the startup packets (the second sequence of register writes that
   arms startup and releases GTS/GWE).

Each checkpoint is a write to the CRC register (address ``00000``) whose value
is the running CRC-32C over all preceding covered packets.  The CRC algorithm
is documented in :doc:`/format/crc`.

Sample configuration flow (UG570 Table 9-15, KU040)
===================================================

The canonical write sequence is::

    NOOPs
    TIMER    (30022001)
    WBSTAR   (30020001)
    CMD=NULL
    CMD=RCRC (00000007)      ; CRC coverage begins here
    FAR=0
    <reserved reg write>     ; 30026001, added in UG570 v1.13
    COR0     (30012001)
    COR1     (3001C001)
    IDCODE   (30018001)      ; KU040 = 03822093; FDRI illegal until match
    CMD=SWITCH
    MASK     (3000C001)
    CTL0     (3000A001, 00000501)
    MASK
    CTL1     (30030001)
    FAR
    CMD=WCFG
    FDRI Type-1 header (count 0, 30004000)
    FDRI Type-2         (503D0DA6 = 4,001,190 words)
    <frames>
    CRC      (30000001, C81874CB)   ; checkpoint 1
    CMD=GRESTORE
    CMD=DGHIGH/LFRM
    CMD=START
    FAR=03BE0000
    MASK=00000100
    CTL0
    CRC      (E3AD7EA5)              ; checkpoint 2
    CMD=DESYNC (0000000D)
    NOOP pad

Frame data sizes (UG570 Table 1-4)
==================================

.. list-table::
   :header-rows: 1
   :widths: 25 25 25 25

   * - Device
     - Frames
     - Words/frame
     - Total payload bits
   * - KU040 (UltraScale)
     - 32,530
     - 123
     - 128,055,264
   * - VU9P (UltraScale+)
     - 215,460
     - 93
     - 641,272,864

Exact frame counts and lengths are recorded in the reverse-bitstream (``.rbt``)
representation produced by the bitstream tools.

See Also
========

* :doc:`/format/frames` — frame layout, FAR addressing, ECC
* :doc:`/format/crc` — CRC-32C algorithm
* :doc:`/registers/index` — configuration register map
* UG570 Chapter 9 (Configuration Package Formats)
* :source:`generic/python/bitstream.py` — reference parser