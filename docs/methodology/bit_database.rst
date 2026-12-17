.. SPDX-License-Identifier: Apache-2.0
.. Copyright 2020-2026 F4PGA Authors

=========================
Bit Database (Segbits)
=========================

The bit database records, for each tile type, which configuration bits belong
to which named feature.  It is the central documentation artefact and the
input to downstream tools (nextpnr, VTR, F4PGA flows).  The feature names
are also the FASM naming layer -- the interchange text format and the
bidirectional tooling on top of these names are specified in
:doc:`/format/fasm`.

File formats
============

All files live under ``build/db/<arch>/`` (or an exported ``database/generic/``
tree).  Bits are named ``<frame>_<bit>`` where *frame* is the minor within the
region's frame column and *bit* is the offset from the region's first bit.  For
region ``k > 0`` of a tile, the file name gets a ``.k`` suffix.

segbits_&lt;type&gt;.db
    One line per feature::

        <TYPE>.<feature> <bit> ... !<bit> ...

    where bare bits are *set* by the feature and ``!``-prefixed bits are
    *default-clear* bits it requires to be zero.  Example::

        CLB.SLICE_X0.AFF.DMUX.CY 38_00 !38_01

defaults_&lt;type&gt;.db
    Bits set in every unused instance of the tile type::

        <bit>

segbits_opt_&lt;type&gt;.db
    Configuration-frame bits that depend on ``BITSTREAM.*`` options
    (unused pin pulls, config pin pulls, etc.), named
    ``<TYPE>.BITSTREAM.<option>=<value>``.

registers.db / registers.txt
    Configuration-register settings: ``<option>=<value> <REG>#<n>:<bit> ...``
    (register name, n-th write of that register in the bitstream).  Produced
    by :source:`generic/python/regdb.py`.

tilegrid.json / colmap.json
    Per-die tile grid and frame-column map (see :doc:`/methodology/tile_grid`).

tile_type_&lt;type&gt;.json / tileconn.json
    Tile connectivity, produced by :source:`generic/python/export_connectivity.py`
    from :source:`generic/tcl/dump_connectivity.tcl` dumps (run on a Vivado
    machine by :source:`generic/dump_connectivity.sh`): per tile type the wire /
    PIP graph and the site-pin to wire mapping, plus the inter-tile
    connectivity, in the prjxray-db schema read by the nextpnr-xilinx chipdb
    generators.  Published next to the segbits database (per-die copies in
    the die directories, together with a nextpnr-shape
    ``tilegrid_nextpnr.json`` adapter).

site_type_&lt;type&gt;.json / wire_intents.json
    BEL / site-type definitions, produced by
    :source:`generic/python/export_sitetypes.py` from
    :source:`generic/tcl/dump_sitetypes.tcl` dumps (run by
    :source:`generic/dump_sitetypes.sh`): per site type the site pins
    (direction), intra-site site PIPs, the BEL list (type, routing,
    pins) in the prjxray-db schema, plus the additive ``bels`` /
    ``alternate_types`` fields.  Published flat at family level.
    **Warning:** these are prjxray-schema site files, *not* the
    nextpnr ``--metadata`` site_type format -- a second, incompatible
    schema of the same file name exists (its site-wire names and BEL
    type taxonomy are modelling choices, not Vivado properties);
    feeding these files to a metadata consumer crashes its reader.
    ``wire_intents.json`` is a scaffold: the full nextpnr intent table
    with empty tiles (every wire resolves to ``GENERIC``).

muxgroup_&lt;type&gt;.json
    Input-mux groups (mutual exclusion over one multiplexer's
    configuration bits), produced by
    :source:`generic/python/export_muxgroups.py` from the segbits
    database's SP-feature correlations -- no new fuzzing: the feature
    names ``<SITE>.<BEL>.SP.<input>.<output>`` already encode the mux
    structure.  Per tile type, every routing-BEL output mux with its
    inputs and the bits each input selects (``set`` / ``clear`` lists
    copied verbatim from the segbits lines, ``!`` bits -> ``clear``;
    multi-site tile types carry an additive ``instance_bits`` map with
    every contributing site instance's own bits -- the canonical lists
    are one instance's record per input), the ``encoding`` derived from
    the design corpus (``one_hot`` / ``encoded`` / ``mixed`` /
    ``unknown`` -- never assumed; ``encoded`` / ``mixed`` do not
    license simultaneous selection, the exclusion contract is complete
    only for ``one_hot``) and the ``parked`` flag for the INT
    interconnect muxes whose "no input selected" state is legal.
    Contract: at most one input of a group may be selected per site
    instance; :source:`generic/python/check.py`
    ``--muxgroups`` flags violations in decoded bitstreams (pilot gate
    G3-6, corpus validation is pilot-day work -- it needs
    ``run_designs.py`` designs; the full violation list goes to a
    ``.violations.txt`` sidecar of the export report).  Published flat
    at family level; the file names are never ``mask_*.db`` (that name
    means tile bit-ownership in this ecosystem).

package_pins.csv
    The package-pin map, produced by
    :source:`generic/python/export_packagepins.py` from
    :source:`generic/tcl/dump_packagepins.tcl` dumps (run by
    :source:`generic/dump_packagepins.sh`): the prjxray-db schema
    ``pin, bank, site, tile, pin_function`` -- one row per
    site-mapped package pin, natural-sorted by pin name.  One Vivado
    run per (device, package): the speed / temperature grade does not
    change the file, so every part of a group gets the same CSV.
    Pins the object model does not map to a site (the
    ``fuzzers/005-pins`` skip case -- the old prjuray-db silently
    dropped its fabric-GT rows this way) are excluded from the CSV
    and counted in the export report.  Published per part directory
    (``<die>/<part>/package_pins.csv`` -- the prjxray-db
    per-device-directory convention nested under the die directories).

Documentation model
===================

A set bit is *documented* when it is a default bit of its tile type, or one of
the bits of a database feature whose bits all match (set bits set, ``!`` bits
clear).  Bits in regions shared by several tiles are documented if any owner
documents them.

ECC bits are frame ECC (recomputed from frame contents) and are **not** part of
any tile — they are excluded via :func:`generic.python.bitstream.is_ecc_bit`.

Relative bit codes
==================

Internally, bits are mapped to integer codes via :mod:`generic.python.regionmap`:
``code = frame * CODE_M + bit_offset`` where ``CODE_M = 1 << 16``.  The
human-readable name is ``"<frame:02d>_<bit:03d>"``.

Coverage checking
=================

:source:`generic/python/check.py` verifies a bitstream against the database:
every set configuration bit must be documented.  It reports *undocumented*
bits (no feature explains them) and *unowned* bits (not covered by any tile in
the tile grid).  This is the metric by which database completeness is tracked.

Export
======

:source:`generic/python/export_db.py` exports the generated database into
``database/generic/<arch>/`` with ``devices.json`` mapping device/part to
``{arch, die}``.

:source:`generic/python/export_required_features.py` derives the per-die
``required_features.fasm`` (the always-on features a writer must not clear)
and the ``required_bits_<die>.txt`` raw-bits sidecar (the baseline bits no
feature explains) from each die's baseline; ``generic/export_db.sh`` stages
both into the published tree when present.  The assembly tooling that
consumes them is :doc:`/format/fasm`.

See Also
========

* :doc:`/format/fasm` — the FASM naming layer (line shape, dialect,
  disassembly)
* :doc:`/methodology/index` — methodology overview
* :doc:`/methodology/tile_grid` — tile grid
* :doc:`/methodology/differential_analysis` — how the DB is generated
* :source:`generic/python/mkdb.py`, :source:`generic/python/check.py`