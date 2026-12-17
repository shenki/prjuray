.. SPDX-License-Identifier: Apache-2.0
.. Copyright 2020-2026 F4PGA Authors

========================================
FDRI — Frame Data Input Register (00010)
========================================

FDRI (address ``00010``, ``REG_FDRI``) is the write-only register through
which configuration frame data is loaded into the device.

* **Access**: Write
* **Address**: ``00010``

Frame data is written as a Type-1 header packet (zero word count) followed by
a Type-2 packet carrying the full word count, then the frame words.  Each
frame is ``words_per_frame`` 32-bit words (93 for UltraScale+, 123 for
UltraScale, 101 for 7-series).  FAR auto-increments after each frame; two zero
padding frames are inserted at block-type/half/row boundaries.

The reference parser extracts frames in
:func:`generic.python.bitstream.frames_sequential` (normal bitstream, using
the device frame list) and :func:`generic.python.bitstream.frames_explicit`
(per-frame-CRC bitstream, where each FDRI is followed by a FAR naming the
frame just written).

.. note::
   FDRI is illegal until the IDCODE register matches the device's ID code
   (UG570 Table 9-15; ``STAT`` bit 15 ``IDCODE_ERROR``).

See Also
========

* :doc:`/registers/far` — frame addressing
* :doc:`/registers/idcode` — IDCODE prerequisite
* :doc:`/format/frames` — frame layout
* :source:`generic/python/bitstream.py`
* UG570 §9