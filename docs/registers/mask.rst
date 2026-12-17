.. SPDX-License-Identifier: Apache-2.0
.. Copyright 2020-2026 F4PGA Authors

==================================
MASK — Write Mask Register (00110)
==================================

MASK (address ``00110``) is a read/write register that masks writes to other
configuration registers.

* **Access**: Read/Write
* **Address**: ``00110``

**A write to MASK must precede every CTL0 and CTL1 write** (UG570 §9).  The
canonical bitstream sequence interleaves MASK writes around CTL0/CTL1::

    MASK     (3000C001)
    CTL0     (3000A001, 00000501)
    MASK
    CTL1     (30030001)

See Also
========

* :doc:`/registers/ctl0` — CTL0 (MASK-gated)
* :doc:`/registers/ctl1` — CTL1 (MASK-gated)
* UG570 §9