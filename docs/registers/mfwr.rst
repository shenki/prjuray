.. SPDX-License-Identifier: Apache-2.0
.. Copyright 2020-2026 F4PGA Authors

=====================================
MFWR — MultiBoot/MFWR Control (01010)
=====================================

MFWR (address ``01010``, ``REG_MFWR``) controls the MultiBoot / MultiBoot
Write Register function.

* **Access**: Write
* **Address**: ``01010``

MFWR is associated with the CMD ``MFW`` opcode (``00010``) and the warm-boot
mechanism.  It works together with WBSTAR (warm boot START address).

See Also
========

* :doc:`/registers/index` — full register map
* :doc:`/registers/cmd` — MFW opcode
* :doc:`/registers/wbstar` — WBSTAR (warm boot address)
* UG570 §9