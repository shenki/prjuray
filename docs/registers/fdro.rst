.. SPDX-License-Identifier: Apache-2.0
.. Copyright 2020-2026 F4PGA Authors

=========================================
FDRO — Frame Data Output Register (00011)
=========================================

FDRO (address ``00011``, ``REG_FDRO``) is the read-only register through which
configuration frame data is read back from the device.

* **Access**: Read
* **Address**: ``00011``

A readback (FDRO) stream is preceded by 10 pipeline words and 1 pad frame.  If
the device may run the SEM IP or readback-CRC, 130 NOOPs follow the sync word
(UG570 §9).  Readback capture of CLB FF / BRAM / SRL / DRAM is enabled via
``CTL1`` bit 23 (CAPTURE), which replaces the removed 7-series CAPTUREE2.

.. warning::
   Config readback / partial reconfiguration couples into MMCM/PLL VCOs and
   causes jitter (Xilinx AR#71314).

See Also
========

* :doc:`/registers/ctl1` — CAPTURE (readback capture)
* :doc:`/registers/cor1` — readback-CRC control (SEM IP)
* :doc:`/format/frames` — frame layout
* UG570 §9; AR#71314; XAPP1230