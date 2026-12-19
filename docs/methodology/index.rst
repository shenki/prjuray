.. SPDX-License-Identifier: Apache-2.0
.. Copyright 2020-2026 F4PGA Authors

=======================
Methodology Overview
=======================

This project documents the Xilinx UltraScale / UltraScale+ bitstream format
using the techniques established by `Project X-Ray`_ (prjxray) and extended by
`Project U-Ray`_ (prjuray).  Rather than reading Xilinx's undocumented binary
configuration format from manuals alone, the methodology treats **Vivado as a
black box**: it generates thousands of tiny designs, captures the resulting
bitstreams, and cross-correlates them to discover which configuration bits
control which fabric features.

.. _Project X-Ray: https://github.com/f4pga/prjxray
.. _Project U-Ray: https://github.com/mithro/prjuray

The prjxray lineage
===================

prjxray (7-series) established the core methodology:

1. **Black-box differential fuzzing** — generate design variants, run Vivado,
   extract changed bits, build per-tile ``segbits_*.db`` databases.
2. **Frame/word/bit + segbit addressing** — tied to Xilinx's configuration
   architecture.
3. **Layered database** — raw segbits → masks → tile types → FASM names.
4. **Bidirectional FASM ↔ bitstream tooling** with ECC/CRC handling.
5. **Generated documentation** of the recovered format.

prjuray (UltraScale/UltraScale+) extended this with a **generic flow** that is
architecture-independent: no hand-written per-tile fuzzers, just random designs
plus feature correlation.  This project builds on that generic flow.

The generic flow pipeline
=========================

The :source:`generic/` directory holds the architecture-independent flow.  Its
steps (from :source:`generic/README.md`):

.. list-table::
   :header-rows: 1
   :widths: 30 40 30

   * - Step
     - Tool
     - Output
   * - Device metadata
     - ``tcl/dump_tiles.tcl`` etc.
     - ``build/meta/``
   * - Die grouping
     - ``python/die_groups.py``
     - ``build/meta/die_groups.json``
   * - Random designs
     - ``python/gen_design.py`` + ``tcl/netlist.tcl``
     - ``build/designs/<die>/<tag>/s<seed>/``
   * - Tile grid evidence
     - ``python/tilegrid.py --evidence``
     - ``evidence.json``
   * - Frame column alignment
     - ``python/colalign.py``
     - ``colmap.json``, ``model.json``
   * - Tile grid
     - ``python/tilegrid.py``
     - ``build/db/<arch>/<die>/tilegrid.json``
   * - Bit database
     - ``python/mkdb.py``
     - ``segbits_<tiletype>.db``, ``defaults_<tiletype>.db``
   * - Checking / decoding
     - ``python/check.py``
     - undocumented bit report, FASM
   * - FASM naming / disassembly
     - ``python/bit2fasm.py`` (naming layer ``python/fasmnames.py``)
     - canonical ``.fasm`` text, decode report
   * - FASM assembly
     - ``python/fasm2frames.py`` (library ``python/fasmasm.py``),
       ``python/export_required_features.py``
     - frames (``.frm`` / bits.npz-shape ``.npz``), per-die
       ``required_features.fasm`` + raw-bits sidecar
   * - Generated primitive docs
     - ``python/docgen/run_docgen.py`` (gate core
       ``python/docgen/gates.py``, G6-docs)
     - committed ``docs/primitives/*.rst`` reference pages, drift-gated

See :doc:`/methodology/tile_grid` and :doc:`/methodology/bit_database` for
detail.

Target devices
==============

This project targets **Kintex UltraScale+ (XCKU3P, XCKU5P)** as its primary
reference device, within the broader UltraScale/UltraScale+ coverage of the
generic flow.  Both parts are supported by the free Vivado tier:

* **Vivado 2025.2 ML Standard (WebPACK)** — no license required.
* **Vivado 2026.1 BASIC tier** — free, node-locked license (annual renewal).

Real production packages for XCKU3P/XCKU5P: FFVA676, FFVB676, SFVB784,
FFVD900 (and FFRB676/SFRB784 for the ruggedized XQKU5P).

Coverage status
===============

The generic flow documents every die in the Vivado 2025.2 WebPACK edition
(29 dies, 102 devices).  Completeness is measured by *undocumented bits* —
set bits in held-out designs that no feature explains.  Current medians
(from the prjuray README, 2026-09-28):

* UltraScale+ large dies: 44-110 undocumented bits per design.
* UltraScale+ small dies: 260-511.
* UltraScale (xcku025/035): 1,050-2,109 (least complete).

The remaining undocumented bits are mostly rare routing bits in INT/CLB tiles,
unused pin programming, and designs that fail to place/route.

See Also
========

* :doc:`/methodology/tile_grid` — tile grid learning
* :doc:`/methodology/bit_database` — segbit database format
* :doc:`/methodology/differential_analysis` — the fuzzer methodology
* :doc:`/primitives/index` — generated per-primitive reference pages
  (DSP48E2 pilot) and the G6-docs gate
* :source:`generic/README.md`