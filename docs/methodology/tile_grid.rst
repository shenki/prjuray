.. SPDX-License-Identifier: Apache-2.0
.. Copyright 2020-2026 F4PGA Authors

=========================
Tile Grid Learning
=========================

The tile grid maps each fabric tile onto its configuration frames.  It is
*learned* from the random designs rather than hand-specified, using the
evidence-correlation and column-alignment machinery in
:source:`generic/python/tilegrid.py` and :source:`generic/python/colalign.py`.

Frame geometry per architecture
===============================

Within a clock-region row, a tile anchored at INT row ``r`` (counted from the
bottom of the clock region) starts at bit ``r * bits_per_row`` (plus the
centre HCLK/RCLK bits for the upper half).  Tiles in the HCLK/RCLK row own the
centre bits.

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

Frame row learning
==================

The frame row of each clock-region row is learned from the designs: a tile's
usage pattern matches the change pattern of its window.  ``tilegrid.py
--designs <roots> --evidence <file>`` saves this evidence and, for every clock
region row, a score of every (grid column, frame column) pair.

Frame column alignment (colalign.py)
====================================

The frame column ("major") of each grid column is structural.  Frame columns
follow grid columns left to right; each covers a run of neighbouring grid
columns, and its frame count (from the bitstream's frame-address enumeration)
is characteristic of the tile columns it covers.  Each grid column gets a
*kind* (its tile type with sites, else the most common tile type with PIPs).

The ordered kinds of a clock-region row are aligned with the ordered frame
columns by dynamic programming (a monotonic HMM) scoring:

* ``log P(frame count | kind)`` (Witten-Bell smoothed)
* ``log P(new frame column | previous kind, kind)``
* design activity score (tie breaker)
* cost for grid columns left out / frame columns without grid columns
* vertical consistency across clock-region rows

The tables are learnt by hard EM over all dies of an architecture.

tilegrid.json format
====================

Each tile maps to a list of regions::

    {"block", "half", "row", "col", "base", "frames", "offset", "nbits"}

where ``base`` is the FAR of minor 0, ``frames`` the frame count, ``offset``
the first bit in the frame, and ``nbits`` the bit count.

Region kinds (UltraScale+)
==========================

The learnt frame-count table for UltraScale+ includes (from colalign.py):
INT 76, CLE 16, BRAM 6, DSP 8, and others.  PS8 tiles (UltraScale+ ``PSS_ALTO``)
own no frame column — the PS is configured through its registers.

Per-architecture config
=======================

:source:`generic/tilegrid_config.json` lists dies that use only region designs
(``region_dies``) and dies whose activity initialises colalign (``init_dies``),
per architecture.  ``xcku3p`` is listed among the UltraScale+ ``region_dies``.

See Also
========

* :doc:`/methodology/index` — methodology overview
* :doc:`/methodology/bit_database` — segbit database
* :doc:`/format/frames` — FAR addressing
* :source:`generic/python/tilegrid.py`, :source:`generic/python/colalign.py`