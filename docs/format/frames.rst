.. SPDX-License-Identifier: Apache-2.0
.. Copyright 2020-2026 F4PGA Authors

===============================
Frame Layout and FAR Addressing
===============================

This document describes how configuration memory is organised into frames and
how the Frame Address Register (FAR) addresses them.  It is derived from UG570
(Tables 9-20/9-21 and §5) and cross-checked against
:func:`generic.python.bitstream.far_fields` / :func:`make_far`.

Frame sizes
===========

Each architecture has a fixed frame size in 32-bit words:

.. list-table::
   :header-rows: 1
   :widths: 30 20 20 30

   * - Architecture
     - Words/frame
     - Bits/frame
     - ECC words
   * - 7-series (Series7)
     - 101
     - 3,232
     - word 50, bits 0-12
   * - UltraScale
     - 123
     - 3,936
     - word 60, word 61 bits 0-15
   * - UltraScale+
     - 93
     - 2,976
     - word 45, word 46 bits 0-15

The frame size is encoded in :data:`generic.python.bitstream.ARCHES`::

    ARCHES = {
        'Series7':        dict(words=101),
        'UltraScale':     dict(words=123),
        'UltraScalePlus': dict(words=93),
    }

Frames are fixed-length.  After each frame write the FAR auto-increments; two
zero padding frames are inserted after every change of block type / half / row
and at the end of the write (handled in
:func:`generic.python.bitstream.frames_sequential`).

FAR field layout
================

The FAR is a 32-bit value whose fields shift between architectures.  The
canonical decoder is :func:`generic.python.bitstream.far_fields`:

7-series (Series7)
    .. code-block:: text

         31    26 25    23 22 21    17 16        7 6         0
        +---------+--------+--+---------+----------+-----------+
        | reserved  | block  |H |  row   |  column  |   minor   |
        +---------+--------+--+---------+----------+-----------+

    * block:   ``[25:23]`` (3 bits)
    * half:    ``[22]``    (1 bit; top/bottom device halves)
    * row:     ``[21:17]`` (5 bits)
    * column:  ``[16:7]``  (10 bits)
    * minor:   ``[6:0]``   (7 bits)

UltraScale
    .. code-block:: text

         31    26 25    23 22        17 16        7 6         0
        +---------+--------+-----------+----------+-----------+
        | reserved  | block  |   row     |  column  |   minor   |
        +---------+--------+-----------+----------+-----------+

    * block:   ``[25:23]`` (3 bits)
    * half:    **removed** (single bottom-to-top row space)
    * row:     ``[22:17]`` (6 bits)
    * column:  ``[16:7]``  (10 bits)
    * minor:   ``[6:0]``   (7 bits)

UltraScale+
    .. code-block:: text

         31  27 26    24 23        18 17         8 7          0
        +--------+--------+-----------+-----------+------------+
        |reserved | block  |   row     |  column   |   minor    |
        +--------+--------+-----------+-----------+------------+

    * block:   ``[26:24]`` (3 bits)  — shifted +1 vs UltraScale
    * half:    **removed**
    * row:     ``[23:18]`` (6 bits)  — shifted +1
    * column:  ``[17:8]``  (10 bits) — shifted +1
    * minor:   ``[7:0]``   (8 bits)  — widened to 8 bits

The reference implementation::

    def far_fields(arch, far):
        if arch == 'UltraScalePlus':
            return ((far >> 24) & 7, 0, (far >> 18) & 0x3f,
                    (far >> 8) & 0x3ff, far & 0xff)
        if arch == 'UltraScale':
            return ((far >> 23) & 7, 0, (far >> 17) & 0x3f,
                    (far >> 7) & 0x3ff, far & 0x7f)
        return ((far >> 23) & 7, (far >> 22) & 1, (far >> 17) & 0x1f,
                (far >> 7) & 0x3ff, far & 0x7f)

Block type values
=================

The 3-bit block type field selects the configuration block.  Per UG570
§9, only two values appear in normal bitstreams:

.. list-table::
   :header-rows: 1
   :widths: 20 25 55

   * - Block
     - Value
     - Contents
   * - ``000``
     - Fabric
     - CLB, IO, CLK, interconnect, hard blocks
   * - ``001``
     - BRAM
     - Block RAM content frames
   * - ``010``
     - CFG_CLB
     - 7-series only; never used in UltraScale/US+ normal bitstreams

UltraScale+ never uses block types ``010``, ``011`` or ``100``.

FAR construction
================

The inverse of :func:`far_fields` is :func:`generic.python.bitstream.make_far`::

    def make_far(arch, block, half, row, col, minor):
        if arch == 'UltraScalePlus':
            return (block << 24) | (row << 18) | (col << 8) | minor
        if arch == 'UltraScale':
            return (block << 23) | (row << 17) | (col << 7) | minor
        return (block << 23) | (half << 22) | (row << 17) | (col << 7) | minor

Migration notes
===============

* **UltraScale drops the half bit.**  7-series splits the device into top and
  bottom halves (rows counted centre-to-top then centre-to-bottom, bit 22
  selects).  UltraScale removes this: rows are counted bottom-to-top in a
  single space.
* **UltraScale+ shifts block/row/column up one bit** and **widens the minor
  field to 8 bits**, accommodating the larger column count of the bigger dies.

Tile grid relationship
======================

The bit database maps tiles onto frames via the tile grid (``tilegrid.json``).
Each tile record carries ``{block, half, row, col, base, frames, offset,
nbits}`` where ``base`` is the FAR of minor 0.  Within a clock-region row, a
tile anchored at INT row ``r`` (counted from the bottom of the clock region)
starts at bit ``r * bits_per_row`` (plus the centre HCLK/RCLK bits for the
upper half).  The per-architecture geometry is:

.. list-table::
   :header-rows: 1
   :widths: 25 20 20 20 20

   * - Architecture
     - Rows/CR
     - Bits/row
     - Centre bits
     - Words/frame
   * - Series7
     - 50
     - 64
     - 32
     - 101
   * - UltraScale
     - 60
     - 64
     - 96
     - 123
   * - UltraScale+
     - 60
     - 48
     - 96
     - 93

See :doc:`/methodology/tile_grid` for how the tile grid is learned from
designs.

ECC
===

Frame ECC bits are recomputed from frame contents and are **not** part of any
tile.  They are excluded from the bit database via
:func:`generic.python.bitstream.is_ecc_bit` / :func:`ecc_mask`:

* **Series7**: word 50, bits 0-12 (13-bit XOR-based ICAP ECC)
* **UltraScale**: word 60 (all 32 bits) and word 61 bits 0-15
* **UltraScale+**: word 45 (all 32 bits) and word 46 bits 0-15

The UltraScale/UltraScale+ ECC is the ``FRAME_ECCE3`` / ``FRAME_ECCE4``
mechanism reserved for the SEM IP (UG570 Chapter 10, PG187).

See Also
========

* :doc:`/format/bitstream_container` — packet stream
* :doc:`/format/crc` — CRC-32C
* :doc:`/registers/far` — FAR register detail
* :doc:`/methodology/tile_grid` — tile grid learning
* UG570 §5 and Tables 9-20/9-21
* :source:`generic/python/bitstream.py` — ``far_fields``, ``make_far``, ``is_ecc_bit``