# Copyright 2020-2026 F4PGA Authors
# SPDX-License-Identifier: Apache-2.0
"""The reconciled DSP census — reference counts for the generated
pages and the G6-8 cross-check.

Provenance (census investigation, 2026-12-17; artifacts in the
investigation report):

* ``tilegrid.json`` and ``build/meta/tiles/<die>.tsv`` agree
  **type-exact**: 912 ``DSP`` tiles on the kintexuplus die.  The
  retracted "1,007 DSP tiles" figure was a ``^DSP`` prefix-grep
  artifact: 912 ``DSP`` + 57 ``DSP_RBRK`` + 19 ``DSP_TERM_T`` + 19
  ``DSP_TERM_B`` site-less scaffolding tiles.
* Every ``DSP`` tile carries two ``DSP48E2`` sites (TSV site column,
  ``dump_types.tcl`` nsites=2) -> 1,824 sites die-physical.
* "DSP slice" = one ``DSP48E2`` site (UG579 titles the primitive
  "UltraScale Architecture DSP48E2 Slice"; KU5P = 912 x 2 exactly).
* DS890 v4.1.1 Table 7 (= the Vivado ``DSP`` part property in
  ``build/meta/part_resources.txt``, column-for-column): KU5P enables
  all 1,824 slices (100%); KU3P enables 1,368 (75%) of the same die.
  Enablement granularity (per-site scatter) is not published; the
  "1,368 = 684 two-site tiles" reading is an unverified interpretation
  and is deliberately NOT asserted anywhere.
* mkdb samples the 912 tilegrid regions per design; gen_design draws
  from the full 1,824-site pool targeting max-enablement (xcku5p)
  parts.

If a re-dump legitimately changes a count, this module is updated in
the same reviewed commit as the tree change — the G6-8 gate fails
until it is (counts agree or the disagreement is recorded here).
"""

# Per-die reconciled counts.  ``enabled`` maps each Vivado device of
# the die group to its DS890 Table 7 slice count (= enabled sites).
RECONCILED = {
    "xcku3p": {
        "tiles": 912,
        "sites_per_tile": 2,
        "sites": 1824,
        "enabled": (("xcku5p", 1824), ("xcku3p", 1368)),
    },
}

# Per-die census footnote (the page renders it under the census
# table).  Numbers here quote RECONCILED — tests/test_docgen.py pins
# the two together so the footnote cannot resurrect the retracted
# figures silently.
DIE_NOTE = {
    "xcku3p": (
        "The die group ``xcku3p`` covers the two Vivado devices that "
        "share this tile grid (``die_groups.json``); the die directory "
        "is named for its representative device.  The tiles TSV and "
        "tilegrid enumerate the full die: 912 ``DSP`` tiles, each with "
        "two ``DSP48E2`` sites (1,824 sites), plus 95 site-less "
        "``DSP_RBRK``/``DSP_TERM_*`` scaffolding tiles that carry no "
        "sites and no config bits (excluded from all counts; a ``^DSP`` "
        "prefix grep over-counts them as 1,007 \"DSP tiles\").  "
        "Per-part enablement (DS890 Table 7, matching the Vivado "
        "``DSP`` part property): ``xcku5p`` enables all 1,824 DSP "
        "slices; ``xcku3p`` enables 1,368 (75%).  \"DSP slice\" = one "
        "``DSP48E2`` site (UG579).  Design generation draws from the "
        "full 1,824-site pool and targets max-enablement (``xcku5p``) "
        "parts; bit-database sampling walks the 912 tilegrid regions "
        "per design."),
}