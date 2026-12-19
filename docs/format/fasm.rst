.. SPDX-License-Identifier: Apache-2.0
.. Copyright 2020-2026 F4PGA Authors

====
FASM
====

`FASM`_ (FPGA Assembly) is the line-oriented text format for FPGA
configuration that keeps place-and-route away from the bitstream format:
a line enables features, removing lines, concatenating files or sorting
them preserves validity, and an empty file describes the platform's
*default* bitstream.  This chapter is the FASM **naming layer** of the
prjuray databases: how configuration features map to FASM lines, the
dialect decision for the UltraScale/UltraScale+ vocabulary, and the
bidirectional tooling -- :source:`generic/python/fasmnames.py` (the
library), :source:`generic/python/bit2fasm.py` (disassembly) and
:source:`generic/python/fasm2frames.py` with its library
:source:`generic/python/fasmasm.py` (assembly).

.. _FASM: https://github.com/chipsalliance/fasm

Line shape
==========

One feature per line, in the 7-series convention the flow's decoders
already emit:

::

    <TILE_INSTANCE>.<SITEKEY>.<FEATURE>[address][=value]

* the first token is the tile **instance** -- a key of the die's
  ``tilegrid.json`` (``CLEL_R_X17Y100``); the instance-vs-type split is
  the grid's job, not the name's (the database keys features by tile
  *type*: ``CLEL_R.SLICE_X0Y0....``);
* the next token, when present, is the tile-relative **site key**
  (``SLICE_X0Y0``, ``IOB_X0Y0``, ``RAMB18_X0Y0``): ``features.py``
  defines site keys as relative to the lowest coordinates of
  same-prefix sites in the tile, so no absolute-to-relative translation
  exists or is needed; tile-level features (INT pips, CFG) omit it;
* the rest is the attribute path, verbatim from the segbits database
  (BEL name -> config/mux token -> pin, ``[i]``/``[a:b]`` addresses for
  vectors);
* ``#`` starts a human comment; ``{name="value", ...}`` are machine
  annotations (disassembly uses them for unknown-bit provenance, below).

Examples (the published database's own vocabulary)::

    CLEL_R_X17Y100.SLICE_X0Y0.A5LUT.INIT[11]
    CLEL_R_X17Y100.SLICE_X0Y0.FFMUXB1.SP.D5.OUT1
    CLEL_R_X17Y100.SLICE_X0Y0.BFF.FFORLATCH=LATCH
    BRAM_X2Y0.RAMB18_X0Y0.BELI_FIFO18E2_FIFO18E2.CASCADE_ORDER=F_FIRST
    INT_X0Y42.BOUNCE_E_BLN_13_FT1->INODE_E_5_FT1
    HPIO_L_X0Y120.IOB_X0Y0.IBUFCTRL.IO_TYPE=INPUT&IOB_X0Y22.TYPE.HPIOB_S

Comparison with the 7-series convention
=======================================

The line shape carries over from prjxray (7-series) unchanged; the
vocabulary underneath it is UltraScale(+) naming:

.. list-table::
   :header-rows: 1
   :widths: 22 39 39

   * - Aspect
     - 7-series (prjxray)
     - UltraScale/UltraScale+ (this project)
   * - Tile types
     - ``CLBLL_L/CLBLL_R/CLBLM_L/CLBLM_R``, ``LIOB33``, ``INT_L``
     - ``CLEL_L/CLEL_R/CLEM/CLEM_R``, ``BRAM``, ``DSP``,
       ``URAM_URAM_FT``, ``GTY_R``, ``HPIO_L``, ``XIPHY_BYTE_L``,
       ``INT``, ``CMAC``
   * - Site keys
     - one coordinate often omitted (``SLICEL_X0``, ``IOB_Y0``)
     - both dimensions, tile-relative (``SLICE_X0Y0``, ``IOB_X0Y0``);
       US+ CLE tiles are single-site (DS890: one slice per CLB)
   * - BEL vocabulary
     - ``ALUT/A6LUT``, ``AFF``, ``F7AMUX``-style muxes, ``RAMB32``
     - ``A5LUT..H6LUT`` (8 LUTs), ``AFF/BFF..`` (16 FFs),
       ``FFMUX*/OUTMUX*``, ``RAMB18``, ``DSP48E2``, ``URAM288``
   * - Routing pips
     - dot-separated ``dest.src`` -- FASM-clean *by construction*
     - ``<wire0>-><wire1>`` / ``<->`` bidirectional (not clean)
   * - BEL configuration
     - enumerated tokens as trailing tokens
     - ``<BEL>.<CFG>=<value>`` (``=`` inside the name)
   * - Default bitstream
     - all-zero; per-part ``required_features.fasm``
     - **non-zero**: ``defaults_<type>.db`` per tile type (see below);
       the ``required_features`` equivalent is derived from the per-die
       ``baseline_crc.bit`` (the Assembly section's export)
   * - Cross-tile effects
     - STEPDOWN / PUDC_B assembler hacks
     - none at the name level
   * - Frames
     - 101 words, 7-bit minor, half bit in FAR
     - 93 words (US+), 8-bit minor, no half bit
       (:data:`generic.python.bitstream.ARCHES`)

US+ vocabulary classes (measured)
=================================

A scan of all 206,527 feature lines of the published database
(``database/prjuray-db-ultrascaleplus``, 2026-12-17) against the real
chipsalliance/fasm grammar (``Identifier = [a-zA-Z][0-9a-zA-Z_]*``,
trailing ``[i]``/``[i:j]`` as FASM address syntax):

.. list-table::
   :header-rows: 1
   :widths: 40 16 44

   * - Class (first-match priority)
     - Lines
     - Example
   * - grammar-clean
     - 130,838 (63.4%)
     - ``SLICE_X0Y0.A5LUT.INIT[11]``
   * - ``&`` conjunctions
     - 4,493
     - ``FFORLATCH=LATCH&...FFMUXB1.SP.XORIN.OUT1``
   * - ``=`` inside names
     - 61,549
     - ``IOB_X0Y0.IBUFCTRL.IO_TYPE=INPUT``
   * - ``->`` / ``<->`` pips
     - 9,647
     - ``BOUNCE_E_BLN_13_FT1->INODE_E_5_FT1``

The rows partition the database exactly (priority clean, then ``&``,
``=``, ``->``; every unclean name contains one of the three).  Two
more dirty classes are *containment* subsets of the ``=`` row --
every name they occur in also contains ``=`` -- so they are noted,
not tabled: ``@`` conditioning in 26,973 names
(``...INIT[0]@RX_DATA_WIDTH=8``) and Verilog values with ``'`` in
5,784 names (``AXISTEN_IF_WIDTH=2'h0``).  Numeric values inside
names (frequency settings like ``RX_REFCLK_FREQUENCY=934.358000``)
are counted by the ``=`` row; the draft scan's separate
"digit-start token" figure was not reproducible under any stated
rule and is dropped.  Zero-bit features: none; neg-only (``!``-bit)
features: 57.  The 7-series vocabulary avoided all of this by
construction; the generic flow's names mirror Vivado's own
property/routing naming instead, and the old 2020 prjuray-db used
clean names instead (pips as dot-separated ``dest.src`` with zero
``->``, no ``=`` in its ``segbits_clel_l.db``) -- see
:doc:`/methodology/bit_database` for the database format itself.

Dialect decision: raw-name canonical text
=========================================

**FASM text uses the database feature names verbatim** (the *raw
dialect*).  The clean 63.4% subset is additionally standard-grammar
compatible as-is (test-enforced); the dirty 36.6% is the documented
dialect, not an error state.  Rationale:

* **bijective and lossless** -- no transformation layer, no escape
  bugs, ``parse(emit(x)) == x`` over the whole vocabulary (gated by
  :source:`tests/test_fasmnames.py`);
* **non-invasive** -- renaming the database to the old prjuray-db's
  clean conventions would touch ``mkdb`` / ``check`` / ``muxgroups`` /
  ``xcheck_prjxray`` and break compatibility with existing consumers
  that read segbits names directly (e.g. reticle's ``uray`` module);
* **no ecosystem fork** -- extending the grammar fragments
  chipsalliance/fasm, which is upstream F4PGA-owned;
* the forward-compatibility proof is the clean-subset grammar gate: if
  the ecosystem ever converges on standard-grammar names, the clean
  subset already parses and the escape map (below) covers the rest.

The decision follows the disassembly use case: issue
`f4pga/prjuray#24`_ asked for a ``bit2fasm`` view that keeps US+
default-set bits out of the text -- readability of *design* features,
not grammar purity of default bits.

.. _f4pga/prjuray#24: https://github.com/f4pga/prjuray/issues/24

The escaped view (``--standard``)
=================================

Optional, for consumers that need standard-grammar text: every dirty
character becomes a letter/underscore token (``fasmnames.escape_name``
/ ``unescape_name``):

.. list-table::
   :header-rows: 1
   :widths: 30 70

   * - Raw
     - Escaped token
   * - ``=``
     - ``_EQS_``
   * - ``&``
     - ``_AMP_``
   * - ``@``
     - ``_AT_``
   * - ``->``
     - ``_TOS_``
   * - ``<->``
     - ``_BTO_``
   * - ``'``
     - ``_QS_``
   * - ``.`` inside a value (after the first ``=``)
     - ``_DOT_`` (``VCCO=3.3`` -> ``VCCO_EQS_3_DOT_3``)

The tokens are the F4PGA-issue-era recommendations with three
replacements forced by the measured vocabulary: ``_EQ_`` / ``_TO_`` /
``_Q_`` occur *literally* in published names
(``..._COR_EQ_EN``, ``PD_TRANS_TIME_TO_P2``,
``..._Q_LOOP_RST_CFG`` -- the injectivity gate caught all three, so
the map uses the collision-free ``_EQS_`` / ``_TOS_`` / ``_QS_``).
The other four tokens are used as recommended, verified free of both
literal occurrences and straddle risks.

Structural dots (token separators) stay.  The map is **injective**: no
two database names share an escaped form, and every name round-trips
-- asserted by test over the whole in-repo database, so every DB
refresh re-proves it (a refresh that introduces a literal token fails
the gate).  The escaped view guarantees lossless round-trip, not 100%
grammar cleanliness: characters outside the map remain -- mid-name
brackets (50,584 of the published names, ``INIT[0]@RX_DATA_WIDTH=8``
escaping to ``INIT[0]_AT_...``) and the lone ``-`` of two negative
values (``CLKOUT0_PHASE=-90.000000``); no digit-start token survives
the map (value digits glue after ``_EQS_``, value dots become
``_DOT_``).  So ``--standard`` is 75.5% grammar-clean on the published
vocabulary (the clean 63.4% is clean as-is) -- best-effort standard
text, and it stays optional until an external US+ FASM consumer
exists (none does today -- the nextpnr forks are 7-series-only or
RapidWright-based).

Conditional (``&``) and (``@``) names are **atomic features**: one
FASM line, one opaque token.  Decomposing a conjunction cover
(``A&B`` observed as one bit pattern) into two lines would change the
bit-level semantics (the union of the set bits can exceed the
conjunction's) and break round-trip identity; the mux-group derivation
already treats ``&`` features as ``conditional_features``, never
grouped.

``=value`` sugar is **only** for clean token/vector cases (the
``INIT[a:b] = <verilog value>`` expansion); a database name with an
embedded ``=`` (``IO_TYPE=INPUT``) is name text, never a value
assignment.  The parser's single split: a bracketed address followed by
a pure FASM value -- which also covers the database's zero-bit names
``<CFG>[i]=0`` ("bit *i* is 0" features; they round-trip identically,
and an assembler must treat them as feature names, not FASM no-ops).

Defaults and baseline semantics
===============================

US+ default bitstreams are **not zero**: ``defaults_<type>.db`` lists
the bits set in every unused tile instance (US+ powers unused LUTs to
INIT=all-ones by default -- issue `f4pga/prjuray#24`_).  Consequences
for the FASM text:

* the fasm-spec "empty file -> platform default bitstream" maps to
  "the ``defaults_*.db`` of every tile in the die's tilegrid";
* **FASM text carries design features only; defaults live out of
  band** in the database.  A full-die FASM with defaults materialized
  in the text would be enormous; keeping them out keeps FASM
  design-sized (and is what makes the text readable);
* ``bit2fasm --skip-defaults`` implements issue #24's view with a
  precise rule: **default bits are omitted from the *set accounting*
  (the report's set-bit counts), features are never omitted** -- every
  decoded feature line stays in the text whatever its bits are;
* the assembler materializes the defaults per bit, below any feature
  (the Assembly section below): feature-set > feature-clear > default,
  a conflict is two *features* disagreeing on a physical bit, and a
  feature's explicit clear of a default bit is the issue #24 rule --
  never a conflict.

The per-die ``baseline_crc.bit`` (Vivado's empty-design stream, which
:mod:`generic.python.designdata` reads) is the empirical source of the
``required_features.fasm`` equivalent for US+ -- exported by
:source:`generic/python/export_required_features.py` (Assembly below).

Vector sugar
============

``INIT[63:32] = 32'h00000000`` is sugar the canonical form expands to
per-bit features.  The US+ segbits database is *already* per-bit (one
line per ``INIT[i]``), so FASM vectors map 1:1 onto database lines with
no loss; the disassembly emits the per-bit form.

Two corners where the assembler deliberately diverges from the
library, both loud.  ``X[0]=1`` (and a bare ``X[0]``) folds to the
value-less feature ``X`` in chipsalliance/fasm (``canonical_features``'
``start == 0`` branch); the raw dialect instead resolves ``X[0]=1`` as
the database key ``X[0]`` and fails as an unknown feature when no such
name exists -- database names are keys, period, and the assembler
honors that.  And the assembler normalizes a reversed range
(``[32:63]`` via min/max) where the library would reject it (its
``end >= start`` assert) -- a permissive superset that never bites on
real data (database names are MSB-first).

Unknown-bit annotations
=======================

Disassembly annotates undocumented bits as annotation-only lines, in
the prjxray ``fasm_disassembler`` style (its ``unknown_bit`` /
``unknown_segment`` / ``unknown_segbit`` annotations become one
``unknown_bit`` annotation here, naming the region-relative bit and
its owning tile instance)::

    {unknown_bit="CLEL_L_X0Y0.13_005"}

(``<tile instance>.<frame>_<bit>``, the ``<frame>_<bit>`` names being
the region-relative bit names of :mod:`generic.python.regionmap`).  A
tile with more than one region (block RAM: routing and contents) names
the region index when it is not the first, and a set bit that lies in
no tile region is written with its physical position::

    {unknown_bit="BRAM_X5Y10.03_120", region="1"}
    {unowned_bit="0x00000107 90 3"}

(``0x<frame address> <word> <bit>``).  Assembly sets these bits again,
so they take part in the round trip.

A bitstream can also lack a bit the assembly would set: the default of
an unused tile that this design's bitstream does not carry, with no
feature that clears it.  ``bit2fasm --exact`` assembles its own output,
compares it with the input and adds one annotation per difference::

    {clear_bit="0x00000200 4 0"}

so that ``fasm2frames`` reproduces the input bit for bit.  The count of
``clear_bit`` lines measures what the database cannot yet explain as
features.
Annotation lines enable nothing; they carry provenance for the
database's coverage gaps (UltraScale dies carry thousands -- see the
root README's completeness table).

Comments
========

``#`` runs to end of line; comment-only lines enable nothing.  A
comment never appears inside an annotation value.

Assembly
========

:source:`generic/python/fasm2frames.py` (library
:source:`generic/python/fasmasm.py`) is the inverse direction: FASM
text -> per-feature bit assignments -> frames.  The semantics the
assembler implements, in resolution order:

* **resolution**: the tile instance keys the die's ``tilegrid.json``,
  the DB key is ``<tile type>.<tail>`` searched in the type's region
  files.  Unknown tiles and features are collected and reported
  together, then the run fails (prjxray's missing_features pattern).
* **the ``[i]=0`` caveat**: a line is resolved by reconstruction --
  the as-written text first.  A parsed address+value that came from a
  DB name (``COMMON_N_DESTS[0]=0``) therefore resolves as that
  feature KEY, never as FASM value semantics.  An explicit 0 that
  matches no DB name is the FASM no-op ("an explicit 0 has no effect
  on the bitstream output") -- counted in the report, never silent.
* **vector sugar**: ``[a:b]=value`` expands per bit -- value bit k
  belongs to address ``lo+k``, the chipsalliance/fasm
  ``canonical_features`` rule; a value-less range enables only its
  lowest address (the library's value-1 rule); a value wider than
  its address is an error.  The US+ segbits database is already
  per-bit, so the expansion maps 1:1 onto DB lines with no loss.
* **defaults materialization**: every region's ``defaults_<type>.db``
  bits are set unless a feature assigns that bit -- feature-set >
  feature-clear > default (the spec 7-Q9 three-way ordering), so a
  feature's explicit clear of a default bit is the issue
  `f4pga/prjuray#24`_ rule, not a conflict.  Shared regions (two tile
  types slicing one frame column) use the every-owner rule of the
  ``--skip-defaults`` accounting: a default bit materializes only when
  EVERY owning region's type lists it.
* **conflicts**: two *features* disagreeing on one physical bit (one
  sets, one clears) is a hard error, batch-reported like the unknowns
  (the ``FasmInconsistentBits`` analogue, defaults-aware).
* **mux rejection**: ``--muxgroups DIR`` runs
  :func:`generic.python.muxgroups.check_fasm` over the resolved lines
  before writing; violations abort the assembly (exit 1, check.py's
  exit-1 semantics) -- the Stage 3B semantic validator gate.
* **site keys**: a site key the inventory does not know is a WARNING,
  never a failure (segbits prove only exercised keys; ``--sitetypes``
  extends the inventory with the ``dump_sitetypes.tcl`` dump).
* **required_features**: ``--required FILE`` (or the per-die
  ``required_features.fasm`` auto-discovered in the die directory)
  injects always-on feature lines; the raw-bits sidecar
  ``required_bits_<die>.txt`` (one ``0x<far> <word> <bit>`` line per
  baseline bit no feature explains -- the export's honest residue) is
  applied as an extra defaults-like layer below features.  A sidecar
  location outside every tile region (a tileless-row baseline bit,
  which only the sidecar can carry, or a stale sidecar) is written
  as-is and flagged by the run's report with counts and examples --
  the per-region census cannot see it.
* **output**: ``.frm`` text in prjxray's convention
  (``0x<addr> <w0>,...,<w92>`` at the architecture's word count) and
  an optional ``.npz`` in the bits.npz design-directory shape
  (far/word/bit, readable back through ``check.py --designs``).  The
  default zero-fills every frame of the frame order -- the tilegrid
  coverage in published-DB mode, the device frame list in build-tree
  mode; ``--sparse`` keeps only frames with set bits.
* **gate accounting**: ``--baseline`` the G5-3 residual accounting
  (ECC-masked baseline coverage); ``--census`` the G5-4 per-region
  exact set equality -- the report carries the machine-readable
  per-region table (the gate's evidence) plus two visibility
  counters: sidecar bits outside every region (above) and shared bits
  default for some owners only -- the every-owner loss class that
  disassembly's any-owner rule would document without a feature line
  (zero on every published die at 5B review; a DB-refresh watch item
  for G5-2).
* **filters**: ``--tile-type`` / ``--roi-x1..y2`` drop lines like
  bit2fasm's reading filters (dropped lines are counted in the
  report; defaults still materialize die-wide).  ROI frame-set
  restriction is the deferred 5C piece.
* ``--standard`` accepts the escaped view: every line is unescaped
  (``fasmnames.unescape_name``) before parsing.

Round-trip identity (frames -> FASM -> frames, bit-exact) is the
acceptance property; its unit-level proof is
:source:`tests/test_fasm2frames.py` (undocumented and unowned bits
ride along as annotations, so gaps in the database do not break it).

Reserved vocabulary: empty tile types
=====================================

``segbits_dsp.db`` and ``segbits_cmac.db`` are empty (0 bytes) in the
published snapshot -- an empty file means "tile type with no bits
explained yet", not "no such features".  FASM names for DSP48E2 and
CMAC are **reserved vocabulary, pending documentation**: the flow
generates DSP48E2 designs, but the published snapshot predates their
correlation.  Tools degrade gracefully (``dbquery.py types`` reports
empty types as coverage gaps; ``bit2fasm`` simply never emits their
lines), and the naming doc lists them here so a future DB refresh is
the only change needed.

Tooling
=======

* :source:`generic/python/bit2fasm.py` -- ``.bit``/``.bin`` or design
  directories -> canonical FASM, with ``--report`` (per-tile-type
  set/feature/undocumented counts, check.py's numbers), the
  unknown-bit annotations, ``--skip-defaults``, ``--standard``,
  ``--tile-type`` / ``--roi-x1..y2`` reading filters and an optional
  ``--muxgroups`` pass (the Stage 3B semantic validator; violations
  exit non-zero, check.py's semantics).  Two input
  modes: build-tree (``--die`` of the die registry, check.py's
  plumbing) and published-DB (``--db`` at a database checkout, e.g.
  ``database/prjuray-db-ultrascaleplus``; the frame order then comes
  from the input's own explicit addresses, so the bitstream must be a
  full one -- every frame in device order, as Vivado writes it; a
  stream that skips or reorders frames inside a tile's frame column
  is rejected rather than mis-decoded).
* :source:`generic/python/fasm2frames.py` +
  :source:`generic/python/fasmasm.py` -- FASM text -> frames (the
  Assembly section above): the ``[i]=0`` key resolution, range
  expansion, defaults materialization with the every-owner rule,
  defaults-aware conflict rejection, the mux-group gate, the
  required_features + raw-bits sidecar injection, ``.frm``/``.npz``
  output, ``--sparse``, the reading filters and the ``--baseline`` /
  ``--census`` gate accounting (G5-3/G5-4).  Same two input modes;
  the frame order is the die baseline's (build-tree) or synthesized
  from the tilegrid's region bases (published-DB).
* :source:`generic/python/export_required_features.py` -- the
  per-die ``required_features.fasm`` + ``required_bits_<die>.txt``
  raw-bits sidecar from the die baseline (build-tree mode; staged by
  ``export_db.sh`` when present).
* :source:`generic/python/fasmnames.py` -- the library: line parser /
  emitter / canonical form, the escape map, tilegrid + site-key + DB-key
  resolution, and the import-guarded chipsalliance/fasm cross-check.
* ``check.py --bit --fasm`` remains the first-input-only decode inside
  the coverage checker; ``bit2fasm`` generalizes it per input.

See Also
========

* :doc:`/format/frames` -- frame layout and FAR addressing
* :doc:`/format/bitstream_container` -- the ``.bit`` container
* :doc:`/methodology/bit_database` -- the segbits database format
* :source:`generic/python/check.py`, :source:`generic/python/mkdb.py`