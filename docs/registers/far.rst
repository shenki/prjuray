.. SPDX-License-Identifier: Apache-2.0
.. Copyright 2020-2026 F4PGA Authors

====================================
FAR — Frame Address Register (00001)
====================================

FAR (address ``00001``) is a read/write register that selects the configuration
frame accessed by subsequent FDRI/FDRO operations.  Its bit-field layout
**shifts between architectures** — this is one of the most important
UltraScale/UltraScale+ differences to document.

UltraScale+ field layout
========================

.. code-block:: text

     31  27 26    24 23        18 17         8 7          0
    +--------+--------+-----------+-----------+------------+
    |reserved | block  |   row     |  column   |   minor    |
    +--------+--------+-----------+-----------+------------+

* block:   ``[26:24]`` (3 bits)
* row:     ``[23:18]`` (6 bits)
* column:  ``[17:8]``  (10 bits)
* minor:   ``[7:0]``   (8 bits)

UltraScale field layout
=======================

.. code-block:: text

     31    26 25    23 22        17 16        7 6         0
    +---------+--------+-----------+----------+-----------+
    | reserved  | block  |   row     |  column  |   minor   |
    +---------+--------+-----------+----------+-----------+

* block:   ``[25:23]`` (3 bits)
* row:     ``[22:17]`` (6 bits)
* column:  ``[16:7]``  (10 bits)
* minor:   ``[6:0]``   (7 bits)

7-series field layout (for comparison)
======================================

.. code-block:: text

     31    26 25    23 22 21    17 16        7 6         0
    +---------+--------+--+---------+----------+-----------+
    | reserved  | block  |H |  row   |  column  |   minor   |
    +---------+--------+--+---------+----------+-----------+

* block:   ``[25:23]`` (3 bits)
* half:    ``[22]``    (1 bit)
* row:     ``[21:17]`` (5 bits)
* column:  ``[16:7]``  (10 bits)
* minor:   ``[6:0]``   (7 bits)

Reference decoder
=================

:func:`generic.python.bitstream.far_fields` implements all three layouts::

    def far_fields(arch, far):
        if arch == 'UltraScalePlus':
            return ((far >> 24) & 7, 0, (far >> 18) & 0x3f,
                    (far >> 8) & 0x3ff, far & 0xff)
        if arch == 'UltraScale':
            return ((far >> 23) & 7, 0, (far >> 17) & 0x3f,
                    (far >> 7) & 0x3ff, far & 0x7f)
        return ((far >> 23) & 7, (far >> 22) & 1, (far >> 17) & 0x1f,
                (far >> 7) & 0x3ff, far & 0x7f)

and the inverse :func:`generic.python.bitstream.make_far`::

    def make_far(arch, block, half, row, col, minor):
        if arch == 'UltraScalePlus':
            return (block << 24) | (row << 18) | (col << 8) | minor
        if arch == 'UltraScale':
            return (block << 23) | (row << 17) | (col << 7) | minor
        return (block << 23) | (half << 22) | (row << 17) | (col << 7) | minor

Auto-increment
==============

FAR auto-increments after each frame write through FDRI.  The increment skips
the two zero padding frames inserted at block-type / half / row boundaries and
at the end of the write (see :func:`generic.python.bitstream.frames_sequential`).

Block type values
=================

Only ``000`` (fabric) and ``001`` (BRAM) appear in normal UltraScale/US+
bitstreams.  UltraScale+ never uses block types ``010``/``011``/``100``.

See Also
========

* :doc:`/format/frames` — frame layout and ECC
* :doc:`/registers/fdri` — frame data write
* :doc:`/registers/cmd` — WCFG/RCFG modes
* UG570 Tables 9-20/9-21
* :source:`generic/python/bitstream.py`