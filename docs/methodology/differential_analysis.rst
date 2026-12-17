.. SPDX-License-Identifier: Apache-2.0
.. Copyright 2020-2026 F4PGA Authors

===========================
Differential Analysis
===========================

The differential-analysis engine is the heart of the documentation
methodology: it generates random designs, runs Vivado, and correlates the
design *features* with the *bits* of the resulting bitstreams.

Design generation
=================

:source:`generic/python/gen_design.py` generates random designs with:

* random logic clusters
* 1-4 random hard site types
* (mostly) random I/O
* random primitive parameters

Hard blocks whose random parameters rarely survive place-and-route have their
own recipes (``HARD_RECIPES``): MMCM/PLL (legal counter settings), GT quads
(reference clock buffers, common block, serial pads), configuration primitives
(a random subset per design), and native-mode I/O (bitslices with
BITSLICE_CONTROL, TX_BITSLICE_TRI, RIU_OR, PLL).

``PARAM_FIXUPS`` restricts random parameters of primitives with interdependent
parameters (e.g. SERDES widths) to legal combinations.

Feature extraction
==================

:source:`generic/tcl/dump_features.tcl` dumps, for a routed design, every used
PIP, every used site PIP, and the *physical* configuration of every used BEL
(Vivado's ``CONFIG.*`` BEL properties).  :source:`generic/python/features.py`
turns these into per-tile feature names::

    <wire0>-><wire1>                   routing PIP
    <wire0><-><wire1>                  bidirectional PIP
    <SITE>.TYPE.<site type>            site in use with this site type
    <SITE>.<BEL>.SP.<from>.<to>        routing BEL input selection
    <SITE>.<BEL>.<CFG>=<value>         enumerated BEL configuration
    <SITE>.<BEL>.<CFG>[i]              bit i of a vector BEL configuration
    <SITE>.<BEL>.INIT[i]               LUT truth table bit

Correlation (mkdb.py)
=====================

:source:`generic/python/mkdb.py` correlates the feature sets with the bit sets
of the bitstreams (via :mod:`generic.python.regionmap` for fast die-bit-id →
tile-region mapping).  The correlation engine (``mkdb.correlate``) finds, for
each feature, the bits it consistently sets, and records default-clear (``!``)
bits.  Outputs ``segbits_<tiletype>.db`` and ``defaults_<tiletype>.db``.

Running designs
===============

:source:`generic/python/run_designs.py --die <dies> --tag <tag> --seeds <a:b>
--jobs <n>` runs seeds in parallel.  Throughput options:

* ``--reuse N``: one Vivado process runs up to N designs of a die in turn.
* ``--threads T``: Vivado ``general.maxThreads``.

Memory: always run through :source:`generic/vrun.sh <name> <MemoryMax>
<command...>`, which caps each job in its own systemd scope.  Size ``--jobs``
from measured peaks: ``jobs ≈ cap / (peak × 1.2)``.

Validation
==========

The resulting databases are checked against **held-out designs** that were not
used to build them (:source:`generic/python/check.py`).  A set bit is
*undocumented* when no feature of that design explains it.  The CI regression
(:source:`generic/ci.sh`) runs a minute-or-two check on three test dies
(xa7s15, xazu1eg, xcku025) against golden summaries.

Gate **G5-bitfiltrator** (external validation of the CLE/BRAM segbits):
:source:`generic/python/bitfiltrator_xcheck.py` compares the published
LUT/FF/BRAM INIT positions against the independently published bitfiltrator
tables (EPFL VLSC, MIT), classifying unnamed positions as default-classified
or truly missing.

Cross-check against prjxray-db
==============================

:source:`generic/python/xcheck_prjxray.py` compares the Series7 results with a
prjxray-db checkout (tile grids, segbits, feature correspondences).  For
UltraScale(+), ``--arch UltraScalePlus`` compares against a prjuray-db
checkout.

See Also
========

* :doc:`/methodology/index` — methodology overview
* :doc:`/methodology/bit_database` — output format
* :source:`generic/README.md` — full flow documentation