.. SPDX-License-Identifier: Apache-2.0
.. Copyright 2020-2026 F4PGA Authors

=======
DSP48E2
=======

`Project U-Ray`_ names every configuration bit of the UltraScale+ DSP48E2 slice.  This page is the primitive's reference: its port and parameter surface, the generated config-bit tables (one row per named feature and value), the canonical FASM vocabulary for the site, and the citations behind every name.

The generated content comes from the bit database (``segbits_dsp.db``, 548 named features) and the Vivado primitive dump (``build/meta/prims/UltraScalePlus.txt``); it regenerates from those inputs and must not be hand-edited.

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
   * - DSP tiles in die ``xcku3p`` (tilegrid = tiles TSV, type-exact)
     - 912
   * - DSP48E2 sites in die (TSV site column; 2 per DSP tile)
     - 1,824
   * - DSP48E2 sites enabled — ``xcku5p`` (all parts)
     - 1,824 (100%)
   * - DSP48E2 sites enabled — ``xcku3p`` (all parts)
     - 1,368 (75%)
   * - Named config-bit features (DB)
     - 548 lines
   * - Unexplained set bits (corpus residual)
     - 61 (``unexplained_dsp.txt``)

.. note::
   The die group ``xcku3p`` covers the two Vivado devices that share this
   tile grid (``die_groups.json``); the die directory is named for its
   representative device.  The tiles TSV and tilegrid enumerate the full
   die: 912 ``DSP`` tiles, each with two ``DSP48E2`` sites (1,824 sites),
   plus 95 site-less ``DSP_RBRK``/``DSP_TERM_*`` scaffolding tiles that
   carry no sites and no config bits (excluded from all counts; a ``^DSP``
   prefix grep over-counts them as 1,007 "DSP tiles").  Per-part enablement
   (DS890 Table 7, matching the Vivado ``DSP`` part property): ``xcku5p``
   enables all 1,824 DSP slices; ``xcku3p`` enables 1,368 (75%).  "DSP
   slice" = one ``DSP48E2`` site (UG579).  Design generation draws from the
   full 1,824-site pool and targets max-enablement (``xcku5p``) parts;
   bit-database sampling walks the 912 tilegrid regions per design.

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

The primitive view exposes 38 IN and 12 OUT pins (bit-blasted buses; the unisim module surface is 38 inputs / 12 outputs).  Pin names are the DB's routing vocabulary — they are the wires the site-pip (``sp``) and pin layers below connect.

.. TODO(prose): prose: how the port groups below map onto the UG579 block diagram (maintainer prose)

**IN ports** (38 pins, 267 bits):

.. list-table::
   :header-rows: 1
   :widths: 20 62 18

   * - Group
     - Pins
     - Width
   * - Operand data
     - ``A``, ``B``, ``C``, ``D``
     - variable
   * - Cascade data in
     - ``ACIN``, ``BCIN``, ``PCIN``
     - variable
   * - Control bus
     - ``ALUMODE``, ``CARRYINSEL``, ``INMODE``, ``OPMODE``
     - variable
   * - Carry / sign in
     - ``CARRYCASCIN``, ``CARRYIN``, ``MULTSIGNIN``
     - 1
   * - Clock
     - ``CLK``
     - 1
   * - Enable
     - ``CEA1``, ``CEA2``, ``CEAD``, ``CEALUMODE``, ``CEB1``, ``CEB2``, … (13 pins)
     - 1
   * - Reset
     - ``RSTA``, ``RSTALLCARRYIN``, ``RSTALUMODE``, ``RSTB``, ``RSTC``, ``RSTCTRL``, … (10 pins)
     - 1

**OUT ports** (12 pins, 162 bits):

.. list-table::
   :header-rows: 1
   :widths: 20 62 18

   * - Group
     - Pins
     - Width
   * - Result
     - ``P``, ``PCOUT``, ``XOROUT``
     - variable
   * - Cascade out
     - ``ACOUT``, ``BCOUT``
     - variable
   * - Carry / flags
     - ``CARRYCASCOUT``, ``CARRYOUT``, ``MULTSIGNOUT``, ``OVERFLOW``, ``UNDERFLOW``
     - variable
   * - Pattern detect
     - ``PATTERNBDETECT``, ``PATTERNDETECT``
     - 1

========================
Configuration parameters
========================

The Vivado primitive dump lists 234 cell properties for DSP48E2; only the 46 below are configuration (the rest are synthesis/placement attributes with no bitstream effect — ``BLOCK_SYNTH.*``, ``AIE.*`` and friends).  Legal values and defaults are the prims dump's own columns, cross-checked against the unisim 2020.1 defaults in ``param2feature.UNISIM_DEFAULTS`` (the Stage-1 oracle); the last column is whether the current DB names the feature.

.. list-table::
   :header-rows: 1
   :widths: 24 22 22 16 12 10

   * - Parameter
     - DB family(ies)
     - Legal values
     - unisim default
     - prims default
     - DB names it
   * - ``ACASCREG``
     - ``DSP_A_B_DATA``
     - ``0/1/2``
     - ``1``
     - ``1``
     - yes
   * - ``ADREG``
     - ``DSP_PREADD_DATA``
     - ``0/1``
     - ``1``
     - ``1``
     - yes
   * - ``ALUMODEREG``
     - ``DSP_ALU``
     - ``0/1``
     - ``1``
     - ``1``
     - yes
   * - ``AMULTSEL``
     - ``DSP_MULTIPLIER``, ``DSP_PREADD_DATA``
     - ``A/AD``
     - ``A``
     - ``A``
     - yes
   * - ``AREG``
     - ``DSP_A_B_DATA``
     - ``0/1/2``
     - ``1``
     - ``1``
     - yes
   * - ``AUTORESET_PATDET``
     - ``DSP_OUTPUT``
     - ``NO_RESET/RESET_MATCH/RESET_NOT_MATCH``
     - ``NO_RESET``
     - ``NO_RESET``
     - yes
   * - ``AUTORESET_PRIORITY``
     - ``DSP_OUTPUT``
     - ``RESET/CEP``
     - ``RESET``
     - ``RESET``
     - yes
   * - ``A_INPUT``
     - ``DSP_A_B_DATA``
     - ``DIRECT/CASCADE``
     - ``DIRECT``
     - ``DIRECT``
     - yes
   * - ``BCASCREG``
     - ``DSP_A_B_DATA``
     - ``0/1/2``
     - ``1``
     - ``1``
     - yes
   * - ``BMULTSEL``
     - ``DSP_MULTIPLIER``, ``DSP_PREADD_DATA``
     - ``B/AD``
     - ``B``
     - ``B``
     - yes
   * - ``BREG``
     - ``DSP_A_B_DATA``
     - ``0/1/2``
     - ``1``
     - ``1``
     - yes
   * - ``B_INPUT``
     - ``DSP_A_B_DATA``
     - ``DIRECT/CASCADE``
     - ``DIRECT``
     - ``DIRECT``
     - yes
   * - ``CARRYINREG``
     - ``DSP_ALU``
     - ``0/1``
     - ``1``
     - ``1``
     - yes
   * - ``CARRYINSELREG``
     - ``DSP_ALU``
     - ``0/1``
     - ``1``
     - ``1``
     - yes
   * - ``CREG``
     - ``DSP_C_DATA``
     - ``0/1``
     - ``1``
     - ``1``
     - yes
   * - ``DREG``
     - ``DSP_PREADD_DATA``
     - ``0/1``
     - ``1``
     - ``1``
     - yes
   * - ``INMODEREG``
     - ``DSP_PREADD_DATA``
     - ``0/1``
     - ``1``
     - ``1``
     - yes
   * - ``IS_ALUMODE_INVERTED``
     - ``DSP_ALU``
     - ``4-bit vector``
     - ``0 (vector)``
     - ``(none)``
     - **no**
   * - ``IS_CARRYIN_INVERTED``
     - ``CARRYIN``
     - ``0/1``
     - ``0``
     - ``(none)``
     - yes
   * - ``IS_CLK_INVERTED``
     - ``CLK``, ``DSP_ALU``
     - ``0/1``
     - ``0``
     - ``(none)``
     - yes
   * - ``IS_INMODE_INVERTED``
     - ``DSP_ALU``
     - ``5-bit vector``
     - ``0 (vector)``
     - ``(none)``
     - **no**
   * - ``IS_OPMODE_INVERTED``
     - ``DSP_ALU``
     - ``9-bit vector``
     - ``0 (vector)``
     - ``(none)``
     - **no**
   * - ``IS_RSTALLCARRYIN_INVERTED``
     - ``RSTALLCARRYIN``
     - ``0/1``
     - ``0``
     - ``(none)``
     - yes
   * - ``IS_RSTALUMODE_INVERTED``
     - ``RSTALUMODE``
     - ``0/1``
     - ``0``
     - ``(none)``
     - yes
   * - ``IS_RSTA_INVERTED``
     - ``RSTA``
     - ``0/1``
     - ``0``
     - ``(none)``
     - yes
   * - ``IS_RSTB_INVERTED``
     - ``RSTB``
     - ``0/1``
     - ``0``
     - ``(none)``
     - yes
   * - ``IS_RSTCTRL_INVERTED``
     - ``RSTCTRL``
     - ``0/1``
     - ``0``
     - ``(none)``
     - yes
   * - ``IS_RSTC_INVERTED``
     - ``RSTC``
     - ``0/1``
     - ``0``
     - ``(none)``
     - yes
   * - ``IS_RSTD_INVERTED``
     - ``RSTD``
     - ``0/1``
     - ``0``
     - ``(none)``
     - yes
   * - ``IS_RSTINMODE_INVERTED``
     - ``RSTINMODE``
     - ``0/1``
     - ``0``
     - ``(none)``
     - yes
   * - ``IS_RSTM_INVERTED``
     - ``RSTM``
     - ``0/1``
     - ``0``
     - ``(none)``
     - yes
   * - ``IS_RSTP_INVERTED``
     - ``RSTP``
     - ``0/1``
     - ``0``
     - ``(none)``
     - yes
   * - ``MASK``
     - ``DSP_OUTPUT``
     - ``48-bit data (per-bit)``
     - ``48'h3FFFFFFFFFFF``
     - ``48'h3FFFFFFFFFFF``
     - yes
   * - ``MREG``
     - ``DSP_ALU``, ``DSP_M_DATA``
     - ``0/1``
     - ``1``
     - ``1``
     - yes
   * - ``OPMODEREG``
     - ``DSP_ALU``
     - ``0/1``
     - ``1``
     - ``1``
     - yes
   * - ``PATTERN``
     - ``DSP_OUTPUT``
     - ``48-bit data (per-bit)``
     - ``48'h000000000000``
     - ``48'h000000000000``
     - yes
   * - ``PREADDINSEL``
     - ``DSP_PREADD_DATA``
     - ``A/B``
     - ``A``
     - ``A``
     - yes
   * - ``PREG``
     - ``DSP_OUTPUT``
     - ``0/1``
     - ``1``
     - ``1``
     - yes
   * - ``RND``
     - ``DSP_ALU``
     - ``48-bit data (per-bit)``
     - ``48'h000000000000``
     - ``48'h000000000000``
     - yes
   * - ``SEL_MASK``
     - ``DSP_OUTPUT``
     - ``MASK/C/ROUNDING_MODE1/ROUNDING_MODE2``
     - ``MASK``
     - ``MASK``
     - yes
   * - ``SEL_PATTERN``
     - ``DSP_OUTPUT``
     - ``PATTERN/C``
     - ``PATTERN``
     - ``PATTERN``
     - yes
   * - ``USE_MULT``
     - ``DSP_MULTIPLIER``, ``DSP_PREADD_DATA``
     - ``MULTIPLY/DYNAMIC/NONE``
     - ``MULTIPLY``
     - ``MULTIPLY``
     - yes
   * - ``USE_PATTERN_DETECT``
     - ``DSP_OUTPUT``
     - ``NO_PATDET/PATDET``
     - ``NO_PATDET``
     - ``NO_PATDET``
     - yes
   * - ``USE_SIMD``
     - ``DSP_ALU``
     - ``ONE48/TWO24/FOUR12``
     - ``ONE48``
     - ``ONE48``
     - yes
   * - ``USE_WIDEXOR``
     - ``DSP_ALU``
     - ``TRUE/FALSE``
     - ``FALSE``
     - ``FALSE``
     - yes
   * - ``XORSIMD``
     - ``DSP_ALU``
     - ``XOR24_48_96/XOR12``
     - ``XOR24_48_96``
     - ``XOR24_48_96``
     - yes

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
   * - ``ALUMODEREG``
     - ``0``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_ALU.ALUMODEREG=0``
     - 04_017 05_136
   * - ``CARRYINREG``
     - ``0``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_ALU.CARRYINREG=0``
     - 04_082 04_202
   * - ``CARRYINSELREG``
     - ``0``
     - 2
     - 4
     - ``DSP48E2_X0Y0.DSP_ALU.CARRYINSELREG=0``
     - 04_120 04_125 05_000 … (+1)
   * - ``CARRYIN_LEVEL``
     - ``1``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_ALU.CARRYIN_LEVEL=1``
     - 04_087 04_207
   * - ``IS_CLK_INVERTED[0]``
     - ``0``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_ALU.IS_CLK_INVERTED[0]=0``
     - 04_040 04_160
   * - ``MREG``
     - ``0``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_ALU.MREG=0``
     - 05_086 05_206
   * - ``OPMODEREG``
     - ``0``
     - 2
     - 4
     - ``DSP48E2_X0Y0.DSP_ALU.OPMODEREG=0``
     - 04_120 04_125 05_000 … (+1)
   * - ``RND[0]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_ALU.RND[0]``
     - 04_069 04_189
   * - ``RND[10]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_ALU.RND[10]``
     - 05_063 05_183
   * - ``RND[11]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_ALU.RND[11]``
     - 05_046 05_166
   * - ``RND[12]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_ALU.RND[12]``
     - 05_042 05_162
   * - ``RND[13]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_ALU.RND[13]``
     - 05_049 05_169
   * - ``RND[14]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_ALU.RND[14]``
     - 05_043 05_163
   * - ``RND[15]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_ALU.RND[15]``
     - 04_046 04_166
   * - ``RND[16]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_ALU.RND[16]``
     - 05_036 05_156
   * - ``RND[17]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_ALU.RND[17]``
     - 05_031 05_151
   * - ``RND[18]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_ALU.RND[18]``
     - 05_032 05_152
   * - ``RND[19]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_ALU.RND[19]``
     - 04_033 04_153
   * - ``RND[1]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_ALU.RND[1]``
     - 04_065 04_185
   * - ``RND[20]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_ALU.RND[20]``
     - 04_141 05_021
   * - ``RND[21]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_ALU.RND[21]``
     - 04_013 05_132
   * - ``RND[22]``
     - ``0``
     - 3
     - 5
     - ``DSP48E2_X0Y0.DSP_ALU.RND[22]``
     - 01_069 02_075 03_072 … (+2)
   * - ``RND[23]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_ALU.RND[23]``
     - 04_122 05_002
   * - ``RND[24]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_ALU.RND[24]``
     - 04_007 05_126
   * - ``RND[25]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_ALU.RND[25]``
     - 06_031 06_151
   * - ``RND[26]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_ALU.RND[26]``
     - 07_035 07_155
   * - ``RND[27]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_ALU.RND[27]``
     - 07_037 07_157
   * - ``RND[28]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_ALU.RND[28]``
     - 07_033 07_153
   * - ``RND[29]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_ALU.RND[29]``
     - 07_030 07_150
   * - ``RND[2]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_ALU.RND[2]``
     - 05_070 05_190
   * - ``RND[30]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_ALU.RND[30]``
     - 06_029 06_149
   * - ``RND[31]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_ALU.RND[31]``
     - 07_032 07_152
   * - ``RND[32]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_ALU.RND[32]``
     - 06_027 06_147
   * - ``RND[33]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_ALU.RND[33]``
     - 07_022 07_142
   * - ``RND[34]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_ALU.RND[34]``
     - 06_018 06_138
   * - ``RND[35]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_ALU.RND[35]``
     - 06_020 06_140
   * - ``RND[36]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_ALU.RND[36]``
     - 07_036 07_156
   * - ``RND[37]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_ALU.RND[37]``
     - 07_017 07_137
   * - ``RND[38]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_ALU.RND[38]``
     - 07_021 07_141
   * - ``RND[39]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_ALU.RND[39]``
     - 07_013 07_133
   * - ``RND[3]``
     - ``0``
     - 3
     - 5
     - ``DSP48E2_X0Y0.DSP_ALU.RND[3]``
     - 01_069 02_075 03_072 … (+2)
   * - ``RND[40]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_ALU.RND[40]``
     - 07_011 07_131
   * - ``RND[41]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_ALU.RND[41]``
     - 06_009 06_129
   * - ``RND[42]``
     - ``0``
     - 3
     - 5
     - ``DSP48E2_X0Y0.DSP_ALU.RND[42]``
     - 01_069 02_075 03_072 … (+2)
   * - ``RND[43]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_ALU.RND[43]``
     - 06_003 06_123
   * - ``RND[44]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_ALU.RND[44]``
     - 07_007 07_127
   * - ``RND[45]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_ALU.RND[45]``
     - 06_015 06_135
   * - ``RND[46]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_ALU.RND[46]``
     - 07_026 07_146
   * - ``RND[47]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_ALU.RND[47]``
     - 06_022 06_142
   * - ``RND[4]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_ALU.RND[4]``
     - 04_060 04_180
   * - ``RND[5]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_ALU.RND[5]``
     - 05_064 05_184
   * - ``RND[6]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_ALU.RND[6]``
     - 04_075 04_195
   * - ``RND[7]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_ALU.RND[7]``
     - 04_066 04_186
   * - ``RND[8]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_ALU.RND[8]``
     - 04_067 04_187
   * - ``RND[9]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_ALU.RND[9]``
     - 04_057 04_177
   * - ``RSTALLCARRYIN_LEVEL``
     - ``1``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_ALU.RSTALLCARRYIN_LEVEL=1``
     - 04_098 04_218
   * - ``RSTALUMODE_LEVEL``
     - ``1``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_ALU.RSTALUMODE_LEVEL=1``
     - 07_027 07_147
   * - ``RSTCTRL_LEVEL``
     - ``1``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_ALU.RSTCTRL_LEVEL=1``
     - 05_053 05_173
   * - ``USE_SIMD``
     - ``FOUR12`` / ``TWO24``
     - 4
     - 6
     - ``DSP48E2_X0Y0.DSP_ALU.USE_SIMD=FOUR12``
     - 04_051 04_123 04_171 … (+3)
   * - ``USE_WIDEXOR``
     - ``TRUE``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_ALU.USE_WIDEXOR=TRUE``
     - 05_080 05_200
   * - ``XORSIMD``
     - ``XOR12``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_ALU.XORSIMD=XOR12``
     - 04_009 05_128
   * - ``cinsel0_GND``
     - ``TRUE``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_ALU.cinsel0_GND=TRUE``
     - 07_024 07_144
   * - ``cinsel0_VCC``
     - ``TRUE``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_ALU.cinsel0_VCC=TRUE``
     - 06_026 06_146
   * - ``cinsel1_GND``
     - ``TRUE``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_ALU.cinsel1_GND=TRUE``
     - 06_025 06_145
   * - ``cinsel1_VCC``
     - ``TRUE``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_ALU.cinsel1_VCC=TRUE``
     - 06_024 06_144
   * - ``cinsel2_GND``
     - ``TRUE``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_ALU.cinsel2_GND=TRUE``
     - 07_031 07_151
   * - ``cinsel2_VCC``
     - ``TRUE``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_ALU.cinsel2_VCC=TRUE``
     - 06_033 06_153

~~~~~~~~~~~~~~~~
``DSP_A_B_DATA``
~~~~~~~~~~~~~~~~

.. list-table::
   :header-rows: 1
   :widths: 26 16 7 6 26 19

   * - Feature
     - Values in DB
     - Names
     - Bits
     - FASM example
     - Bits (sample)
   * - ``ACASCREG``
     - ``0`` / ``2``
     - 4
     - 8
     - ``DSP48E2_X0Y0.DSP_A_B_DATA.ACASCREG=0``
     - 04_114 04_115 04_234 … (+5)
   * - ``AREG``
     - ``0`` / ``1`` / ``2``
     - 6
     - 10
     - ``DSP48E2_X0Y0.DSP_A_B_DATA.AREG=0``
     - 04_114 04_115 04_234 … (+7)
   * - ``A_INPUT``
     - ``CASCADE``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_A_B_DATA.A_INPUT=CASCADE``
     - 04_084 04_204
   * - ``BCASCREG``
     - ``0`` / ``2``
     - 4
     - 8
     - ``DSP48E2_X0Y0.DSP_A_B_DATA.BCASCREG=0``
     - 04_117 04_237 05_107 … (+5)
   * - ``BREG``
     - ``0`` / ``1`` / ``2``
     - 6
     - 10
     - ``DSP48E2_X0Y0.DSP_A_B_DATA.BREG=0``
     - 04_109 04_117 04_229 … (+7)
   * - ``B_INPUT``
     - ``CASCADE`` / ``DIRECT``
     - 3
     - 5
     - ``DSP48E2_X0Y0.DSP_A_B_DATA.B_INPUT=CASCADE``
     - 01_069 02_075 03_072 … (+2)

~~~~~~~~~~~~~~
``DSP_C_DATA``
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
   * - ``CREG``
     - ``0``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_C_DATA.CREG=0``
     - 04_089 04_209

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
     - ``A`` / ``AD``
     - 4
     - 6
     - ``DSP48E2_X0Y0.DSP_MULTIPLIER.AMULTSEL=A&DSP48E2_X0Y0.DSP_MULTIPLIER.BMULTSEL=B``
     - 04_083 04_203 05_089 … (+3)
   * - ``BMULTSEL``
     - ``AD``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_MULTIPLIER.BMULTSEL=AD``
     - 05_087 05_207
   * - ``USE_MULT``
     - ``NONE``
     - 2
     - 6
     - ``DSP48E2_X0Y0.DSP_MULTIPLIER.USE_MULT=NONE``
     - 04_083 04_203 05_078 … (+3)

~~~~~~~~~~~~~~
``DSP_M_DATA``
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
   * - ``MREG``
     - ``0``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_M_DATA.MREG=0``
     - 05_086 05_206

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
   * - ``AUTORESET_PATDET``
     - ``RESET_MATCH`` / ``RESET_NOT_MATCH``
     - 4
     - 4
     - ``DSP48E2_X0Y0.DSP_OUTPUT.AUTORESET_PATDET=RESET_MATCH``
     - 04_127 05_007 05_035 … (+1)
   * - ``AUTORESET_PRIORITY``
     - ``CEP``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.AUTORESET_PRIORITY=CEP``
     - 05_044 05_164
   * - ``MASK[0]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.MASK[0]``
     - 05_071 05_191
   * - ``MASK[10]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.MASK[10]``
     - 05_059 05_179
   * - ``MASK[11]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.MASK[11]``
     - 05_058 05_178
   * - ``MASK[12]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.MASK[12]``
     - 04_056 04_176
   * - ``MASK[13]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.MASK[13]``
     - 05_062 05_182
   * - ``MASK[14]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.MASK[14]``
     - 04_059 04_179
   * - ``MASK[15]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.MASK[15]``
     - 04_063 04_183
   * - ``MASK[16]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.MASK[16]``
     - 05_041 05_161
   * - ``MASK[17]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.MASK[17]``
     - 05_047 05_167
   * - ``MASK[18]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.MASK[18]``
     - 04_043 04_163
   * - ``MASK[19]``
     - —
     - 2
     - 5
     - ``DSP48E2_X0Y0.DSP_OUTPUT.MASK[19]``
     - 01_069 02_075 03_072 … (+2)
   * - ``MASK[1]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.MASK[1]``
     - 04_076 04_196
   * - ``MASK[20]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.MASK[20]``
     - 04_032 04_152
   * - ``MASK[21]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.MASK[21]``
     - 04_029 04_149
   * - ``MASK[22]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.MASK[22]``
     - 04_031 04_151
   * - ``MASK[23]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.MASK[23]``
     - 04_026 04_146
   * - ``MASK[24]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.MASK[24]``
     - 04_039 04_159
   * - ``MASK[25]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.MASK[25]``
     - 04_027 04_147
   * - ``MASK[26]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.MASK[26]``
     - 04_022 05_141
   * - ``MASK[27]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.MASK[27]``
     - 04_001 05_120
   * - ``MASK[28]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.MASK[28]``
     - 04_133 05_013
   * - ``MASK[29]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.MASK[29]``
     - 04_128 05_008
   * - ``MASK[2]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.MASK[2]``
     - 05_077 05_197
   * - ``MASK[30]``
     - —
     - 2
     - 5
     - ``DSP48E2_X0Y0.DSP_OUTPUT.MASK[30]``
     - 01_069 02_075 03_072 … (+2)
   * - ``MASK[31]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.MASK[31]``
     - 05_025 05_145
   * - ``MASK[32]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.MASK[32]``
     - 04_136 05_016
   * - ``MASK[33]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.MASK[33]``
     - 05_028 05_148
   * - ``MASK[34]``
     - ``0``
     - 3
     - 5
     - ``DSP48E2_X0Y0.DSP_OUTPUT.MASK[34]``
     - 01_069 02_075 03_072 … (+2)
   * - ``MASK[35]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.MASK[35]``
     - 04_131 05_011
   * - ``MASK[36]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.MASK[36]``
     - 04_144 05_024
   * - ``MASK[37]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.MASK[37]``
     - 04_140 05_020
   * - ``MASK[38]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.MASK[38]``
     - 04_132 05_012
   * - ``MASK[39]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.MASK[39]``
     - 04_006 05_125
   * - ``MASK[3]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.MASK[3]``
     - 05_081 05_201
   * - ``MASK[40]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.MASK[40]``
     - 07_034 07_154
   * - ``MASK[41]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.MASK[41]``
     - 04_011 05_130
   * - ``MASK[42]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.MASK[42]``
     - 04_121 05_001
   * - ``MASK[43]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.MASK[43]``
     - 04_124 05_004
   * - ``MASK[44]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.MASK[44]``
     - 06_023 06_143
   * - ``MASK[45]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.MASK[45]``
     - 04_002 05_121
   * - ``MASK[46]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.MASK[46]``
     - 06_040 06_160
   * - ``MASK[47]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.MASK[47]``
     - 06_038 06_158
   * - ``MASK[4]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.MASK[4]``
     - 05_082 05_202
   * - ``MASK[5]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.MASK[5]``
     - 04_054 04_174
   * - ``MASK[6]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.MASK[6]``
     - 05_068 05_188
   * - ``MASK[7]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.MASK[7]``
     - 04_077 04_197
   * - ``MASK[8]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.MASK[8]``
     - 05_066 05_186
   * - ``MASK[9]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.MASK[9]``
     - 05_055 05_175
   * - ``PATTERN[0]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[0]``
     - 05_075 05_195
   * - ``PATTERN[10]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[10]``
     - 05_074 05_194
   * - ``PATTERN[11]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[11]``
     - 04_061 04_181
   * - ``PATTERN[12]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[12]``
     - 05_061 05_181
   * - ``PATTERN[13]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[13]``
     - 04_045 04_165
   * - ``PATTERN[14]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[14]``
     - 05_060 05_180
   * - ``PATTERN[15]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[15]``
     - 05_057 05_177
   * - ``PATTERN[16]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[16]``
     - 05_045 05_165
   * - ``PATTERN[17]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[17]``
     - 05_040 05_160
   * - ``PATTERN[18]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[18]``
     - 04_044 04_164
   * - ``PATTERN[19]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[19]``
     - 05_037 05_157
   * - ``PATTERN[1]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[1]``
     - 05_067 05_187
   * - ``PATTERN[20]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[20]``
     - 04_037 04_157
   * - ``PATTERN[21]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[21]``
     - 04_035 04_155
   * - ``PATTERN[22]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[22]``
     - 05_034 05_154
   * - ``PATTERN[23]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[23]``
     - 04_142 05_022
   * - ``PATTERN[24]``
     - —
     - 2
     - 5
     - ``DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[24]``
     - 01_069 02_075 03_072 … (+2)
   * - ``PATTERN[25]``
     - —
     - 2
     - 5
     - ``DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[25]``
     - 01_069 02_075 03_072 … (+2)
   * - ``PATTERN[26]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[26]``
     - 04_014 05_133
   * - ``PATTERN[27]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[27]``
     - 04_137 05_017
   * - ``PATTERN[28]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[28]``
     - 04_003 05_122
   * - ``PATTERN[29]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[29]``
     - 04_005 05_124
   * - ``PATTERN[2]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[2]``
     - 05_056 05_176
   * - ``PATTERN[30]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[30]``
     - 04_030 04_150
   * - ``PATTERN[31]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[31]``
     - 04_008 05_127
   * - ``PATTERN[32]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[32]``
     - 04_021 05_140
   * - ``PATTERN[33]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[33]``
     - 04_143 05_023
   * - ``PATTERN[34]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[34]``
     - 04_004 05_123
   * - ``PATTERN[35]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[35]``
     - 04_130 05_010
   * - ``PATTERN[36]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[36]``
     - 04_023 05_142
   * - ``PATTERN[37]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[37]``
     - 04_034 04_154
   * - ``PATTERN[38]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[38]``
     - 04_018 05_137
   * - ``PATTERN[39]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[39]``
     - 04_129 05_009
   * - ``PATTERN[3]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[3]``
     - 04_079 04_199
   * - ``PATTERN[40]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[40]``
     - 06_032 06_152
   * - ``PATTERN[41]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[41]``
     - 04_126 05_006
   * - ``PATTERN[42]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[42]``
     - 06_039 06_159
   * - ``PATTERN[43]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[43]``
     - 07_039 07_159
   * - ``PATTERN[44]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[44]``
     - 07_028 07_148
   * - ``PATTERN[45]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[45]``
     - 06_035 06_155
   * - ``PATTERN[46]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[46]``
     - 07_029 07_149
   * - ``PATTERN[47]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[47]``
     - 07_023 07_143
   * - ``PATTERN[4]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[4]``
     - 05_076 05_196
   * - ``PATTERN[5]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[5]``
     - 05_073 05_193
   * - ``PATTERN[6]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[6]``
     - 05_052 05_172
   * - ``PATTERN[7]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[7]``
     - 05_048 05_168
   * - ``PATTERN[8]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[8]``
     - 04_073 04_193
   * - ``PATTERN[9]``
     - —
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[9]``
     - 04_071 04_191
   * - ``PREG``
     - ``0``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.PREG=0``
     - 05_094 05_214
   * - ``SEL_MASK``
     - ``C`` / ``ROUNDING_MODE2``
     - 4
     - 4
     - ``DSP48E2_X0Y0.DSP_OUTPUT.SEL_MASK=C&DSP48E2_X0Y0.DSP_OUTPUT.USE_PATTERN_DETECT=PATDET``
     - 06_036 06_037 06_156 … (+1)
   * - ``SEL_PATTERN``
     - ``C``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_OUTPUT.SEL_PATTERN=C``
     - 05_083 05_203
   * - ``USE_PATTERN_DETECT``
     - ``NO_PATDET`` / ``PATDET``
     - 3
     - 99
     - ``DSP48E2_X0Y0.DSP_OUTPUT.USE_PATTERN_DETECT=NO_PATDET``
     - 01_069 02_075 03_072 … (+96)

~~~~~~~~~~~~~~~~~~~
``DSP_PREADD_DATA``
~~~~~~~~~~~~~~~~~~~

.. list-table::
   :header-rows: 1
   :widths: 26 16 7 6 26 19

   * - Feature
     - Values in DB
     - Names
     - Bits
     - FASM example
     - Bits (sample)
   * - ``ADREG``
     - ``0``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_PREADD_DATA.ADREG=0``
     - 05_115 05_235
   * - ``AMULTSEL``
     - ``AD``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_PREADD_DATA.AMULTSEL=AD``
     - 05_089 05_209
   * - ``BMULTSEL``
     - ``AD``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_PREADD_DATA.BMULTSEL=AD``
     - 05_087 05_207
   * - ``DREG``
     - ``0``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_PREADD_DATA.DREG=0``
     - 04_083 04_203
   * - ``INMODEREG``
     - ``0``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_PREADD_DATA.INMODEREG=0``
     - 04_099 04_219
   * - ``PREADDINSEL``
     - ``B``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_PREADD_DATA.PREADDINSEL=B``
     - 04_086 04_206
   * - ``USE_MULT``
     - ``NONE``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_PREADD_DATA.USE_MULT=NONE``
     - 05_078 05_198
   * - ``din0_GND``
     - ``TRUE``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_PREADD_DATA.din0_GND=TRUE``
     - 05_029 05_149
   * - ``din0_VCC``
     - ``TRUE``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_PREADD_DATA.din0_VCC=TRUE``
     - 05_033 05_153
   * - ``din10_GND``
     - ``TRUE``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_PREADD_DATA.din10_GND=TRUE``
     - 04_068 04_188
   * - ``din10_VCC``
     - ``TRUE``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_PREADD_DATA.din10_VCC=TRUE``
     - 05_069 05_189
   * - ``din11_GND``
     - ``TRUE``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_PREADD_DATA.din11_GND=TRUE``
     - 04_050 04_170
   * - ``din11_VCC``
     - ``TRUE``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_PREADD_DATA.din11_VCC=TRUE``
     - 04_052 04_172
   * - ``din12_GND``
     - ``TRUE``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_PREADD_DATA.din12_GND=TRUE``
     - 04_048 04_168
   * - ``din12_VCC``
     - ``TRUE``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_PREADD_DATA.din12_VCC=TRUE``
     - 04_047 04_167
   * - ``din13_GND``
     - ``TRUE``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_PREADD_DATA.din13_GND=TRUE``
     - 04_062 04_182
   * - ``din14_GND``
     - ``TRUE``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_PREADD_DATA.din14_GND=TRUE``
     - 04_088 04_208
   * - ``din14_VCC``
     - ``TRUE``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_PREADD_DATA.din14_VCC=TRUE``
     - 05_088 05_208
   * - ``din15_GND``
     - ``TRUE``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_PREADD_DATA.din15_GND=TRUE``
     - 05_090 05_210
   * - ``din15_VCC``
     - ``TRUE``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_PREADD_DATA.din15_VCC=TRUE``
     - 05_095 05_215
   * - ``din16_GND``
     - ``TRUE``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_PREADD_DATA.din16_GND=TRUE``
     - 05_085 05_205
   * - ``din16_VCC``
     - ``TRUE``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_PREADD_DATA.din16_VCC=TRUE``
     - 04_085 04_205
   * - ``din17_GND``
     - ``TRUE``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_PREADD_DATA.din17_GND=TRUE``
     - 05_091 05_211
   * - ``din17_VCC``
     - ``TRUE``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_PREADD_DATA.din17_VCC=TRUE``
     - 04_094 04_214
   * - ``din18_GND``
     - ``TRUE``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_PREADD_DATA.din18_GND=TRUE``
     - 04_092 04_212
   * - ``din18_VCC``
     - ``TRUE``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_PREADD_DATA.din18_VCC=TRUE``
     - 05_097 05_217
   * - ``din19_GND``
     - ``TRUE``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_PREADD_DATA.din19_GND=TRUE``
     - 05_092 05_212
   * - ``din19_VCC``
     - ``TRUE``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_PREADD_DATA.din19_VCC=TRUE``
     - 04_093 04_213
   * - ``din1_GND``
     - ``TRUE``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_PREADD_DATA.din1_GND=TRUE``
     - 05_054 05_174
   * - ``din1_VCC``
     - ``TRUE``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_PREADD_DATA.din1_VCC=TRUE``
     - 04_042 04_162
   * - ``din20_GND``
     - ``TRUE``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_PREADD_DATA.din20_GND=TRUE``
     - 04_097 04_217
   * - ``din20_VCC``
     - ``TRUE``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_PREADD_DATA.din20_VCC=TRUE``
     - 05_096 05_216
   * - ``din21_GND``
     - ``TRUE``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_PREADD_DATA.din21_GND=TRUE``
     - 04_111 04_231
   * - ``din21_VCC``
     - ``TRUE``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_PREADD_DATA.din21_VCC=TRUE``
     - 04_110 04_230
   * - ``din22_GND``
     - ``TRUE``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_PREADD_DATA.din22_GND=TRUE``
     - 04_108 04_228
   * - ``din22_VCC``
     - ``TRUE``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_PREADD_DATA.din22_VCC=TRUE``
     - 05_111 05_231
   * - ``din23_GND``
     - ``TRUE``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_PREADD_DATA.din23_GND=TRUE``
     - 04_113 04_233
   * - ``din24_GND``
     - ``TRUE``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_PREADD_DATA.din24_GND=TRUE``
     - 04_116 04_236
   * - ``din24_VCC``
     - ``TRUE``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_PREADD_DATA.din24_VCC=TRUE``
     - 05_112 05_232
   * - ``din25_GND``
     - ``TRUE``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_PREADD_DATA.din25_GND=TRUE``
     - 04_118 04_238
   * - ``din25_VCC``
     - ``TRUE``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_PREADD_DATA.din25_VCC=TRUE``
     - 05_113 05_233
   * - ``din26_GND``
     - ``TRUE``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_PREADD_DATA.din26_GND=TRUE``
     - 04_119 04_239
   * - ``din26_VCC``
     - ``TRUE``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_PREADD_DATA.din26_VCC=TRUE``
     - 05_118 05_238
   * - ``din2_GND``
     - ``TRUE``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_PREADD_DATA.din2_GND=TRUE``
     - 05_051 05_171
   * - ``din2_VCC``
     - ``TRUE``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_PREADD_DATA.din2_VCC=TRUE``
     - 05_039 05_159
   * - ``din3_GND``
     - ``TRUE``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_PREADD_DATA.din3_GND=TRUE``
     - 04_055 04_175
   * - ``din4_GND``
     - ``TRUE``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_PREADD_DATA.din4_GND=TRUE``
     - 04_028 04_148
   * - ``din4_VCC``
     - ``TRUE``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_PREADD_DATA.din4_VCC=TRUE``
     - 05_027 05_147
   * - ``din5_GND``
     - ``TRUE``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_PREADD_DATA.din5_GND=TRUE``
     - 04_036 04_156
   * - ``din5_VCC``
     - ``TRUE``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_PREADD_DATA.din5_VCC=TRUE``
     - 04_038 04_158
   * - ``din6_GND``
     - ``TRUE``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_PREADD_DATA.din6_GND=TRUE``
     - 05_079 05_199
   * - ``din6_VCC``
     - ``TRUE``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_PREADD_DATA.din6_VCC=TRUE``
     - 04_074 04_194
   * - ``din7_GND``
     - ``TRUE``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_PREADD_DATA.din7_GND=TRUE``
     - 05_050 05_170
   * - ``din7_VCC``
     - ``TRUE``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_PREADD_DATA.din7_VCC=TRUE``
     - 04_049 04_169
   * - ``din8_GND``
     - ``TRUE``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_PREADD_DATA.din8_GND=TRUE``
     - 05_072 05_192
   * - ``din8_VCC``
     - ``TRUE``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_PREADD_DATA.din8_VCC=TRUE``
     - 04_072 04_192
   * - ``din9_GND``
     - ``TRUE``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_PREADD_DATA.din9_GND=TRUE``
     - 04_053 04_173
   * - ``din9_VCC``
     - ``TRUE``
     - 2
     - 2
     - ``DSP48E2_X0Y0.DSP_PREADD_DATA.din9_VCC=TRUE``
     - 04_081 04_201

------------------------------------------------------------------
Site-level pin families (Layer B: clock, reset, carry-in polarity)
------------------------------------------------------------------

~~~~~~~~~~~
``CARRYIN``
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
   * - ``CARRYIN_LEVEL``
     - ``1``
     - 2
     - 2
     - ``DSP48E2_X0Y0.CARRYIN.CARRYIN_LEVEL=1``
     - 04_087 04_207
   * - ``IS_CARRYIN_INVERTED[0]``
     - ``0``
     - 2
     - 2
     - ``DSP48E2_X0Y0.CARRYIN.IS_CARRYIN_INVERTED[0]=0``
     - 04_087 04_207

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
     - 2
     - 2
     - ``DSP48E2_X0Y0.CLK.IS_CLK_INVERTED[0]=0``
     - 04_040 04_160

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
     - 2
     - 2
     - ``DSP48E2_X0Y0.RSTA.IS_RSTA_INVERTED[0]=0``
     - 04_090 04_210
   * - ``RSTA_LEVEL``
     - ``1``
     - 2
     - 2
     - ``DSP48E2_X0Y0.RSTA.RSTA_LEVEL=1``
     - 04_090 04_210

~~~~~~~~~~~~~~~~~
``RSTALLCARRYIN``
~~~~~~~~~~~~~~~~~

.. list-table::
   :header-rows: 1
   :widths: 26 16 7 6 26 19

   * - Feature
     - Values in DB
     - Names
     - Bits
     - FASM example
     - Bits (sample)
   * - ``IS_RSTALLCARRYIN_INVERTED[0]``
     - ``0``
     - 2
     - 2
     - ``DSP48E2_X0Y0.RSTALLCARRYIN.IS_RSTALLCARRYIN_INVERTED[0]=0``
     - 04_098 04_218
   * - ``RSTALLCARRYIN_LEVEL``
     - ``1``
     - 2
     - 2
     - ``DSP48E2_X0Y0.RSTALLCARRYIN.RSTALLCARRYIN_LEVEL=1``
     - 04_098 04_218

~~~~~~~~~~~~~~
``RSTALUMODE``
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
   * - ``IS_RSTALUMODE_INVERTED[0]``
     - ``0``
     - 2
     - 2
     - ``DSP48E2_X0Y0.RSTALUMODE.IS_RSTALUMODE_INVERTED[0]=0``
     - 07_027 07_147
   * - ``RSTALUMODE_LEVEL``
     - ``1``
     - 2
     - 2
     - ``DSP48E2_X0Y0.RSTALUMODE.RSTALUMODE_LEVEL=1``
     - 07_027 07_147

~~~~~~~~
``RSTB``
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
   * - ``IS_RSTB_INVERTED[0]``
     - ``0``
     - 2
     - 2
     - ``DSP48E2_X0Y0.RSTB.IS_RSTB_INVERTED[0]=0``
     - 05_026 05_146
   * - ``RSTB_LEVEL``
     - ``1``
     - 2
     - 2
     - ``DSP48E2_X0Y0.RSTB.RSTB_LEVEL=1``
     - 05_026 05_146

~~~~~~~~
``RSTC``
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
   * - ``IS_RSTC_INVERTED[0]``
     - ``0``
     - 2
     - 2
     - ``DSP48E2_X0Y0.RSTC.IS_RSTC_INVERTED[0]=0``
     - 05_109 05_229
   * - ``RSTC_LEVEL``
     - ``1``
     - 2
     - 2
     - ``DSP48E2_X0Y0.RSTC.RSTC_LEVEL=1``
     - 05_109 05_229

~~~~~~~~~~~
``RSTCTRL``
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
   * - ``IS_RSTCTRL_INVERTED[0]``
     - ``0``
     - 2
     - 2
     - ``DSP48E2_X0Y0.RSTCTRL.IS_RSTCTRL_INVERTED[0]=0``
     - 05_053 05_173
   * - ``RSTCTRL_LEVEL``
     - ``1``
     - 2
     - 3
     - ``DSP48E2_X0Y0.RSTCTRL.RSTCTRL_LEVEL=1``
     - 04_083 05_053 05_173

~~~~~~~~
``RSTD``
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
   * - ``IS_RSTD_INVERTED[0]``
     - ``0``
     - 2
     - 2
     - ``DSP48E2_X0Y0.RSTD.IS_RSTD_INVERTED[0]=0``
     - 05_105 05_225
   * - ``RSTD_LEVEL``
     - ``1``
     - 2
     - 2
     - ``DSP48E2_X0Y0.RSTD.RSTD_LEVEL=1``
     - 05_105 05_225

~~~~~~~~~~~~~
``RSTINMODE``
~~~~~~~~~~~~~

.. list-table::
   :header-rows: 1
   :widths: 26 16 7 6 26 19

   * - Feature
     - Values in DB
     - Names
     - Bits
     - FASM example
     - Bits (sample)
   * - ``IS_RSTINMODE_INVERTED[0]``
     - ``0``
     - 2
     - 2
     - ``DSP48E2_X0Y0.RSTINMODE.IS_RSTINMODE_INVERTED[0]=0``
     - 05_098 05_218
   * - ``RSTINMODE_LEVEL``
     - ``1``
     - 2
     - 2
     - ``DSP48E2_X0Y0.RSTINMODE.RSTINMODE_LEVEL=1``
     - 05_098 05_218

~~~~~~~~
``RSTM``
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
   * - ``IS_RSTM_INVERTED[0]``
     - ``0``
     - 2
     - 2
     - ``DSP48E2_X0Y0.RSTM.IS_RSTM_INVERTED[0]=0``
     - 04_025 04_145
   * - ``RSTM_LEVEL``
     - ``1``
     - 2
     - 2
     - ``DSP48E2_X0Y0.RSTM.RSTM_LEVEL=1``
     - 04_025 04_145

~~~~~~~~
``RSTP``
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
   * - ``IS_RSTP_INVERTED[0]``
     - ``0``
     - 2
     - 2
     - ``DSP48E2_X0Y0.RSTP.IS_RSTP_INVERTED[0]=0``
     - 04_080 04_200
   * - ``RSTP_LEVEL``
     - ``1``
     - 2
     - 2
     - ``DSP48E2_X0Y0.RSTP.RSTP_LEVEL=1``
     - 04_080 04_200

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
   * - ``CARRYIN``
     - ``CARRYIN_LEVEL``
     - ``0/1``
   * - ``CARRYIN``
     - ``IS_CARRYIN_INVERTED``
     - ``0/1``
   * - ``CLK``
     - ``IS_CLK_INVERTED``
     - ``0/1``
   * - ``DSP_ALU``
     - ``ALUMODEREG``
     - ``0/1``
   * - ``DSP_ALU``
     - ``CARRYINREG``
     - ``0/1``
   * - ``DSP_ALU``
     - ``CARRYINSELREG``
     - ``0/1``
   * - ``DSP_ALU``
     - ``IS_ALUMODE_INVERTED``
     - ``4-bit vector``
   * - ``DSP_ALU``
     - ``IS_CLK_INVERTED``
     - ``0/1``
   * - ``DSP_ALU``
     - ``IS_INMODE_INVERTED``
     - ``5-bit vector``
   * - ``DSP_ALU``
     - ``IS_OPMODE_INVERTED``
     - ``9-bit vector``
   * - ``DSP_ALU``
     - ``MREG``
     - ``0/1``
   * - ``DSP_ALU``
     - ``OPMODEREG``
     - ``0/1``
   * - ``DSP_ALU``
     - ``RND``
     - ``48-bit data (per-bit)``
   * - ``DSP_ALU``
     - ``USE_SIMD``
     - ``ONE48/TWO24/FOUR12``
   * - ``DSP_ALU``
     - ``USE_WIDEXOR``
     - ``TRUE/FALSE``
   * - ``DSP_ALU``
     - ``XORSIMD``
     - ``XOR24_48_96/XOR12``
   * - ``DSP_ALU``
     - ``cinsel0_GND``
     - ``TRUE/FALSE``
   * - ``DSP_ALU``
     - ``cinsel0_VCC``
     - ``TRUE/FALSE``
   * - ``DSP_ALU``
     - ``cinsel1_GND``
     - ``TRUE/FALSE``
   * - ``DSP_ALU``
     - ``cinsel1_VCC``
     - ``TRUE/FALSE``
   * - ``DSP_ALU``
     - ``cinsel2_GND``
     - ``TRUE/FALSE``
   * - ``DSP_ALU``
     - ``cinsel2_VCC``
     - ``TRUE/FALSE``
   * - ``DSP_A_B_DATA``
     - ``ACASCREG``
     - ``0/1/2``
   * - ``DSP_A_B_DATA``
     - ``AREG``
     - ``0/1/2``
   * - ``DSP_A_B_DATA``
     - ``A_INPUT``
     - ``DIRECT/CASCADE``
   * - ``DSP_A_B_DATA``
     - ``BCASCREG``
     - ``0/1/2``
   * - ``DSP_A_B_DATA``
     - ``BREG``
     - ``0/1/2``
   * - ``DSP_A_B_DATA``
     - ``B_INPUT``
     - ``DIRECT/CASCADE``
   * - ``DSP_C_DATA``
     - ``CREG``
     - ``0/1``
   * - ``DSP_MULTIPLIER``
     - ``AMULTSEL``
     - ``A/AD``
   * - ``DSP_MULTIPLIER``
     - ``BMULTSEL``
     - ``B/AD``
   * - ``DSP_MULTIPLIER``
     - ``USE_MULT``
     - ``MULTIPLY/DYNAMIC/NONE``
   * - ``DSP_M_DATA``
     - ``EN_SCAN``
     - ``NO_SCAN``
   * - ``DSP_M_DATA``
     - ``MREG``
     - ``0/1``
   * - ``DSP_OUTPUT``
     - ``AUTORESET_PATDET``
     - ``NO_RESET/RESET_MATCH/RESET_NOT_MATCH``
   * - ``DSP_OUTPUT``
     - ``AUTORESET_PRIORITY``
     - ``RESET/CEP``
   * - ``DSP_OUTPUT``
     - ``MASK``
     - ``48-bit data (per-bit)``
   * - ``DSP_OUTPUT``
     - ``PATTERN``
     - ``48-bit data (per-bit)``
   * - ``DSP_OUTPUT``
     - ``PREG``
     - ``0/1``
   * - ``DSP_OUTPUT``
     - ``SEL_MASK``
     - ``MASK/C/ROUNDING_MODE1/ROUNDING_MODE2``
   * - ``DSP_OUTPUT``
     - ``SEL_PATTERN``
     - ``PATTERN/C``
   * - ``DSP_OUTPUT``
     - ``USE_PATTERN_DETECT``
     - ``NO_PATDET/PATDET``
   * - ``DSP_PREADD_DATA``
     - ``ADREG``
     - ``0/1``
   * - ``DSP_PREADD_DATA``
     - ``AMULTSEL``
     - ``A/AD``
   * - ``DSP_PREADD_DATA``
     - ``BMULTSEL``
     - ``B/AD``
   * - ``DSP_PREADD_DATA``
     - ``DREG``
     - ``0/1``
   * - ``DSP_PREADD_DATA``
     - ``INMODEREG``
     - ``0/1``
   * - ``DSP_PREADD_DATA``
     - ``PREADDINSEL``
     - ``A/B``
   * - ``DSP_PREADD_DATA``
     - ``USE_MULT``
     - ``MULTIPLY/DYNAMIC/NONE``
   * - ``DSP_PREADD_DATA``
     - ``din0_GND``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA``
     - ``din0_VCC``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA``
     - ``din10_GND``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA``
     - ``din10_VCC``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA``
     - ``din11_GND``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA``
     - ``din11_VCC``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA``
     - ``din12_GND``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA``
     - ``din12_VCC``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA``
     - ``din13_GND``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA``
     - ``din13_VCC``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA``
     - ``din14_GND``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA``
     - ``din14_VCC``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA``
     - ``din15_GND``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA``
     - ``din15_VCC``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA``
     - ``din16_GND``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA``
     - ``din16_VCC``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA``
     - ``din17_GND``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA``
     - ``din17_VCC``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA``
     - ``din18_GND``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA``
     - ``din18_VCC``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA``
     - ``din19_GND``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA``
     - ``din19_VCC``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA``
     - ``din1_GND``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA``
     - ``din1_VCC``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA``
     - ``din20_GND``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA``
     - ``din20_VCC``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA``
     - ``din21_GND``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA``
     - ``din21_VCC``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA``
     - ``din22_GND``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA``
     - ``din22_VCC``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA``
     - ``din23_GND``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA``
     - ``din23_VCC``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA``
     - ``din24_GND``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA``
     - ``din24_VCC``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA``
     - ``din25_GND``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA``
     - ``din25_VCC``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA``
     - ``din26_GND``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA``
     - ``din26_VCC``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA``
     - ``din2_GND``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA``
     - ``din2_VCC``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA``
     - ``din3_GND``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA``
     - ``din3_VCC``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA``
     - ``din4_GND``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA``
     - ``din4_VCC``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA``
     - ``din5_GND``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA``
     - ``din5_VCC``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA``
     - ``din6_GND``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA``
     - ``din6_VCC``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA``
     - ``din7_GND``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA``
     - ``din7_VCC``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA``
     - ``din8_GND``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA``
     - ``din8_VCC``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA``
     - ``din9_GND``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA``
     - ``din9_VCC``
     - ``TRUE/FALSE``
   * - ``RSTA``
     - ``IS_RSTA_INVERTED``
     - ``0/1``
   * - ``RSTA``
     - ``RSTA_LEVEL``
     - ``0/1``
   * - ``RSTALLCARRYIN``
     - ``IS_RSTALLCARRYIN_INVERTED``
     - ``0/1``
   * - ``RSTALLCARRYIN``
     - ``RSTALLCARRYIN_LEVEL``
     - ``0/1``
   * - ``RSTALUMODE``
     - ``IS_RSTALUMODE_INVERTED``
     - ``0/1``
   * - ``RSTALUMODE``
     - ``RSTALUMODE_LEVEL``
     - ``0/1``
   * - ``RSTB``
     - ``IS_RSTB_INVERTED``
     - ``0/1``
   * - ``RSTB``
     - ``RSTB_LEVEL``
     - ``0/1``
   * - ``RSTC``
     - ``IS_RSTC_INVERTED``
     - ``0/1``
   * - ``RSTC``
     - ``RSTC_LEVEL``
     - ``0/1``
   * - ``RSTCTRL``
     - ``IS_RSTCTRL_INVERTED``
     - ``0/1``
   * - ``RSTCTRL``
     - ``RSTCTRL_LEVEL``
     - ``0/1``
   * - ``RSTD``
     - ``IS_RSTD_INVERTED``
     - ``0/1``
   * - ``RSTD``
     - ``RSTD_LEVEL``
     - ``0/1``
   * - ``RSTINMODE``
     - ``IS_RSTINMODE_INVERTED``
     - ``0/1``
   * - ``RSTINMODE``
     - ``RSTINMODE_LEVEL``
     - ``0/1``
   * - ``RSTM``
     - ``IS_RSTM_INVERTED``
     - ``0/1``
   * - ``RSTM``
     - ``RSTM_LEVEL``
     - ``0/1``
   * - ``RSTP``
     - ``IS_RSTP_INVERTED``
     - ``0/1``
   * - ``RSTP``
     - ``RSTP_LEVEL``
     - ``0/1``

==================================
Low-model option surface (Stage 2)
==================================

Generated from ``param2feature.LOW_OPTIONS`` — the complete option surface of ``models/dsp48e2/dsp48e2_low.v``: every family/feature spelling above minus the 5 dual-family aliases (``OPTION_ALIASES``), 118 options against 123 spellings.  Option names are the canonical raw form ``<FAMILY>_<FEATURE>`` via ``option_name()``.

.. list-table::
   :header-rows: 1
   :widths: 34 22 26 18

   * - Option
     - DB family
     - Feature
     - Value domain
   * - ``CARRYIN_CARRYIN_LEVEL``
     - ``CARRYIN``
     - ``CARRYIN_LEVEL``
     - ``0/1``
   * - ``CARRYIN_IS_CARRYIN_INVERTED``
     - ``CARRYIN``
     - ``IS_CARRYIN_INVERTED``
     - ``0/1``
   * - ``CLK_IS_CLK_INVERTED``
     - ``CLK``
     - ``IS_CLK_INVERTED``
     - ``0/1``
   * - ``DSP_ALU_ALUMODEREG``
     - ``DSP_ALU``
     - ``ALUMODEREG``
     - ``0/1``
   * - ``DSP_ALU_CARRYINREG``
     - ``DSP_ALU``
     - ``CARRYINREG``
     - ``0/1``
   * - ``DSP_ALU_CARRYINSELREG``
     - ``DSP_ALU``
     - ``CARRYINSELREG``
     - ``0/1``
   * - ``DSP_ALU_IS_ALUMODE_INVERTED``
     - ``DSP_ALU``
     - ``IS_ALUMODE_INVERTED``
     - ``4-bit vector``
   * - ``DSP_ALU_IS_INMODE_INVERTED``
     - ``DSP_ALU``
     - ``IS_INMODE_INVERTED``
     - ``5-bit vector``
   * - ``DSP_ALU_IS_OPMODE_INVERTED``
     - ``DSP_ALU``
     - ``IS_OPMODE_INVERTED``
     - ``9-bit vector``
   * - ``DSP_ALU_MREG``
     - ``DSP_ALU``
     - ``MREG``
     - ``0/1``
   * - ``DSP_ALU_OPMODEREG``
     - ``DSP_ALU``
     - ``OPMODEREG``
     - ``0/1``
   * - ``DSP_ALU_RND``
     - ``DSP_ALU``
     - ``RND``
     - ``48-bit data (per-bit)``
   * - ``DSP_ALU_USE_SIMD``
     - ``DSP_ALU``
     - ``USE_SIMD``
     - ``ONE48/TWO24/FOUR12``
   * - ``DSP_ALU_USE_WIDEXOR``
     - ``DSP_ALU``
     - ``USE_WIDEXOR``
     - ``TRUE/FALSE``
   * - ``DSP_ALU_XORSIMD``
     - ``DSP_ALU``
     - ``XORSIMD``
     - ``XOR24_48_96/XOR12``
   * - ``DSP_ALU_cinsel0_GND``
     - ``DSP_ALU``
     - ``cinsel0_GND``
     - ``TRUE/FALSE``
   * - ``DSP_ALU_cinsel0_VCC``
     - ``DSP_ALU``
     - ``cinsel0_VCC``
     - ``TRUE/FALSE``
   * - ``DSP_ALU_cinsel1_GND``
     - ``DSP_ALU``
     - ``cinsel1_GND``
     - ``TRUE/FALSE``
   * - ``DSP_ALU_cinsel1_VCC``
     - ``DSP_ALU``
     - ``cinsel1_VCC``
     - ``TRUE/FALSE``
   * - ``DSP_ALU_cinsel2_GND``
     - ``DSP_ALU``
     - ``cinsel2_GND``
     - ``TRUE/FALSE``
   * - ``DSP_ALU_cinsel2_VCC``
     - ``DSP_ALU``
     - ``cinsel2_VCC``
     - ``TRUE/FALSE``
   * - ``DSP_A_B_DATA_ACASCREG``
     - ``DSP_A_B_DATA``
     - ``ACASCREG``
     - ``0/1/2``
   * - ``DSP_A_B_DATA_AREG``
     - ``DSP_A_B_DATA``
     - ``AREG``
     - ``0/1/2``
   * - ``DSP_A_B_DATA_A_INPUT``
     - ``DSP_A_B_DATA``
     - ``A_INPUT``
     - ``DIRECT/CASCADE``
   * - ``DSP_A_B_DATA_BCASCREG``
     - ``DSP_A_B_DATA``
     - ``BCASCREG``
     - ``0/1/2``
   * - ``DSP_A_B_DATA_BREG``
     - ``DSP_A_B_DATA``
     - ``BREG``
     - ``0/1/2``
   * - ``DSP_A_B_DATA_B_INPUT``
     - ``DSP_A_B_DATA``
     - ``B_INPUT``
     - ``DIRECT/CASCADE``
   * - ``DSP_C_DATA_CREG``
     - ``DSP_C_DATA``
     - ``CREG``
     - ``0/1``
   * - ``DSP_MULTIPLIER_AMULTSEL``
     - ``DSP_MULTIPLIER``
     - ``AMULTSEL``
     - ``A/AD``
   * - ``DSP_MULTIPLIER_BMULTSEL``
     - ``DSP_MULTIPLIER``
     - ``BMULTSEL``
     - ``B/AD``
   * - ``DSP_MULTIPLIER_USE_MULT``
     - ``DSP_MULTIPLIER``
     - ``USE_MULT``
     - ``MULTIPLY/DYNAMIC/NONE``
   * - ``DSP_M_DATA_EN_SCAN``
     - ``DSP_M_DATA``
     - ``EN_SCAN``
     - ``NO_SCAN``
   * - ``DSP_OUTPUT_AUTORESET_PATDET``
     - ``DSP_OUTPUT``
     - ``AUTORESET_PATDET``
     - ``NO_RESET/RESET_MATCH/RESET_NOT_MATCH``
   * - ``DSP_OUTPUT_AUTORESET_PRIORITY``
     - ``DSP_OUTPUT``
     - ``AUTORESET_PRIORITY``
     - ``RESET/CEP``
   * - ``DSP_OUTPUT_MASK``
     - ``DSP_OUTPUT``
     - ``MASK``
     - ``48-bit data (per-bit)``
   * - ``DSP_OUTPUT_PATTERN``
     - ``DSP_OUTPUT``
     - ``PATTERN``
     - ``48-bit data (per-bit)``
   * - ``DSP_OUTPUT_PREG``
     - ``DSP_OUTPUT``
     - ``PREG``
     - ``0/1``
   * - ``DSP_OUTPUT_SEL_MASK``
     - ``DSP_OUTPUT``
     - ``SEL_MASK``
     - ``MASK/C/ROUNDING_MODE1/ROUNDING_MODE2``
   * - ``DSP_OUTPUT_SEL_PATTERN``
     - ``DSP_OUTPUT``
     - ``SEL_PATTERN``
     - ``PATTERN/C``
   * - ``DSP_OUTPUT_USE_PATTERN_DETECT``
     - ``DSP_OUTPUT``
     - ``USE_PATTERN_DETECT``
     - ``NO_PATDET/PATDET``
   * - ``DSP_PREADD_DATA_ADREG``
     - ``DSP_PREADD_DATA``
     - ``ADREG``
     - ``0/1``
   * - ``DSP_PREADD_DATA_DREG``
     - ``DSP_PREADD_DATA``
     - ``DREG``
     - ``0/1``
   * - ``DSP_PREADD_DATA_INMODEREG``
     - ``DSP_PREADD_DATA``
     - ``INMODEREG``
     - ``0/1``
   * - ``DSP_PREADD_DATA_PREADDINSEL``
     - ``DSP_PREADD_DATA``
     - ``PREADDINSEL``
     - ``A/B``
   * - ``DSP_PREADD_DATA_din0_GND``
     - ``DSP_PREADD_DATA``
     - ``din0_GND``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA_din0_VCC``
     - ``DSP_PREADD_DATA``
     - ``din0_VCC``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA_din10_GND``
     - ``DSP_PREADD_DATA``
     - ``din10_GND``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA_din10_VCC``
     - ``DSP_PREADD_DATA``
     - ``din10_VCC``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA_din11_GND``
     - ``DSP_PREADD_DATA``
     - ``din11_GND``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA_din11_VCC``
     - ``DSP_PREADD_DATA``
     - ``din11_VCC``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA_din12_GND``
     - ``DSP_PREADD_DATA``
     - ``din12_GND``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA_din12_VCC``
     - ``DSP_PREADD_DATA``
     - ``din12_VCC``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA_din13_GND``
     - ``DSP_PREADD_DATA``
     - ``din13_GND``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA_din13_VCC``
     - ``DSP_PREADD_DATA``
     - ``din13_VCC``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA_din14_GND``
     - ``DSP_PREADD_DATA``
     - ``din14_GND``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA_din14_VCC``
     - ``DSP_PREADD_DATA``
     - ``din14_VCC``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA_din15_GND``
     - ``DSP_PREADD_DATA``
     - ``din15_GND``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA_din15_VCC``
     - ``DSP_PREADD_DATA``
     - ``din15_VCC``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA_din16_GND``
     - ``DSP_PREADD_DATA``
     - ``din16_GND``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA_din16_VCC``
     - ``DSP_PREADD_DATA``
     - ``din16_VCC``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA_din17_GND``
     - ``DSP_PREADD_DATA``
     - ``din17_GND``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA_din17_VCC``
     - ``DSP_PREADD_DATA``
     - ``din17_VCC``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA_din18_GND``
     - ``DSP_PREADD_DATA``
     - ``din18_GND``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA_din18_VCC``
     - ``DSP_PREADD_DATA``
     - ``din18_VCC``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA_din19_GND``
     - ``DSP_PREADD_DATA``
     - ``din19_GND``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA_din19_VCC``
     - ``DSP_PREADD_DATA``
     - ``din19_VCC``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA_din1_GND``
     - ``DSP_PREADD_DATA``
     - ``din1_GND``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA_din1_VCC``
     - ``DSP_PREADD_DATA``
     - ``din1_VCC``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA_din20_GND``
     - ``DSP_PREADD_DATA``
     - ``din20_GND``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA_din20_VCC``
     - ``DSP_PREADD_DATA``
     - ``din20_VCC``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA_din21_GND``
     - ``DSP_PREADD_DATA``
     - ``din21_GND``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA_din21_VCC``
     - ``DSP_PREADD_DATA``
     - ``din21_VCC``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA_din22_GND``
     - ``DSP_PREADD_DATA``
     - ``din22_GND``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA_din22_VCC``
     - ``DSP_PREADD_DATA``
     - ``din22_VCC``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA_din23_GND``
     - ``DSP_PREADD_DATA``
     - ``din23_GND``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA_din23_VCC``
     - ``DSP_PREADD_DATA``
     - ``din23_VCC``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA_din24_GND``
     - ``DSP_PREADD_DATA``
     - ``din24_GND``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA_din24_VCC``
     - ``DSP_PREADD_DATA``
     - ``din24_VCC``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA_din25_GND``
     - ``DSP_PREADD_DATA``
     - ``din25_GND``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA_din25_VCC``
     - ``DSP_PREADD_DATA``
     - ``din25_VCC``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA_din26_GND``
     - ``DSP_PREADD_DATA``
     - ``din26_GND``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA_din26_VCC``
     - ``DSP_PREADD_DATA``
     - ``din26_VCC``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA_din2_GND``
     - ``DSP_PREADD_DATA``
     - ``din2_GND``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA_din2_VCC``
     - ``DSP_PREADD_DATA``
     - ``din2_VCC``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA_din3_GND``
     - ``DSP_PREADD_DATA``
     - ``din3_GND``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA_din3_VCC``
     - ``DSP_PREADD_DATA``
     - ``din3_VCC``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA_din4_GND``
     - ``DSP_PREADD_DATA``
     - ``din4_GND``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA_din4_VCC``
     - ``DSP_PREADD_DATA``
     - ``din4_VCC``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA_din5_GND``
     - ``DSP_PREADD_DATA``
     - ``din5_GND``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA_din5_VCC``
     - ``DSP_PREADD_DATA``
     - ``din5_VCC``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA_din6_GND``
     - ``DSP_PREADD_DATA``
     - ``din6_GND``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA_din6_VCC``
     - ``DSP_PREADD_DATA``
     - ``din6_VCC``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA_din7_GND``
     - ``DSP_PREADD_DATA``
     - ``din7_GND``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA_din7_VCC``
     - ``DSP_PREADD_DATA``
     - ``din7_VCC``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA_din8_GND``
     - ``DSP_PREADD_DATA``
     - ``din8_GND``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA_din8_VCC``
     - ``DSP_PREADD_DATA``
     - ``din8_VCC``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA_din9_GND``
     - ``DSP_PREADD_DATA``
     - ``din9_GND``
     - ``TRUE/FALSE``
   * - ``DSP_PREADD_DATA_din9_VCC``
     - ``DSP_PREADD_DATA``
     - ``din9_VCC``
     - ``TRUE/FALSE``
   * - ``RSTALLCARRYIN_IS_RSTALLCARRYIN_INVERTED``
     - ``RSTALLCARRYIN``
     - ``IS_RSTALLCARRYIN_INVERTED``
     - ``0/1``
   * - ``RSTALLCARRYIN_RSTALLCARRYIN_LEVEL``
     - ``RSTALLCARRYIN``
     - ``RSTALLCARRYIN_LEVEL``
     - ``0/1``
   * - ``RSTALUMODE_IS_RSTALUMODE_INVERTED``
     - ``RSTALUMODE``
     - ``IS_RSTALUMODE_INVERTED``
     - ``0/1``
   * - ``RSTALUMODE_RSTALUMODE_LEVEL``
     - ``RSTALUMODE``
     - ``RSTALUMODE_LEVEL``
     - ``0/1``
   * - ``RSTA_IS_RSTA_INVERTED``
     - ``RSTA``
     - ``IS_RSTA_INVERTED``
     - ``0/1``
   * - ``RSTA_RSTA_LEVEL``
     - ``RSTA``
     - ``RSTA_LEVEL``
     - ``0/1``
   * - ``RSTB_IS_RSTB_INVERTED``
     - ``RSTB``
     - ``IS_RSTB_INVERTED``
     - ``0/1``
   * - ``RSTB_RSTB_LEVEL``
     - ``RSTB``
     - ``RSTB_LEVEL``
     - ``0/1``
   * - ``RSTCTRL_IS_RSTCTRL_INVERTED``
     - ``RSTCTRL``
     - ``IS_RSTCTRL_INVERTED``
     - ``0/1``
   * - ``RSTCTRL_RSTCTRL_LEVEL``
     - ``RSTCTRL``
     - ``RSTCTRL_LEVEL``
     - ``0/1``
   * - ``RSTC_IS_RSTC_INVERTED``
     - ``RSTC``
     - ``IS_RSTC_INVERTED``
     - ``0/1``
   * - ``RSTC_RSTC_LEVEL``
     - ``RSTC``
     - ``RSTC_LEVEL``
     - ``0/1``
   * - ``RSTD_IS_RSTD_INVERTED``
     - ``RSTD``
     - ``IS_RSTD_INVERTED``
     - ``0/1``
   * - ``RSTD_RSTD_LEVEL``
     - ``RSTD``
     - ``RSTD_LEVEL``
     - ``0/1``
   * - ``RSTINMODE_IS_RSTINMODE_INVERTED``
     - ``RSTINMODE``
     - ``IS_RSTINMODE_INVERTED``
     - ``0/1``
   * - ``RSTINMODE_RSTINMODE_LEVEL``
     - ``RSTINMODE``
     - ``RSTINMODE_LEVEL``
     - ``0/1``
   * - ``RSTM_IS_RSTM_INVERTED``
     - ``RSTM``
     - ``IS_RSTM_INVERTED``
     - ``0/1``
   * - ``RSTM_RSTM_LEVEL``
     - ``RSTM``
     - ``RSTM_LEVEL``
     - ``0/1``
   * - ``RSTP_IS_RSTP_INVERTED``
     - ``RSTP``
     - ``IS_RSTP_INVERTED``
     - ``0/1``
   * - ``RSTP_RSTP_LEVEL``
     - ``RSTP``
     - ``RSTP_LEVEL``
     - ``0/1``

The 5 collapses: Stage-3 emission duplicates the FASM line for the second spelling from the one option — the DB names the same frame position under both families (one bit, two names): ``DSP_ALU.IS_CLK_INVERTED`` -> ``CLK_IS_CLK_INVERTED``; ``DSP_M_DATA.MREG`` -> ``DSP_ALU_MREG``; ``DSP_PREADD_DATA.AMULTSEL`` -> ``DSP_MULTIPLIER_AMULTSEL``; ``DSP_PREADD_DATA.BMULTSEL`` -> ``DSP_MULTIPLIER_BMULTSEL``; ``DSP_PREADD_DATA.USE_MULT`` -> ``DSP_MULTIPLIER_USE_MULT``.

=============================================
FASM feature inventory (5A canonical dialect)
=============================================

Every named feature as a canonical FASM line — the raw-name dialect :doc:`/format/fasm` specifies (sorted and unique per ``fasmnames.canonical_lines``; 548 lines from 548 DB records).  These lines are the DB's own names in canonical form: they resolve against ``segbits_dsp.db`` through ``fasm2frames.py`` with zero translation.

::

  DSP48E2_X0Y0.CARRYIN.CARRYIN_LEVEL=1
  DSP48E2_X0Y0.CARRYIN.IS_CARRYIN_INVERTED[0]=0
  DSP48E2_X0Y0.CLK.IS_CLK_INVERTED[0]=0
  DSP48E2_X0Y0.DSP_ALU.ALUMODEREG=0
  DSP48E2_X0Y0.DSP_ALU.CARRYINREG=0
  DSP48E2_X0Y0.DSP_ALU.CARRYINSELREG=0
  DSP48E2_X0Y0.DSP_ALU.CARRYIN_LEVEL=1
  DSP48E2_X0Y0.DSP_ALU.IS_CLK_INVERTED[0]=0
  DSP48E2_X0Y0.DSP_ALU.MREG=0
  DSP48E2_X0Y0.DSP_ALU.OPMODEREG=0
  DSP48E2_X0Y0.DSP_ALU.RND[0]
  DSP48E2_X0Y0.DSP_ALU.RND[10]
  DSP48E2_X0Y0.DSP_ALU.RND[11]
  DSP48E2_X0Y0.DSP_ALU.RND[12]
  DSP48E2_X0Y0.DSP_ALU.RND[13]
  DSP48E2_X0Y0.DSP_ALU.RND[14]
  DSP48E2_X0Y0.DSP_ALU.RND[15]
  DSP48E2_X0Y0.DSP_ALU.RND[16]
  DSP48E2_X0Y0.DSP_ALU.RND[17]
  DSP48E2_X0Y0.DSP_ALU.RND[18]
  DSP48E2_X0Y0.DSP_ALU.RND[19]
  DSP48E2_X0Y0.DSP_ALU.RND[1]
  DSP48E2_X0Y0.DSP_ALU.RND[20]
  DSP48E2_X0Y0.DSP_ALU.RND[21]
  DSP48E2_X0Y0.DSP_ALU.RND[22]
  DSP48E2_X0Y0.DSP_ALU.RND[22]=0
  DSP48E2_X0Y0.DSP_ALU.RND[23]
  DSP48E2_X0Y0.DSP_ALU.RND[24]
  DSP48E2_X0Y0.DSP_ALU.RND[25]
  DSP48E2_X0Y0.DSP_ALU.RND[26]
  DSP48E2_X0Y0.DSP_ALU.RND[27]
  DSP48E2_X0Y0.DSP_ALU.RND[28]
  DSP48E2_X0Y0.DSP_ALU.RND[29]
  DSP48E2_X0Y0.DSP_ALU.RND[2]
  DSP48E2_X0Y0.DSP_ALU.RND[30]
  DSP48E2_X0Y0.DSP_ALU.RND[31]
  DSP48E2_X0Y0.DSP_ALU.RND[32]
  DSP48E2_X0Y0.DSP_ALU.RND[33]
  DSP48E2_X0Y0.DSP_ALU.RND[34]
  DSP48E2_X0Y0.DSP_ALU.RND[35]
  DSP48E2_X0Y0.DSP_ALU.RND[36]
  DSP48E2_X0Y0.DSP_ALU.RND[37]
  DSP48E2_X0Y0.DSP_ALU.RND[38]
  DSP48E2_X0Y0.DSP_ALU.RND[39]
  DSP48E2_X0Y0.DSP_ALU.RND[3]
  DSP48E2_X0Y0.DSP_ALU.RND[3]=0
  DSP48E2_X0Y0.DSP_ALU.RND[40]
  DSP48E2_X0Y0.DSP_ALU.RND[41]
  DSP48E2_X0Y0.DSP_ALU.RND[42]
  DSP48E2_X0Y0.DSP_ALU.RND[42]=0
  DSP48E2_X0Y0.DSP_ALU.RND[43]
  DSP48E2_X0Y0.DSP_ALU.RND[44]
  DSP48E2_X0Y0.DSP_ALU.RND[45]
  DSP48E2_X0Y0.DSP_ALU.RND[46]
  DSP48E2_X0Y0.DSP_ALU.RND[47]
  DSP48E2_X0Y0.DSP_ALU.RND[4]
  DSP48E2_X0Y0.DSP_ALU.RND[5]
  DSP48E2_X0Y0.DSP_ALU.RND[6]
  DSP48E2_X0Y0.DSP_ALU.RND[7]
  DSP48E2_X0Y0.DSP_ALU.RND[8]
  DSP48E2_X0Y0.DSP_ALU.RND[9]
  DSP48E2_X0Y0.DSP_ALU.RSTALLCARRYIN_LEVEL=1
  DSP48E2_X0Y0.DSP_ALU.RSTALUMODE_LEVEL=1
  DSP48E2_X0Y0.DSP_ALU.RSTCTRL_LEVEL=1
  DSP48E2_X0Y0.DSP_ALU.USE_SIMD=FOUR12
  DSP48E2_X0Y0.DSP_ALU.USE_SIMD=TWO24
  DSP48E2_X0Y0.DSP_ALU.USE_WIDEXOR=TRUE
  DSP48E2_X0Y0.DSP_ALU.XORSIMD=XOR12
  DSP48E2_X0Y0.DSP_ALU.cinsel0_GND=TRUE
  DSP48E2_X0Y0.DSP_ALU.cinsel0_VCC=TRUE
  DSP48E2_X0Y0.DSP_ALU.cinsel1_GND=TRUE
  DSP48E2_X0Y0.DSP_ALU.cinsel1_VCC=TRUE
  DSP48E2_X0Y0.DSP_ALU.cinsel2_GND=TRUE
  DSP48E2_X0Y0.DSP_ALU.cinsel2_VCC=TRUE
  DSP48E2_X0Y0.DSP_A_B_DATA.ACASCREG=0
  DSP48E2_X0Y0.DSP_A_B_DATA.ACASCREG=2
  DSP48E2_X0Y0.DSP_A_B_DATA.AREG=0
  DSP48E2_X0Y0.DSP_A_B_DATA.AREG=1
  DSP48E2_X0Y0.DSP_A_B_DATA.AREG=2
  DSP48E2_X0Y0.DSP_A_B_DATA.A_INPUT=CASCADE
  DSP48E2_X0Y0.DSP_A_B_DATA.BCASCREG=0
  DSP48E2_X0Y0.DSP_A_B_DATA.BCASCREG=2
  DSP48E2_X0Y0.DSP_A_B_DATA.BREG=0
  DSP48E2_X0Y0.DSP_A_B_DATA.BREG=1
  DSP48E2_X0Y0.DSP_A_B_DATA.BREG=2
  DSP48E2_X0Y0.DSP_A_B_DATA.B_INPUT=CASCADE
  DSP48E2_X0Y0.DSP_A_B_DATA.B_INPUT=DIRECT
  DSP48E2_X0Y0.DSP_C_DATA.CREG=0
  DSP48E2_X0Y0.DSP_MULTIPLIER.AMULTSEL=A&DSP48E2_X0Y0.DSP_MULTIPLIER.BMULTSEL=B
  DSP48E2_X0Y0.DSP_MULTIPLIER.AMULTSEL=AD
  DSP48E2_X0Y0.DSP_MULTIPLIER.BMULTSEL=AD
  DSP48E2_X0Y0.DSP_MULTIPLIER.USE_MULT=NONE
  DSP48E2_X0Y0.DSP_M_DATA.MREG=0
  DSP48E2_X0Y0.DSP_OUTPUT.AUTORESET_PATDET=RESET_MATCH
  DSP48E2_X0Y0.DSP_OUTPUT.AUTORESET_PATDET=RESET_NOT_MATCH
  DSP48E2_X0Y0.DSP_OUTPUT.AUTORESET_PRIORITY=CEP
  DSP48E2_X0Y0.DSP_OUTPUT.MASK[0]
  DSP48E2_X0Y0.DSP_OUTPUT.MASK[10]
  DSP48E2_X0Y0.DSP_OUTPUT.MASK[11]
  DSP48E2_X0Y0.DSP_OUTPUT.MASK[12]
  DSP48E2_X0Y0.DSP_OUTPUT.MASK[13]
  DSP48E2_X0Y0.DSP_OUTPUT.MASK[14]
  DSP48E2_X0Y0.DSP_OUTPUT.MASK[15]
  DSP48E2_X0Y0.DSP_OUTPUT.MASK[16]
  DSP48E2_X0Y0.DSP_OUTPUT.MASK[17]
  DSP48E2_X0Y0.DSP_OUTPUT.MASK[18]
  DSP48E2_X0Y0.DSP_OUTPUT.MASK[19]
  DSP48E2_X0Y0.DSP_OUTPUT.MASK[1]
  DSP48E2_X0Y0.DSP_OUTPUT.MASK[20]
  DSP48E2_X0Y0.DSP_OUTPUT.MASK[21]
  DSP48E2_X0Y0.DSP_OUTPUT.MASK[22]
  DSP48E2_X0Y0.DSP_OUTPUT.MASK[23]
  DSP48E2_X0Y0.DSP_OUTPUT.MASK[24]
  DSP48E2_X0Y0.DSP_OUTPUT.MASK[25]
  DSP48E2_X0Y0.DSP_OUTPUT.MASK[26]
  DSP48E2_X0Y0.DSP_OUTPUT.MASK[27]
  DSP48E2_X0Y0.DSP_OUTPUT.MASK[28]
  DSP48E2_X0Y0.DSP_OUTPUT.MASK[29]
  DSP48E2_X0Y0.DSP_OUTPUT.MASK[2]
  DSP48E2_X0Y0.DSP_OUTPUT.MASK[30]
  DSP48E2_X0Y0.DSP_OUTPUT.MASK[31]
  DSP48E2_X0Y0.DSP_OUTPUT.MASK[32]
  DSP48E2_X0Y0.DSP_OUTPUT.MASK[33]
  DSP48E2_X0Y0.DSP_OUTPUT.MASK[34]
  DSP48E2_X0Y0.DSP_OUTPUT.MASK[34]=0
  DSP48E2_X0Y0.DSP_OUTPUT.MASK[35]
  DSP48E2_X0Y0.DSP_OUTPUT.MASK[36]
  DSP48E2_X0Y0.DSP_OUTPUT.MASK[37]
  DSP48E2_X0Y0.DSP_OUTPUT.MASK[38]
  DSP48E2_X0Y0.DSP_OUTPUT.MASK[39]
  DSP48E2_X0Y0.DSP_OUTPUT.MASK[3]
  DSP48E2_X0Y0.DSP_OUTPUT.MASK[40]
  DSP48E2_X0Y0.DSP_OUTPUT.MASK[41]
  DSP48E2_X0Y0.DSP_OUTPUT.MASK[42]
  DSP48E2_X0Y0.DSP_OUTPUT.MASK[43]
  DSP48E2_X0Y0.DSP_OUTPUT.MASK[44]
  DSP48E2_X0Y0.DSP_OUTPUT.MASK[45]
  DSP48E2_X0Y0.DSP_OUTPUT.MASK[46]
  DSP48E2_X0Y0.DSP_OUTPUT.MASK[47]
  DSP48E2_X0Y0.DSP_OUTPUT.MASK[4]
  DSP48E2_X0Y0.DSP_OUTPUT.MASK[5]
  DSP48E2_X0Y0.DSP_OUTPUT.MASK[6]
  DSP48E2_X0Y0.DSP_OUTPUT.MASK[7]
  DSP48E2_X0Y0.DSP_OUTPUT.MASK[8]
  DSP48E2_X0Y0.DSP_OUTPUT.MASK[9]
  DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[0]
  DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[10]
  DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[11]
  DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[12]
  DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[13]
  DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[14]
  DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[15]
  DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[16]
  DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[17]
  DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[18]
  DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[19]
  DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[1]
  DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[20]
  DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[21]
  DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[22]
  DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[23]
  DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[24]
  DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[25]
  DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[26]
  DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[27]
  DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[28]
  DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[29]
  DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[2]
  DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[30]
  DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[31]
  DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[32]
  DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[33]
  DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[34]
  DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[35]
  DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[36]
  DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[37]
  DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[38]
  DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[39]
  DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[3]
  DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[40]
  DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[41]
  DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[42]
  DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[43]
  DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[44]
  DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[45]
  DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[46]
  DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[47]
  DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[4]
  DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[5]
  DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[6]
  DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[7]
  DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[8]
  DSP48E2_X0Y0.DSP_OUTPUT.PATTERN[9]
  DSP48E2_X0Y0.DSP_OUTPUT.PREG=0
  DSP48E2_X0Y0.DSP_OUTPUT.SEL_MASK=C&DSP48E2_X0Y0.DSP_OUTPUT.USE_PATTERN_DETECT=PATDET
  DSP48E2_X0Y0.DSP_OUTPUT.SEL_MASK=ROUNDING_MODE2&DSP48E2_X0Y0.DSP_OUTPUT.USE_PATTERN_DETECT=PATDET
  DSP48E2_X0Y0.DSP_OUTPUT.SEL_PATTERN=C
  DSP48E2_X0Y0.DSP_OUTPUT.USE_PATTERN_DETECT=NO_PATDET
  DSP48E2_X0Y0.DSP_OUTPUT.USE_PATTERN_DETECT=PATDET
  DSP48E2_X0Y0.DSP_PREADD_DATA.ADREG=0
  DSP48E2_X0Y0.DSP_PREADD_DATA.AMULTSEL=AD
  DSP48E2_X0Y0.DSP_PREADD_DATA.BMULTSEL=AD
  DSP48E2_X0Y0.DSP_PREADD_DATA.DREG=0
  DSP48E2_X0Y0.DSP_PREADD_DATA.INMODEREG=0
  DSP48E2_X0Y0.DSP_PREADD_DATA.PREADDINSEL=B
  DSP48E2_X0Y0.DSP_PREADD_DATA.USE_MULT=NONE
  DSP48E2_X0Y0.DSP_PREADD_DATA.din0_GND=TRUE
  DSP48E2_X0Y0.DSP_PREADD_DATA.din0_VCC=TRUE
  DSP48E2_X0Y0.DSP_PREADD_DATA.din10_GND=TRUE
  DSP48E2_X0Y0.DSP_PREADD_DATA.din10_VCC=TRUE
  DSP48E2_X0Y0.DSP_PREADD_DATA.din11_GND=TRUE
  DSP48E2_X0Y0.DSP_PREADD_DATA.din11_VCC=TRUE
  DSP48E2_X0Y0.DSP_PREADD_DATA.din12_GND=TRUE
  DSP48E2_X0Y0.DSP_PREADD_DATA.din12_VCC=TRUE
  DSP48E2_X0Y0.DSP_PREADD_DATA.din13_GND=TRUE
  DSP48E2_X0Y0.DSP_PREADD_DATA.din14_GND=TRUE
  DSP48E2_X0Y0.DSP_PREADD_DATA.din14_VCC=TRUE
  DSP48E2_X0Y0.DSP_PREADD_DATA.din15_GND=TRUE
  DSP48E2_X0Y0.DSP_PREADD_DATA.din15_VCC=TRUE
  DSP48E2_X0Y0.DSP_PREADD_DATA.din16_GND=TRUE
  DSP48E2_X0Y0.DSP_PREADD_DATA.din16_VCC=TRUE
  DSP48E2_X0Y0.DSP_PREADD_DATA.din17_GND=TRUE
  DSP48E2_X0Y0.DSP_PREADD_DATA.din17_VCC=TRUE
  DSP48E2_X0Y0.DSP_PREADD_DATA.din18_GND=TRUE
  DSP48E2_X0Y0.DSP_PREADD_DATA.din18_VCC=TRUE
  DSP48E2_X0Y0.DSP_PREADD_DATA.din19_GND=TRUE
  DSP48E2_X0Y0.DSP_PREADD_DATA.din19_VCC=TRUE
  DSP48E2_X0Y0.DSP_PREADD_DATA.din1_GND=TRUE
  DSP48E2_X0Y0.DSP_PREADD_DATA.din1_VCC=TRUE
  DSP48E2_X0Y0.DSP_PREADD_DATA.din20_GND=TRUE
  DSP48E2_X0Y0.DSP_PREADD_DATA.din20_VCC=TRUE
  DSP48E2_X0Y0.DSP_PREADD_DATA.din21_GND=TRUE
  DSP48E2_X0Y0.DSP_PREADD_DATA.din21_VCC=TRUE
  DSP48E2_X0Y0.DSP_PREADD_DATA.din22_GND=TRUE
  DSP48E2_X0Y0.DSP_PREADD_DATA.din22_VCC=TRUE
  DSP48E2_X0Y0.DSP_PREADD_DATA.din23_GND=TRUE
  DSP48E2_X0Y0.DSP_PREADD_DATA.din24_GND=TRUE
  DSP48E2_X0Y0.DSP_PREADD_DATA.din24_VCC=TRUE
  DSP48E2_X0Y0.DSP_PREADD_DATA.din25_GND=TRUE
  DSP48E2_X0Y0.DSP_PREADD_DATA.din25_VCC=TRUE
  DSP48E2_X0Y0.DSP_PREADD_DATA.din26_GND=TRUE
  DSP48E2_X0Y0.DSP_PREADD_DATA.din26_VCC=TRUE
  DSP48E2_X0Y0.DSP_PREADD_DATA.din2_GND=TRUE
  DSP48E2_X0Y0.DSP_PREADD_DATA.din2_VCC=TRUE
  DSP48E2_X0Y0.DSP_PREADD_DATA.din3_GND=TRUE
  DSP48E2_X0Y0.DSP_PREADD_DATA.din4_GND=TRUE
  DSP48E2_X0Y0.DSP_PREADD_DATA.din4_VCC=TRUE
  DSP48E2_X0Y0.DSP_PREADD_DATA.din5_GND=TRUE
  DSP48E2_X0Y0.DSP_PREADD_DATA.din5_VCC=TRUE
  DSP48E2_X0Y0.DSP_PREADD_DATA.din6_GND=TRUE
  DSP48E2_X0Y0.DSP_PREADD_DATA.din6_VCC=TRUE
  DSP48E2_X0Y0.DSP_PREADD_DATA.din7_GND=TRUE
  DSP48E2_X0Y0.DSP_PREADD_DATA.din7_VCC=TRUE
  DSP48E2_X0Y0.DSP_PREADD_DATA.din8_GND=TRUE
  DSP48E2_X0Y0.DSP_PREADD_DATA.din8_VCC=TRUE
  DSP48E2_X0Y0.DSP_PREADD_DATA.din9_GND=TRUE
  DSP48E2_X0Y0.DSP_PREADD_DATA.din9_VCC=TRUE
  DSP48E2_X0Y0.RSTA.IS_RSTA_INVERTED[0]=0
  DSP48E2_X0Y0.RSTA.RSTA_LEVEL=1
  DSP48E2_X0Y0.RSTALLCARRYIN.IS_RSTALLCARRYIN_INVERTED[0]=0
  DSP48E2_X0Y0.RSTALLCARRYIN.RSTALLCARRYIN_LEVEL=1
  DSP48E2_X0Y0.RSTALUMODE.IS_RSTALUMODE_INVERTED[0]=0
  DSP48E2_X0Y0.RSTALUMODE.RSTALUMODE_LEVEL=1
  DSP48E2_X0Y0.RSTB.IS_RSTB_INVERTED[0]=0
  DSP48E2_X0Y0.RSTB.RSTB_LEVEL=1
  DSP48E2_X0Y0.RSTC.IS_RSTC_INVERTED[0]=0
  DSP48E2_X0Y0.RSTC.RSTC_LEVEL=1
  DSP48E2_X0Y0.RSTCTRL.IS_RSTCTRL_INVERTED[0]=0
  DSP48E2_X0Y0.RSTCTRL.RSTCTRL_LEVEL=1
  DSP48E2_X0Y0.RSTD.IS_RSTD_INVERTED[0]=0
  DSP48E2_X0Y0.RSTD.RSTD_LEVEL=1
  DSP48E2_X0Y0.RSTINMODE.IS_RSTINMODE_INVERTED[0]=0
  DSP48E2_X0Y0.RSTINMODE.RSTINMODE_LEVEL=1
  DSP48E2_X0Y0.RSTM.IS_RSTM_INVERTED[0]=0
  DSP48E2_X0Y0.RSTM.RSTM_LEVEL=1
  DSP48E2_X0Y0.RSTP.IS_RSTP_INVERTED[0]=0
  DSP48E2_X0Y0.RSTP.RSTP_LEVEL=1
  DSP48E2_X0Y1.CARRYIN.CARRYIN_LEVEL=1
  DSP48E2_X0Y1.CARRYIN.IS_CARRYIN_INVERTED[0]=0
  DSP48E2_X0Y1.CLK.IS_CLK_INVERTED[0]=0
  DSP48E2_X0Y1.DSP_ALU.ALUMODEREG=0
  DSP48E2_X0Y1.DSP_ALU.CARRYINREG=0
  DSP48E2_X0Y1.DSP_ALU.CARRYINSELREG=0
  DSP48E2_X0Y1.DSP_ALU.CARRYIN_LEVEL=1
  DSP48E2_X0Y1.DSP_ALU.IS_CLK_INVERTED[0]=0
  DSP48E2_X0Y1.DSP_ALU.MREG=0
  DSP48E2_X0Y1.DSP_ALU.OPMODEREG=0
  DSP48E2_X0Y1.DSP_ALU.RND[0]
  DSP48E2_X0Y1.DSP_ALU.RND[10]
  DSP48E2_X0Y1.DSP_ALU.RND[11]
  DSP48E2_X0Y1.DSP_ALU.RND[12]
  DSP48E2_X0Y1.DSP_ALU.RND[13]
  DSP48E2_X0Y1.DSP_ALU.RND[14]
  DSP48E2_X0Y1.DSP_ALU.RND[15]
  DSP48E2_X0Y1.DSP_ALU.RND[16]
  DSP48E2_X0Y1.DSP_ALU.RND[17]
  DSP48E2_X0Y1.DSP_ALU.RND[18]
  DSP48E2_X0Y1.DSP_ALU.RND[19]
  DSP48E2_X0Y1.DSP_ALU.RND[1]
  DSP48E2_X0Y1.DSP_ALU.RND[20]
  DSP48E2_X0Y1.DSP_ALU.RND[21]
  DSP48E2_X0Y1.DSP_ALU.RND[22]
  DSP48E2_X0Y1.DSP_ALU.RND[23]
  DSP48E2_X0Y1.DSP_ALU.RND[24]
  DSP48E2_X0Y1.DSP_ALU.RND[25]
  DSP48E2_X0Y1.DSP_ALU.RND[26]
  DSP48E2_X0Y1.DSP_ALU.RND[27]
  DSP48E2_X0Y1.DSP_ALU.RND[28]
  DSP48E2_X0Y1.DSP_ALU.RND[29]
  DSP48E2_X0Y1.DSP_ALU.RND[2]
  DSP48E2_X0Y1.DSP_ALU.RND[30]
  DSP48E2_X0Y1.DSP_ALU.RND[31]
  DSP48E2_X0Y1.DSP_ALU.RND[32]
  DSP48E2_X0Y1.DSP_ALU.RND[33]
  DSP48E2_X0Y1.DSP_ALU.RND[34]
  DSP48E2_X0Y1.DSP_ALU.RND[35]
  DSP48E2_X0Y1.DSP_ALU.RND[36]
  DSP48E2_X0Y1.DSP_ALU.RND[37]
  DSP48E2_X0Y1.DSP_ALU.RND[38]
  DSP48E2_X0Y1.DSP_ALU.RND[39]
  DSP48E2_X0Y1.DSP_ALU.RND[3]
  DSP48E2_X0Y1.DSP_ALU.RND[40]
  DSP48E2_X0Y1.DSP_ALU.RND[41]
  DSP48E2_X0Y1.DSP_ALU.RND[42]
  DSP48E2_X0Y1.DSP_ALU.RND[43]
  DSP48E2_X0Y1.DSP_ALU.RND[44]
  DSP48E2_X0Y1.DSP_ALU.RND[45]
  DSP48E2_X0Y1.DSP_ALU.RND[46]
  DSP48E2_X0Y1.DSP_ALU.RND[47]
  DSP48E2_X0Y1.DSP_ALU.RND[4]
  DSP48E2_X0Y1.DSP_ALU.RND[5]
  DSP48E2_X0Y1.DSP_ALU.RND[6]
  DSP48E2_X0Y1.DSP_ALU.RND[7]
  DSP48E2_X0Y1.DSP_ALU.RND[8]
  DSP48E2_X0Y1.DSP_ALU.RND[9]
  DSP48E2_X0Y1.DSP_ALU.RSTALLCARRYIN_LEVEL=1
  DSP48E2_X0Y1.DSP_ALU.RSTALUMODE_LEVEL=1
  DSP48E2_X0Y1.DSP_ALU.RSTCTRL_LEVEL=1
  DSP48E2_X0Y1.DSP_ALU.USE_SIMD=FOUR12
  DSP48E2_X0Y1.DSP_ALU.USE_SIMD=TWO24
  DSP48E2_X0Y1.DSP_ALU.USE_WIDEXOR=TRUE
  DSP48E2_X0Y1.DSP_ALU.XORSIMD=XOR12
  DSP48E2_X0Y1.DSP_ALU.cinsel0_GND=TRUE
  DSP48E2_X0Y1.DSP_ALU.cinsel0_VCC=TRUE
  DSP48E2_X0Y1.DSP_ALU.cinsel1_GND=TRUE
  DSP48E2_X0Y1.DSP_ALU.cinsel1_VCC=TRUE
  DSP48E2_X0Y1.DSP_ALU.cinsel2_GND=TRUE
  DSP48E2_X0Y1.DSP_ALU.cinsel2_VCC=TRUE
  DSP48E2_X0Y1.DSP_A_B_DATA.ACASCREG=0
  DSP48E2_X0Y1.DSP_A_B_DATA.ACASCREG=2
  DSP48E2_X0Y1.DSP_A_B_DATA.AREG=0
  DSP48E2_X0Y1.DSP_A_B_DATA.AREG=1
  DSP48E2_X0Y1.DSP_A_B_DATA.AREG=2
  DSP48E2_X0Y1.DSP_A_B_DATA.A_INPUT=CASCADE
  DSP48E2_X0Y1.DSP_A_B_DATA.BCASCREG=0
  DSP48E2_X0Y1.DSP_A_B_DATA.BCASCREG=2
  DSP48E2_X0Y1.DSP_A_B_DATA.BREG=0
  DSP48E2_X0Y1.DSP_A_B_DATA.BREG=1
  DSP48E2_X0Y1.DSP_A_B_DATA.BREG=2
  DSP48E2_X0Y1.DSP_A_B_DATA.B_INPUT=CASCADE
  DSP48E2_X0Y1.DSP_C_DATA.CREG=0
  DSP48E2_X0Y1.DSP_MULTIPLIER.AMULTSEL=A&DSP48E2_X0Y1.DSP_MULTIPLIER.BMULTSEL=B
  DSP48E2_X0Y1.DSP_MULTIPLIER.AMULTSEL=AD
  DSP48E2_X0Y1.DSP_MULTIPLIER.BMULTSEL=AD
  DSP48E2_X0Y1.DSP_MULTIPLIER.USE_MULT=NONE
  DSP48E2_X0Y1.DSP_M_DATA.MREG=0
  DSP48E2_X0Y1.DSP_OUTPUT.AUTORESET_PATDET=RESET_MATCH
  DSP48E2_X0Y1.DSP_OUTPUT.AUTORESET_PATDET=RESET_NOT_MATCH
  DSP48E2_X0Y1.DSP_OUTPUT.AUTORESET_PRIORITY=CEP
  DSP48E2_X0Y1.DSP_OUTPUT.MASK[0]
  DSP48E2_X0Y1.DSP_OUTPUT.MASK[10]
  DSP48E2_X0Y1.DSP_OUTPUT.MASK[11]
  DSP48E2_X0Y1.DSP_OUTPUT.MASK[12]
  DSP48E2_X0Y1.DSP_OUTPUT.MASK[13]
  DSP48E2_X0Y1.DSP_OUTPUT.MASK[14]
  DSP48E2_X0Y1.DSP_OUTPUT.MASK[15]
  DSP48E2_X0Y1.DSP_OUTPUT.MASK[16]
  DSP48E2_X0Y1.DSP_OUTPUT.MASK[17]
  DSP48E2_X0Y1.DSP_OUTPUT.MASK[18]
  DSP48E2_X0Y1.DSP_OUTPUT.MASK[19]
  DSP48E2_X0Y1.DSP_OUTPUT.MASK[1]
  DSP48E2_X0Y1.DSP_OUTPUT.MASK[20]
  DSP48E2_X0Y1.DSP_OUTPUT.MASK[21]
  DSP48E2_X0Y1.DSP_OUTPUT.MASK[22]
  DSP48E2_X0Y1.DSP_OUTPUT.MASK[23]
  DSP48E2_X0Y1.DSP_OUTPUT.MASK[24]
  DSP48E2_X0Y1.DSP_OUTPUT.MASK[25]
  DSP48E2_X0Y1.DSP_OUTPUT.MASK[26]
  DSP48E2_X0Y1.DSP_OUTPUT.MASK[27]
  DSP48E2_X0Y1.DSP_OUTPUT.MASK[28]
  DSP48E2_X0Y1.DSP_OUTPUT.MASK[29]
  DSP48E2_X0Y1.DSP_OUTPUT.MASK[2]
  DSP48E2_X0Y1.DSP_OUTPUT.MASK[30]
  DSP48E2_X0Y1.DSP_OUTPUT.MASK[31]
  DSP48E2_X0Y1.DSP_OUTPUT.MASK[32]
  DSP48E2_X0Y1.DSP_OUTPUT.MASK[33]
  DSP48E2_X0Y1.DSP_OUTPUT.MASK[34]
  DSP48E2_X0Y1.DSP_OUTPUT.MASK[35]
  DSP48E2_X0Y1.DSP_OUTPUT.MASK[36]
  DSP48E2_X0Y1.DSP_OUTPUT.MASK[37]
  DSP48E2_X0Y1.DSP_OUTPUT.MASK[38]
  DSP48E2_X0Y1.DSP_OUTPUT.MASK[39]
  DSP48E2_X0Y1.DSP_OUTPUT.MASK[3]
  DSP48E2_X0Y1.DSP_OUTPUT.MASK[40]
  DSP48E2_X0Y1.DSP_OUTPUT.MASK[41]
  DSP48E2_X0Y1.DSP_OUTPUT.MASK[42]
  DSP48E2_X0Y1.DSP_OUTPUT.MASK[43]
  DSP48E2_X0Y1.DSP_OUTPUT.MASK[44]
  DSP48E2_X0Y1.DSP_OUTPUT.MASK[45]
  DSP48E2_X0Y1.DSP_OUTPUT.MASK[46]
  DSP48E2_X0Y1.DSP_OUTPUT.MASK[47]
  DSP48E2_X0Y1.DSP_OUTPUT.MASK[4]
  DSP48E2_X0Y1.DSP_OUTPUT.MASK[5]
  DSP48E2_X0Y1.DSP_OUTPUT.MASK[6]
  DSP48E2_X0Y1.DSP_OUTPUT.MASK[7]
  DSP48E2_X0Y1.DSP_OUTPUT.MASK[8]
  DSP48E2_X0Y1.DSP_OUTPUT.MASK[9]
  DSP48E2_X0Y1.DSP_OUTPUT.PATTERN[0]
  DSP48E2_X0Y1.DSP_OUTPUT.PATTERN[10]
  DSP48E2_X0Y1.DSP_OUTPUT.PATTERN[11]
  DSP48E2_X0Y1.DSP_OUTPUT.PATTERN[12]
  DSP48E2_X0Y1.DSP_OUTPUT.PATTERN[13]
  DSP48E2_X0Y1.DSP_OUTPUT.PATTERN[14]
  DSP48E2_X0Y1.DSP_OUTPUT.PATTERN[15]
  DSP48E2_X0Y1.DSP_OUTPUT.PATTERN[16]
  DSP48E2_X0Y1.DSP_OUTPUT.PATTERN[17]
  DSP48E2_X0Y1.DSP_OUTPUT.PATTERN[18]
  DSP48E2_X0Y1.DSP_OUTPUT.PATTERN[19]
  DSP48E2_X0Y1.DSP_OUTPUT.PATTERN[1]
  DSP48E2_X0Y1.DSP_OUTPUT.PATTERN[20]
  DSP48E2_X0Y1.DSP_OUTPUT.PATTERN[21]
  DSP48E2_X0Y1.DSP_OUTPUT.PATTERN[22]
  DSP48E2_X0Y1.DSP_OUTPUT.PATTERN[23]
  DSP48E2_X0Y1.DSP_OUTPUT.PATTERN[24]
  DSP48E2_X0Y1.DSP_OUTPUT.PATTERN[25]
  DSP48E2_X0Y1.DSP_OUTPUT.PATTERN[26]
  DSP48E2_X0Y1.DSP_OUTPUT.PATTERN[27]
  DSP48E2_X0Y1.DSP_OUTPUT.PATTERN[28]
  DSP48E2_X0Y1.DSP_OUTPUT.PATTERN[29]
  DSP48E2_X0Y1.DSP_OUTPUT.PATTERN[2]
  DSP48E2_X0Y1.DSP_OUTPUT.PATTERN[30]
  DSP48E2_X0Y1.DSP_OUTPUT.PATTERN[31]
  DSP48E2_X0Y1.DSP_OUTPUT.PATTERN[32]
  DSP48E2_X0Y1.DSP_OUTPUT.PATTERN[33]
  DSP48E2_X0Y1.DSP_OUTPUT.PATTERN[34]
  DSP48E2_X0Y1.DSP_OUTPUT.PATTERN[35]
  DSP48E2_X0Y1.DSP_OUTPUT.PATTERN[36]
  DSP48E2_X0Y1.DSP_OUTPUT.PATTERN[37]
  DSP48E2_X0Y1.DSP_OUTPUT.PATTERN[38]
  DSP48E2_X0Y1.DSP_OUTPUT.PATTERN[39]
  DSP48E2_X0Y1.DSP_OUTPUT.PATTERN[3]
  DSP48E2_X0Y1.DSP_OUTPUT.PATTERN[40]
  DSP48E2_X0Y1.DSP_OUTPUT.PATTERN[41]
  DSP48E2_X0Y1.DSP_OUTPUT.PATTERN[42]
  DSP48E2_X0Y1.DSP_OUTPUT.PATTERN[43]
  DSP48E2_X0Y1.DSP_OUTPUT.PATTERN[44]
  DSP48E2_X0Y1.DSP_OUTPUT.PATTERN[45]
  DSP48E2_X0Y1.DSP_OUTPUT.PATTERN[46]
  DSP48E2_X0Y1.DSP_OUTPUT.PATTERN[47]
  DSP48E2_X0Y1.DSP_OUTPUT.PATTERN[4]
  DSP48E2_X0Y1.DSP_OUTPUT.PATTERN[5]
  DSP48E2_X0Y1.DSP_OUTPUT.PATTERN[6]
  DSP48E2_X0Y1.DSP_OUTPUT.PATTERN[7]
  DSP48E2_X0Y1.DSP_OUTPUT.PATTERN[8]
  DSP48E2_X0Y1.DSP_OUTPUT.PATTERN[9]
  DSP48E2_X0Y1.DSP_OUTPUT.PREG=0
  DSP48E2_X0Y1.DSP_OUTPUT.SEL_MASK=C&DSP48E2_X0Y1.DSP_OUTPUT.USE_PATTERN_DETECT=PATDET
  DSP48E2_X0Y1.DSP_OUTPUT.SEL_MASK=ROUNDING_MODE2&DSP48E2_X0Y1.DSP_OUTPUT.USE_PATTERN_DETECT=PATDET
  DSP48E2_X0Y1.DSP_OUTPUT.SEL_PATTERN=C
  DSP48E2_X0Y1.DSP_OUTPUT.USE_PATTERN_DETECT=NO_PATDET
  DSP48E2_X0Y1.DSP_PREADD_DATA.ADREG=0
  DSP48E2_X0Y1.DSP_PREADD_DATA.AMULTSEL=AD
  DSP48E2_X0Y1.DSP_PREADD_DATA.BMULTSEL=AD
  DSP48E2_X0Y1.DSP_PREADD_DATA.DREG=0
  DSP48E2_X0Y1.DSP_PREADD_DATA.INMODEREG=0
  DSP48E2_X0Y1.DSP_PREADD_DATA.PREADDINSEL=B
  DSP48E2_X0Y1.DSP_PREADD_DATA.USE_MULT=NONE
  DSP48E2_X0Y1.DSP_PREADD_DATA.din0_GND=TRUE
  DSP48E2_X0Y1.DSP_PREADD_DATA.din0_VCC=TRUE
  DSP48E2_X0Y1.DSP_PREADD_DATA.din10_GND=TRUE
  DSP48E2_X0Y1.DSP_PREADD_DATA.din10_VCC=TRUE
  DSP48E2_X0Y1.DSP_PREADD_DATA.din11_GND=TRUE
  DSP48E2_X0Y1.DSP_PREADD_DATA.din11_VCC=TRUE
  DSP48E2_X0Y1.DSP_PREADD_DATA.din12_GND=TRUE
  DSP48E2_X0Y1.DSP_PREADD_DATA.din12_VCC=TRUE
  DSP48E2_X0Y1.DSP_PREADD_DATA.din13_GND=TRUE
  DSP48E2_X0Y1.DSP_PREADD_DATA.din14_GND=TRUE
  DSP48E2_X0Y1.DSP_PREADD_DATA.din14_VCC=TRUE
  DSP48E2_X0Y1.DSP_PREADD_DATA.din15_GND=TRUE
  DSP48E2_X0Y1.DSP_PREADD_DATA.din15_VCC=TRUE
  DSP48E2_X0Y1.DSP_PREADD_DATA.din16_GND=TRUE
  DSP48E2_X0Y1.DSP_PREADD_DATA.din16_VCC=TRUE
  DSP48E2_X0Y1.DSP_PREADD_DATA.din17_GND=TRUE
  DSP48E2_X0Y1.DSP_PREADD_DATA.din17_VCC=TRUE
  DSP48E2_X0Y1.DSP_PREADD_DATA.din18_GND=TRUE
  DSP48E2_X0Y1.DSP_PREADD_DATA.din18_VCC=TRUE
  DSP48E2_X0Y1.DSP_PREADD_DATA.din19_GND=TRUE
  DSP48E2_X0Y1.DSP_PREADD_DATA.din19_VCC=TRUE
  DSP48E2_X0Y1.DSP_PREADD_DATA.din1_GND=TRUE
  DSP48E2_X0Y1.DSP_PREADD_DATA.din1_VCC=TRUE
  DSP48E2_X0Y1.DSP_PREADD_DATA.din20_GND=TRUE
  DSP48E2_X0Y1.DSP_PREADD_DATA.din20_VCC=TRUE
  DSP48E2_X0Y1.DSP_PREADD_DATA.din21_GND=TRUE
  DSP48E2_X0Y1.DSP_PREADD_DATA.din21_VCC=TRUE
  DSP48E2_X0Y1.DSP_PREADD_DATA.din22_GND=TRUE
  DSP48E2_X0Y1.DSP_PREADD_DATA.din22_VCC=TRUE
  DSP48E2_X0Y1.DSP_PREADD_DATA.din23_GND=TRUE
  DSP48E2_X0Y1.DSP_PREADD_DATA.din24_GND=TRUE
  DSP48E2_X0Y1.DSP_PREADD_DATA.din24_VCC=TRUE
  DSP48E2_X0Y1.DSP_PREADD_DATA.din25_GND=TRUE
  DSP48E2_X0Y1.DSP_PREADD_DATA.din25_VCC=TRUE
  DSP48E2_X0Y1.DSP_PREADD_DATA.din26_GND=TRUE
  DSP48E2_X0Y1.DSP_PREADD_DATA.din26_VCC=TRUE
  DSP48E2_X0Y1.DSP_PREADD_DATA.din2_GND=TRUE
  DSP48E2_X0Y1.DSP_PREADD_DATA.din2_VCC=TRUE
  DSP48E2_X0Y1.DSP_PREADD_DATA.din3_GND=TRUE
  DSP48E2_X0Y1.DSP_PREADD_DATA.din4_GND=TRUE
  DSP48E2_X0Y1.DSP_PREADD_DATA.din4_VCC=TRUE
  DSP48E2_X0Y1.DSP_PREADD_DATA.din5_GND=TRUE
  DSP48E2_X0Y1.DSP_PREADD_DATA.din5_VCC=TRUE
  DSP48E2_X0Y1.DSP_PREADD_DATA.din6_GND=TRUE
  DSP48E2_X0Y1.DSP_PREADD_DATA.din6_VCC=TRUE
  DSP48E2_X0Y1.DSP_PREADD_DATA.din7_GND=TRUE
  DSP48E2_X0Y1.DSP_PREADD_DATA.din7_VCC=TRUE
  DSP48E2_X0Y1.DSP_PREADD_DATA.din8_GND=TRUE
  DSP48E2_X0Y1.DSP_PREADD_DATA.din8_VCC=TRUE
  DSP48E2_X0Y1.DSP_PREADD_DATA.din9_GND=TRUE
  DSP48E2_X0Y1.DSP_PREADD_DATA.din9_VCC=TRUE
  DSP48E2_X0Y1.RSTA.IS_RSTA_INVERTED[0]=0
  DSP48E2_X0Y1.RSTA.RSTA_LEVEL=1
  DSP48E2_X0Y1.RSTALLCARRYIN.IS_RSTALLCARRYIN_INVERTED[0]=0
  DSP48E2_X0Y1.RSTALLCARRYIN.RSTALLCARRYIN_LEVEL=1
  DSP48E2_X0Y1.RSTALUMODE.IS_RSTALUMODE_INVERTED[0]=0
  DSP48E2_X0Y1.RSTALUMODE.RSTALUMODE_LEVEL=1
  DSP48E2_X0Y1.RSTB.IS_RSTB_INVERTED[0]=0
  DSP48E2_X0Y1.RSTB.RSTB_LEVEL=1
  DSP48E2_X0Y1.RSTC.IS_RSTC_INVERTED[0]=0
  DSP48E2_X0Y1.RSTC.RSTC_LEVEL=1
  DSP48E2_X0Y1.RSTCTRL.IS_RSTCTRL_INVERTED[0]=0
  DSP48E2_X0Y1.RSTCTRL.RSTCTRL_LEVEL=1
  DSP48E2_X0Y1.RSTD.IS_RSTD_INVERTED[0]=0
  DSP48E2_X0Y1.RSTD.RSTD_LEVEL=1
  DSP48E2_X0Y1.RSTINMODE.IS_RSTINMODE_INVERTED[0]=0
  DSP48E2_X0Y1.RSTINMODE.RSTINMODE_LEVEL=1
  DSP48E2_X0Y1.RSTM.IS_RSTM_INVERTED[0]=0
  DSP48E2_X0Y1.RSTM.RSTM_LEVEL=1
  DSP48E2_X0Y1.RSTP.IS_RSTP_INVERTED[0]=0
  DSP48E2_X0Y1.RSTP.RSTP_LEVEL=1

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
     - ``16a3f17b083ccb47``
   * - build/meta/tiles/xcku3p.tsv
     - ``07a4089693824b96``
   * - generic/python/fasmnames.py
     - ``d851851eaa53e122``
   * - models/dsp48e2/mapping/param2feature.py
     - ``79a9941efd72355f``
   * - segbits_dsp.db (bit database)
     - ``8885f9ddf8c3e0ad``
   * - xcku3p/tilegrid.json (tile grid)
     - ``64a4362106b08f15``

