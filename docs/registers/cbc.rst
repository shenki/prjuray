.. SPDX-License-Identifier: Apache-2.0
.. Copyright 2020-2026 F4PGA Authors

====================================
CBC — AES IV Register (01011)
====================================

CBC (address ``01011``) is a read/write register holding the AES
initialisation vector.  The UG570 text refers to it as ``AES_IV``.

* **Access**: Read/Write
* **Address**: ``01011``

UltraScale/UltraScale+ use **AES-GCM** for bitstream encryption (7-series used
AES-CBC).  The CBC register provides the IV for the encryption engine.

See Also
========

* :doc:`/registers/index` — full register map
* :doc:`/registers/ctl0` — DEC (decryption enable), EFUSE_KEY
* :doc:`/format/crc` — encrypted bitstream authentication
* UG570 §9; XAPP1267 (Encryption & Authentication)