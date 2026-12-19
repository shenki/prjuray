.. SPDX-License-Identifier: Apache-2.0
.. Copyright 2020-2026 F4PGA Authors

==========
Primitives
==========

This chapter documents the programmable primitives of the
UltraScale / UltraScale+ fabric: one page per primitive, carrying its
port and parameter surface, the configuration-bit tables generated
from the bit database, the canonical FASM vocabulary for its site, the
citations behind every name, and diagram slots for the block-level
figures.  The pages complement the hand-written
:doc:`/methodology/index` chapters — the methodology explains *how*
the database is mined; this chapter is the *reference* the mined
database speaks.

.. toctree::
   :maxdepth: 1

   dsp48e2

Status: the **DSP48E2** page is the pilot (the umbrella requirement's
unit: human explanation + auto-generated config-bit tables + FASM
features + UG citations + diagram slots).  CLE / BRAM / CMAC primitive
pages and the per-tile-type pages (the site-inventory view a
nextpnr/VTR porter opens first) follow the same generator; the page
spec for each new primitive is data plus a small spec module, not a
new renderer.

How these pages are generated
=============================

The generated RST in this chapter is a **committed artifact**, like
the databases themselves: ``build-docs.sh`` and readthedocs build the
committed tree and never run the generator.  Regeneration is a
dev-side step whose diff rides in the same PR as the database change
that caused it:

.. list-table::
   :header-rows: 1
   :widths: 30 70

   * - Step
     - Command / location
   * - Regenerate
     - ``python3 generic/python/docgen/run_docgen.py`` (see
       :source:`generic/python/docgen/README.md`)
   * - Inputs
     - ``segbits_<type>.db`` (published tree first, build trees as
       fallback), ``build/meta/prims`` + ``build/meta/tiles`` dumps,
       the per-die ``tilegrid.json``, and
       :source:`models/dsp48e2/mapping/param2feature.py` — imported
       live, never forked, so the docs and the model cannot drift
   * - Provenance
     - every page footer hashes its inputs (sha256); the tree
       consumed is recorded in ``build/docgen-manifest.json`` (build
       state, gitignored).  Resolved inputs are recorded by content
       hash, not tree path, so byte-identical trees render
       byte-identical pages
   * - Determinism
     - no timestamps, no host paths, no randomness: the only
       variable content is the input hashes — a DB refresh changes a
       hash, which changes the footer, which is the reviewer's drift
       signal

The G6-docs gate
================

:source:`generic/python/docgen/gates.py` is the gate core (no
Vivado), run by :source:`generic/ci.sh` before the die loop:

.. list-table::
   :header-rows: 1
   :widths: 18 82

   * - Check
     - Rule
   * - G6-1 name resolution
     - every DB name appears on its page as a canonical FASM line and
       round-trips ``fasmnames.parse_line`` / ``emit_line``
   * - G6-2 param coverage
     - every oracle parameter has a table row on its primitive page
   * - G6-3 value-domain agreement
     - every valued DB feature lies in the oracle's value domain
   * - G6-4 drift
     - regenerate -> ``git diff --exit-code`` semantics: the
       committed RST must equal the generator output.  The published
       tree is consumed when its fill is present; build trees are the
       fallback; a checkout with neither records an explicit skip
       (``build/`` is gitignored) rather than failing
   * - G6-6 prose budget
     - the ``TODO(prose)`` slot count never grows past the recorded
       budget without a reviewed spec change
   * - G6-7 link check
     - external links resolve; ``TODO(link)`` placeholders are
       tolerated until pinned
   * - G6-8 census cross-check
     - tilegrid / tiles-TSV type-exact counts agree with the
       reconciled reference counts in
       :source:`generic/python/docgen/census.py`

G6-5 (``sphinx-build -W`` over the chapter) is the docs build itself
(:source:`build-docs.sh` / :source:`Containerfile.docs`), not part of
the gate core.

Prose slots
===========

Generated sections never contain prose the generator invented.
Explanatory paragraphs are either generated from data with a cited
source or marked ``.. TODO(prose):`` — the honest boundary of what
machines may write here.  The pilot carries six slots (page overview,
diagram caption, port-group mapping, legality rules, the four-layer
config story, citation audit); they are the documentation-sprint
backlog, and the prose-budget gate counts them so the chapter cannot
silently grow invented prose or drop a section.