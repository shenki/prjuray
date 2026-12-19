.. SPDX-License-Identifier: Apache-2.0
.. Copyright 2020-2026 F4PGA Authors

=======
DSP48E2
=======

`Project U-Ray`_ names every configuration bit of the UltraScale+ DSP48E2 slice.  This page is the primitive's reference: its port and parameter surface, the generated config-bit tables (one row per named feature and value), the canonical FASM vocabulary for the site, and the citations behind every name.

The generated content comes from the bit database (``segbits_dsp.db``, 10 named features) and the Vivado primitive dump (``build/meta/prims/UltraScalePlus.txt``); it regenerates from those inputs and must not be hand-edited.

.. TODO(prose): one-paragraph overview: what a DSP48E2 is, why the bit-level documentation matters to a Verilog-to-bitstream flow (maintainer prose)

===========
Site census
===========

.. list-table::
   :header-rows: 1
   :widths: 45 55

   * - Item
     - Value
   * - Tile type
     - ``DSP`` (two ``DSP48E2`` sites per tile)
   * - DSP tiles in die ``testdie`` (tilegrid = tiles TSV, type-exact)
     - 2
   * - DSP48E2 sites in die (TSV site column; 2 per DSP tile)
     - 4
   * - Named config-bit features (DB)
     - 10 lines
   * - Unexplained set bits (corpus residual)
     - 1 (``unexplained_dsp.txt``)

=============
Block diagram
=============

.. TODO(prose): caption: what the reader should take from the sub-block composition figure (UG579 Fig 2-1 style overview)

Diagram slot — generated from Verilog, not hand-drawn (ARCHITECTURE.md §5 recipe): Yosys ``read_verilog; proc; opt; write_json`` per sub-block of ``dsp48e2_low.v``, then netlistsvg to SVG; the top-level diagram keeps sub-blocks as boxes (``hierarchy`` without flatten).  Until the low-level model lands, the slot shows the UG579 sub-block outline:

::

    .. figure:: ../_static/dsp48e2_top.svg
       :alt: DSP48E2 sub-block composition
       :width: 90%
  
    .. TODO(diagram): run SKELETON/diagrams/gen_diagrams.sh
       (yosys write_json -> netlistsvg) once rtl/ is real;
       until then this figure:: is inert.

.. _Project U-Ray: https://github.com/f4pga/prjuray

============
Port surface
============

The primitive view exposes 6 IN and 3 OUT pins (bit-blasted buses; the unisim module surface is 6 inputs / 3 outputs).  Pin names are the DB's routing vocabulary — they are the wires the site-pip (``sp``) and pin layers below connect.

.. TODO(prose): prose: how the port groups below map onto the UG579 block diagram (maintainer prose)

**IN ports** (6 pins, 60 bits):

.. list-table::
   :header-rows: 1
   :widths: 20 62 18

   * - Group
     - Pins
     - Width
   * - Operand data
     - ``A``, ``B``
     - variable
   * - Control bus
     - ``OPMODE``
     - 9
   * - Clock
     - ``CLK``
     - 1
   * - Enable
     - ``CEA1``
     - 1
   * - Reset
     - ``RSTA``
     - 1

**OUT ports** (3 pins, 97 bits):

.. list-table::
   :header-rows: 1
   :widths: 20 62 18

   * - Group
     - Pins
     - Width
   * - Result
     - ``P``, ``PCOUT``
     - 48
   * - Carry / flags
     - ``OVERFLOW``
     - 1

========================
Configuration parameters
========================

The Vivado primitive dump lists 4 cell properties for DSP48E2; only the 7 below are configuration (the rest are synthesis/placement attributes with no bitstream effect — ``BLOCK_SYNTH.*``, ``AIE.*`` and friends).  Legal values and defaults are the prims dump's own columns, cross-checked against the unisim 2020.1 defaults in ``param2feature.UNISIM_DEFAULTS`` (the Stage-1 oracle); the last column is whether the current DB names the feature.

.. list-table::
   :header-rows: 1
   :widths: 24 22 22 16 12 10

   * - Parameter
     - DB family(ies)
     - Legal values
     - unisim default
     - prims default
     - DB names it
   * - ``AREG``
     - ``DSP_ALU``
     - ``0/1/2``
     - ``1``
     - ``1``
     - yes
   * - ``IS_CLK_INVERTED``
     - ``CLK``, ``DSP_ALU``
     - ``0/1``
     - ``0``
     - ``(none)``
     - yes
   * - ``PREG``
     - ``DSP_OUTPUT``
     - ``0/1``
     - ``1``
     - ``1``
     - yes
   * - ``IS_OPMODE_INVERTED``
     - ``DSP_ALU``
     - ``9-bit vector``
     - ``0 (vector)``
     - ``(none)``
     - yes
   * - ``IS_RSTA_INVERTED``
     - ``RSTA``
     - ``0/1``
     - ``0``
     - ``(none)``
     - yes
   * - ``AMULTSEL``
     - ``DSP_MULTIPLIER``
     - ``A/AD``
     - ``?``
     - ``(none)``
     - yes
   * - ``BMULTSEL``
     - ``DSP_MULTIPLIER``
     - ``B/AD``
     - ``?``
     - ``(none)``
     - **no**

.. TODO(prose): prose: the register-pair and SIMD/multiplier legality rules (check_legality in param2feature.py) and why the corpora randomise illegal combinations (maintainer prose)

==========================================
Configuration bits (generated from the DB)
==========================================

One table per DB family.  *Values* are the ``=value`` spellings observed in the corpus; *features* counts distinct DB names (per-bit spellings included); *bits* is the distinct set-bit population with a sample — the full inventory is the FASM list below, which carries every name verbatim.  ``!`` default-clear bits are listed per name in the DB, not repeated here.

.. TODO(prose): prose: the four-layer story (cfg / inversion / pin / pip, CONFIG_SURFACE.md §1) — how a cell parameter becomes bits, and why inversions are config bits, not Verilog ``~`` (maintainer prose)

----------------------------------------
Datapath BEL families (Layer A: ``cfg``)
----------------------------------------

~~~~~~~~~~~
``DSP_ALU``
~~~~~~~~~~~

.. list-table::
   :header-rows: 1
   :widths: 26 16 7 6 26 19

   * - Feature
     - Values in DB
     - Names
     - Bits
     - FASM example
     - Bits (sample)
   * - ``AREG``
     - ``0`` / ``2``
     - 2
     - 3
     - ``DSP48E2_X0Y0.DSP_ALU.AREG=0``
     - 04_017 04_018 05_001
   * - ``IS_OPMODE_INVERTED[7]``
     - ``1``
     - 1
     - 1
     - ``DSP48E2_X0Y0.DSP_ALU.IS_OPMODE_INVERTED[7]=1``
     - 01_117

~~~~~~~~~~~~~~~~~~
``DSP_MULTIPLIER``
~~~~~~~~~~~~~~~~~~

.. list-table::
   :header-rows: 1
   :widths: 26 16 7 6 26 19

   * - Feature
     - Values in DB
     - Names
     - Bits
     - FASM example
     - Bits (sample)
   * - ``AMULTSEL``
     - ``A``
     - 1
     - 1
     - ``DSP48E2_X0Y0.DSP_MULTIPLIER.AMULTSEL=A&DSP48E2_X0Y0.DSP_MULTIPLIER.BMULTSEL=B``
     - 04_083

~~~~~~~~~~~~~~
``DSP_OUTPUT``
~~~~~~~~~~~~~~

.. list-table::
   :header-rows: 1
   :widths: 26 16 7 6 26 19

   * - Feature
     - Values in DB
     - Names
     - Bits
     - FASM example
     - Bits (sample)
   * - ``PREG``
     - ``1``
     - 1
     - 1
     - ``DSP48E2_X0Y0.DSP_OUTPUT.PREG=1``
     - 06_033

------------------------------------------------------------------
Site-level pin families (Layer B: clock, reset, carry-in polarity)
------------------------------------------------------------------

~~~~~~~
``CLK``
~~~~~~~

.. list-table::
   :header-rows: 1
   :widths: 26 16 7 6 26 19

   * - Feature
     - Values in DB
     - Names
     - Bits
     - FASM example
     - Bits (sample)
   * - ``IS_CLK_INVERTED[0]``
     - ``0``
     - 1
     - 1
     - ``DSP48E2_X0Y0.CLK.IS_CLK_INVERTED[0]=0``
     - 04_040

~~~~~~~~
``RSTA``
~~~~~~~~

.. list-table::
   :header-rows: 1
   :widths: 26 16 7 6 26 19

   * - Feature
     - Values in DB
     - Names
     - Bits
     - FASM example
     - Bits (sample)
   * - ``IS_RSTA_INVERTED[0]``
     - ``0``
     - 1
     - 1
     - ``DSP48E2_X0Y0.RSTA.IS_RSTA_INVERTED[0]=0``
     - 04_087
   * - ``RSTA_LEVEL``
     - ``1``
     - 1
     - 1
     - ``DSP48E2_X0Y0.RSTA.RSTA_LEVEL=1``
     - 04_087

----------------------------------
Pin layer (Layer C: constant ties)
----------------------------------

~~~~~~~
``PIN``
~~~~~~~

.. list-table::
   :header-rows: 1
   :widths: 26 16 7 6 26 19

   * - Feature
     - Values in DB
     - Names
     - Bits
     - FASM example
     - Bits (sample)
   * - ``CEP``
     - ``VCC``
     - 1
     - 1
     - ``DSP48E2_X0Y1.PIN.CEP=VCC``
     - 04_100

------------------------------------------------
Site-pip layer (Layer B: ``*.SP.D.O`` inverters)
------------------------------------------------

~~~~~~~~~~~~~~~
``ALUMODE0INV``
~~~~~~~~~~~~~~~

.. list-table::
   :header-rows: 1
   :widths: 26 16 7 6 26 19

   * - Feature
     - Values in DB
     - Names
     - Bits
     - FASM example
     - Bits (sample)
   * - ``SP.D.O``
     - —
     - 1
     - 2
     - ``DSP48E2_X0Y0.ALUMODE0INV.SP.D.O``
     - 01_021 01_069

.. note::
   The DB names *observed* positions only.  Legal table options no sampled site ever exercised are tracked in ``param2feature``: ``DB_UNNAMED_PAIRS`` (EN_SCAN — always NO_SCAN in the corpora) and ``TABLE_DB_GAPS`` (din3/din13/din23 VCC).  Closing them is corpus work (walk-ones/walk-zeros designs), not a docs task.

============================================
Parameter → feature mapping (Stage-1 oracle)
============================================

Generated from ``models/dsp48e2/mapping/param2feature.py`` — the tables the low-level model's mapping layer will use, so the documentation and the model cannot drift: the docs read the oracle's own data structures, they do not fork them.  Per-bit options emit one FASM line per set bit (``...IS_OPMODE_INVERTED[7]=1``); data registers (PATTERN/MASK/RND) are 48-bit settable options.

.. list-table::
   :header-rows: 1
   :widths: 26 32 42

   * - DB family
     - Feature
     - Value domain
   * - ``CLK``
     - ``IS_CLK_INVERTED``
     - ``0/1``
   * - ``DSP_ALU``
     - ``AREG``
     - ``0/1/2``
   * - ``DSP_ALU``
     - ``IS_CLK_INVERTED``
     - ``0/1``
   * - ``DSP_ALU``
     - ``IS_OPMODE_INVERTED``
     - ``9-bit vector``
   * - ``DSP_MULTIPLIER``
     - ``AMULTSEL``
     - ``A/AD``
   * - ``DSP_MULTIPLIER``
     - ``BMULTSEL``
     - ``B/AD``
   * - ``DSP_OUTPUT``
     - ``PREG``
     - ``0/1``
   * - ``RSTA``
     - ``IS_RSTA_INVERTED``
     - ``0/1``
   * - ``RSTA``
     - ``RSTA_LEVEL``
     - ``0/1``

==================================
Low-model option surface (Stage 2)
==================================

Generated from ``param2feature.LOW_OPTIONS`` — the complete option surface of ``models/dsp48e2/dsp48e2_low.v``: every family/feature spelling above minus the 1 dual-family aliases (``OPTION_ALIASES``), 8 options against 9 spellings.  Option names are the canonical raw form ``<FAMILY>_<FEATURE>`` via ``option_name()``.

.. list-table::
   :header-rows: 1
   :widths: 34 22 26 18

   * - Option
     - DB family
     - Feature
     - Value domain
   * - ``CLK_IS_CLK_INVERTED``
     - ``CLK``
     - ``IS_CLK_INVERTED``
     - ``0/1``
   * - ``DSP_ALU_AREG``
     - ``DSP_ALU``
     - ``AREG``
     - ``0/1/2``
   * - ``DSP_ALU_IS_OPMODE_INVERTED``
     - ``DSP_ALU``
     - ``IS_OPMODE_INVERTED``
     - ``9-bit vector``
   * - ``DSP_MULTIPLIER_AMULTSEL``
     - ``DSP_MULTIPLIER``
     - ``AMULTSEL``
     - ``A/AD``
   * - ``DSP_MULTIPLIER_BMULTSEL``
     - ``DSP_MULTIPLIER``
     - ``BMULTSEL``
     - ``B/AD``
   * - ``DSP_OUTPUT_PREG``
     - ``DSP_OUTPUT``
     - ``PREG``
     - ``0/1``
   * - ``RSTA_IS_RSTA_INVERTED``
     - ``RSTA``
     - ``IS_RSTA_INVERTED``
     - ``0/1``
   * - ``RSTA_RSTA_LEVEL``
     - ``RSTA``
     - ``RSTA_LEVEL``
     - ``0/1``

The 1 collapses: Stage-3 emission duplicates the FASM line for the second spelling from the one option — the DB names the same frame position under both families (one bit, two names): ``DSP_ALU.IS_CLK_INVERTED`` -> ``CLK_IS_CLK_INVERTED``.

=============================================
FASM feature inventory (5A canonical dialect)
=============================================

Every named feature as a canonical FASM line — the raw-name dialect :doc:`/format/fasm` specifies (sorted and unique per ``fasmnames.canonical_lines``; 10 lines from 10 DB records).  These lines are the DB's own names in canonical form: they resolve against ``segbits_dsp.db`` through ``fasm2frames.py`` with zero translation.

::

  DSP48E2_X0Y0.ALUMODE0INV.SP.D.O
  DSP48E2_X0Y0.CLK.IS_CLK_INVERTED[0]=0
  DSP48E2_X0Y0.DSP_ALU.AREG=0
  DSP48E2_X0Y0.DSP_ALU.AREG=2
  DSP48E2_X0Y0.DSP_ALU.IS_OPMODE_INVERTED[7]=1
  DSP48E2_X0Y0.DSP_MULTIPLIER.AMULTSEL=A&DSP48E2_X0Y0.DSP_MULTIPLIER.BMULTSEL=B
  DSP48E2_X0Y0.DSP_OUTPUT.PREG=1
  DSP48E2_X0Y0.RSTA.IS_RSTA_INVERTED[0]=0
  DSP48E2_X0Y0.RSTA.RSTA_LEVEL=1
  DSP48E2_X0Y1.PIN.CEP=VCC

=========
Citations
=========

.. list-table::
   :header-rows: 1
   :widths: 10 40 50

   * - Doc
     - Title
     - Used for
   * - UG579
     - UltraScale Architecture DSP48E2 Slice (v1.11)
     - Control encodings: Tables 2-1..2-11 (OPMODE/INMODE/ALUMODE/CARRYINSEL), Figs 2-5..2-13 (pipeline stages, carry-in mux, multiplier), Ch. 5 (cascade); §4 (dedicated column routing)
   * - UG570
     - UltraScale Architecture Configuration
     - Frame geometry / configuration frames the DB's ``frame_bit`` codes address
   * - DS890
     - UltraScale Architecture and Product Data Sheet
     - Site/tile census cross-check (two DSP48E2 sites per DSP tile) and per-part DSP enablement (Table 7: the census rows above)

.. TODO(prose): per-row citation audit: confirm each table/figure number against the pinned UG579 revision before publish (maintainer prose task — the generator emits the mapping the model track already verified, the reviewer confirms the doc numbers)

=====================================
Related pages and external references
=====================================

- :doc:`/format/fasm` — the FASM naming layer this page's inventory obeys (5A dialect, raw-name canonical text)
- :doc:`/methodology/bit_database` — the segbits file format the config-bit tables are generated from
- :doc:`/methodology/differential_analysis` — how the DB is mined (gates G1–G5)
- `XilinxUnisimLibrary <https://github.com/Xilinx/XilinxUnisimLibrary>`_ — the Apache-2.0 2020.1 snapshot (commit ``1c8e05f``) whose ``DSP48E2.v`` parameter surface ``UNISIM_DEFAULTS`` mirrors
- `prjxray features.py (DSP48E1 position families) <https://github.com/f4pga/prjxray>`_ — the 7-series precedent for the 23 position-family bits this DB's unexplained list contains
- siliconprawn xcku5p die map — TODO(link): pin the exact URL in the review pass (link plan §'silicon-photo links' of the umbrella doc)

============
Regeneration
============

Generated by ``generic/python/docgen/run_docgen.py`` (version 1.0).  The bit database and the tile grid are resolved published-first with build-tree fallback; this page records resolved inputs by content hash, not tree path, so byte-identical trees render byte-identical pages — the tree consumed at generation time is printed by the CLI and recorded in the regeneration manifest (build state, not committed).  A DB refresh changes a hash, which changes this footer, which is the incremental-regeneration key and the reviewer's drift signal:

.. list-table::
   :header-rows: 1
   :widths: 70 30

   * - Input
     - sha256 (first 16)
   * - build/meta/prims/UltraScalePlus.txt
     - ``98ac0e613d49a315``
   * - build/meta/tiles/testdie.tsv
     - ``6f3181f200da420c``
   * - models/dsp48e2/mapping/param2feature.py
     - ``c6d41a3886a52428``
   * - segbits_dsp.db (bit database)
     - ``9e4d796f9b1afb21``
   * - testdie/tilegrid.json (tile grid)
     - ``61e4caa4b133bd84``

