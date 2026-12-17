#!/usr/bin/env python3
# Copyright 2020-2026 F4PGA Authors
# SPDX-License-Identifier: Apache-2.0
"""Package-pin export library: raw dumps -> prjxray-db package_pins.csv.

Reads the TSV written by generic/tcl/dump_packagepins.tcl
(build/meta/packagepins/<part>.txt, one run per (device, package): the
speed / temperature grade does not change the file -- prjxray-db
publishes byte-identical CSVs across the grades of a package) and
exports <part>.csv in the prjxray-db schema documented by
prjxray/docs/dev_database/part_specific/package_pins.rst: exactly the
five columns ``pin, bank, site, tile, pin_function`` with the literal
header line, one row per site-mapped package pin, natural-sorted by
pin name -- the deterministic choice the spec made: 6 of the 7
upstream files it sampled and both prjuray-db files are in this order
(a scan across the prjxray-db + prjuray-db checkouts: 200 of 316
files -- 198 of 314 in openXC7 alone -- are natural-sorted; the other
116 are in some other order, 47 pure lexicographic and 69 Vivado
collection order, virtex7/xc7vx485tffg1761-2 among them; none of
those orders is inherited).

Consumer contract (the hard requirements of the readers) -- the CSV
keeps only rows that satisfy it, so no consumer hits its failure mode:

* both nextpnr trees (gatecat xilinx_device.py, openXC7 himbaechel)
  read pin + site with an UNGUARDED ``sites_by_name[site]`` lookup: a
  "-" or unknown site raises KeyError -- unmapped pins (site "-") are
  therefore EXCLUDED from the CSV.  They stay visible in the raw TSV
  and the export report: exactly the pins fuzzers/005-pins/generate.tcl
  silently dropped (the old prjuray-db US+ files have no GT rows);
* f4pga-arch-defs' prjxray_create_pinmap_csv.py asserts unique pin
  names and looks the site up in the tile named by the ``tile``
  column: duplicated pins are excluded, and the (site, tile) pairs the
  flow's own dumps (tiles TSV / Stage 2 connectivity records) disagree
  with are reported (pilot gate G4-2);
* prjxray's fasm2frames.py consumes bank + tile (bank only as a dict
  key; the old DB tolerated its empty SYSMONE4 bank field -- our TCL
  normalizes it to "-", the flow's missing-value marker, documented).

No Vivado anywhere: the raw dump is the only input (the unit tests use
synthetic dumps).
"""
import collections
import csv
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
URAY_DIR = os.path.dirname(os.path.dirname(HERE))
BUILD = os.environ.get('URAY_BUILD', os.path.join(URAY_DIR, 'build'))

# The exact header line of every upstream package_pins.csv.
CSV_HEADER = 'pin,bank,site,tile,pin_function'

# Site names are <PREFIX>_X<x>Y<y> (the connectivity.site_xy pattern):
# IOB_X2Y120, PS8_X0Y0, SYSMONE4_X0Y0, IPAD_X0Y0, GTYE4-class names.
_SITE_XY = re.compile(r'^(.*)_X(\d+)Y(\d+)$')
# Package pin (ball) names: letters then digits -- verified over all
# 316 package_pins.csv files of the prjxray-db / prjuray-db checkouts.
_PIN_RE = re.compile(r'^([A-Za-z]+)(\d+)$')
# Transceiver-class names: the GT-pin probe evidence (G4-1) and the
# xcheck classification of the old DB's silently dropped GT rows.
_GT_RE = re.compile(r'GT|MGT|BITSLICE')
# The trailing "_<bank>" every pin function carries (MGTREFCLK0N_216,
# IO_L6P_T0_16, PS_MIO57_502): stripped for the unmapped-pin grouping.
_BANK_SUFFIX_RE = re.compile(r'_\d+$')


def pin_sort_key(pin):
    """Natural-sort key: letter group, then numeric column ("A2" before
    "AA21", "A2" before "A10" -- the digit-boundary trap a plain
    lexicographic sort falls into)."""
    m = _PIN_RE.match(pin)
    if m:
        return (m.group(1).upper(), int(m.group(2)))
    return (pin.upper(), 0)


def site_prefix(site):
    """IOB_X2Y120 -> IOB (the report's census prefix; unparsable names
    are their own prefix)."""
    m = _SITE_XY.match(site)
    return m.group(1) if m else site


def looks_gt(name):
    """True for transceiver-class names (GT lanes, BITSLICE, MGT pads):
    the report classifies unmapped pins and xcheck classifies the old
    DB's dropped GT rows with it."""
    return bool(_GT_RE.search(name or ''))


def pin_class(pin_function):
    """Coarse class of a pin's function for the report: GT / PS /
    other (PS checked first: the Zynq PS-MGT pins carry MGT names but
    are processing-system pins, not fabric transceivers)."""
    f = pin_function or ''
    if f.startswith('PS_'):
        return 'PS'
    if looks_gt(f):
        return 'GT'
    return 'other'


def read_csv(path):
    """Read a package_pins.csv back into {pin: (bank, site, tile,
    pin_function)} -- the consumer / xcheck view (the header is
    skipped by its column names, the DictReader reads)."""
    rows = {}
    with open(path) as f:
        for row in csv.DictReader(f):
            rows[row['pin']] = (row['bank'], row['site'], row['tile'],
                                row['pin_function'])
    return rows


def part_devices(parts, meta=None):
    """[(part, device, package)] for the part names in the given order,
    from build/meta/parts.txt (the dump_parts.tcl output: <part>
    <family> <architecture> <device> <package> <speed> <license|->);
    parts missing from parts.txt get device / package "-" (they group
    together rather than crash).  meta: the directory holding parts.txt
    (default <build>/meta)."""
    if meta is None:
        meta = os.path.join(BUILD, 'meta')
    info = {}
    path = os.path.join(meta, 'parts.txt')
    if os.path.exists(path):
        for line in open(path):
            p = line.split()
            if len(p) >= 5 and p[0] not in info:
                info[p[0]] = (p[3], p[4])
    return [(part,) + info.get(part, ('-', '-')) for part in parts]


def group_by_device_package(items):
    """[(device, package, [parts])] in first-seen order: the (device,
    package) groups of (part, device, package) items -- the run unit
    (one Vivado dump per group; the first part of a group in parts.txt
    order is its canonical part)."""
    order = []
    groups = {}
    for part, device, package in items:
        key = (device, package)
        if key not in groups:
            groups[key] = []
            order.append(key)
        groups[key].append(part)
    return [(d, p, groups[(d, p)]) for d, p in order]


def canonical_parts(parts, meta=None):
    """The canonical part of every (device, package) group of `parts`
    (the first part of the group in parts.txt order) -- the driver's
    expansion of a die: one dump per group."""
    return [members[0] for _d, _p, members
            in group_by_device_package(part_devices(parts, meta))]


def parse(path, expect_part=None):
    """Parse a dump_packagepins.tcl output file into typed records:

      part    {part, device, package, speed} | None  (identity record)
      pins    {pin: {site, tile, bank, pin_function}}  (dump order;
              "-" kept as the missing marker)
      census  {total, mapped, unmapped} | None  (pkgcensus record)
      duplicates [pin, ...]                    (pins seen more than once)
      pkgpin_records int                       (accepted pkgpin records,
              duplicates included)
      parse_problems ['path:lineno: ...', ...]

    A line whose field count does not match its record kind (a
    truncated final write, a partial dump) is collected in
    parse_problems and skipped -- never an IndexError, never a silent
    misparse; the same for a second part / pkgcensus record (one dump
    is one part) and for expect_part disagreeing with the identity
    record (a dump mix-up must not export silently).  A duplicated pin
    name is recorded in parse_problems AND in ``duplicates`` (the first
    occurrence wins the pins dict; the exporter excludes duplicated
    pins from the CSV -- arch-defs asserts unique pin names).
    ``pkgpin_records`` counts the accepted pkgpin records (duplicates
    included), so the census check can tell a duplicated record from
    a missing one.
    """
    # Per-record-kind field counts (the header contract of
    # dump_packagepins.tcl): all exact.
    FIELDS = {'part': 5, 'pkgpin': 6, 'pkgcensus': 5}
    part = None
    pins = collections.OrderedDict()
    duplicates = []
    census = None
    pkgpin_records = 0
    problems = []
    with open(path) as f:
        for lineno, line in enumerate(f, 1):
            line = line.rstrip('\n')
            if not line or line.startswith('#'):
                continue
            p = line.split('\t')
            kind = p[0]
            n = len(p)
            spec = FIELDS.get(kind)
            if spec is None:
                problems.append(f'{path}:{lineno}: unknown record kind '
                                f'{kind!r}')
                continue
            if n != spec:
                problems.append(f'{path}:{lineno}: {kind} record with '
                                f'{n} fields (expected {spec})')
                continue
            if kind == 'part':
                if part is not None:
                    problems.append(f'{path}:{lineno}: second part '
                                    f'record ({p[1]}) in one dump')
                    continue
                part = dict(zip(('part', 'device', 'package', 'speed'),
                                p[1:]))
            elif kind == 'pkgpin':
                pin = p[1]
                pkgpin_records += 1
                if pin in pins:
                    if pin not in duplicates:
                        duplicates.append(pin)
                        problems.append(
                            f'{path}:{lineno}: duplicate pin {pin} '
                            f'(first kept, excluded from the CSV)')
                    continue
                pins[pin] = dict(site=p[2], tile=p[3], bank=p[4],
                                 pin_function=p[5])
            else:  # pkgcensus
                if census is not None:
                    problems.append(f'{path}:{lineno}: second pkgcensus '
                                    f'record in one dump')
                    continue
                try:
                    census = dict(total=int(p[2]), mapped=int(p[3]),
                                  unmapped=int(p[4]))
                except ValueError:
                    problems.append(f'{path}:{lineno}: pkgcensus with '
                                    f'non-numeric counts {p[2:]}')
    if part is None:
        problems.append(f'{path}: no part identity record')
    if expect_part is not None and (part is None
                                    or part['part'] != expect_part):
        problems.append(
            f'{path}: identity record is '
            f'{part["part"] if part else "?"}, expected {expect_part}')
    return dict(part=part, pins=pins, census=census,
                duplicates=duplicates, pkgpin_records=pkgpin_records,
                parse_problems=problems)


def validate(records, tiles_sites=None):
    """Validation rules over one part's records:

    * census self-consistency: mapped + unmapped == total, the parsed
      pin count == total, the pkgpin record count (duplicates
      included) == total -- a duplicated or a missing record both show
      up -- and the "-"-site count == the unmapped count;
    * every mapped row's site is a <prefix>_X<x>Y<y> site name and has
      a tile (a mapped site with a "-" tile would crash the consumers'
      site-in-tile lookups);
    * every bank is an integer or "-" (the empty-BANK normalization of
      the SYSMONE4 rows);
    * duplicate pin names are problems (arch-defs' uniqueness assert);
    * when tiles_sites ({site: (tile, type)} -- the flow's own site
      inventory: build/meta/tiles/<die>.tsv via
      connectivity.parse_tiles_tsv, extended by the Stage 2
      connectivity dump's site records when present) is given, every
      mapped row's (site, tile) pair must match it -- the unguarded
      site-in-tile lookup of arch-defs' prjxray_create_pinmap_csv.py
      and the consumers' sites_by_name[site] KeyError reproduced
      without Vivado (pilot gate G4-2).

    Returns (problems, stats): problems lists the violations as
    strings, stats the census counters and the site-prefix / site-type
    histograms (the G4-3 datasheet-cross-check evidence).
    """
    problems = []
    stats = {'mapped': 0, 'unmapped': 0, 'empty_bank': 0,
             'missing_tile': 0, 'duplicates': 0,
             'prefixes': collections.Counter(),
             'types': collections.Counter(),
             'tiles_checked': 0, 'tiles_unmatched': 0}
    part = records['part'] or {}
    tag = part.get('part', '?')
    pins = records['pins']
    census = records['census']
    if census is not None:
        if census['mapped'] + census['unmapped'] != census['total']:
            problems.append(
                f'{tag}: census {census["mapped"]} mapped + '
                f'{census["unmapped"]} unmapped != total '
                f'{census["total"]}')
        if len(pins) != census['total']:
            problems.append(
                f'{tag}: census total {census["total"]} != '
                f'{len(pins)} parsed pins')
        if records['pkgpin_records'] != census['total']:
            problems.append(
                f'{tag}: census total {census["total"]} != '
                f'{records["pkgpin_records"]} pkgpin records '
                f'(a duplicated or a missing record)')
        n_un = sum(1 for i in pins.values() if i['site'] == '-')
        if n_un != census['unmapped']:
            problems.append(
                f'{tag}: census unmapped {census["unmapped"]} != '
                f'{n_un} pins with a "-" site')
    for pin in records['duplicates']:
        stats['duplicates'] += 1
        problems.append(f'{tag}: pin {pin} appears more than once '
                        f'(arch-defs asserts unique pins)')
    for pin, info in pins.items():
        if info['site'] == '-':
            stats['unmapped'] += 1
            continue
        stats['mapped'] += 1
        if not _SITE_XY.match(info['site']):
            problems.append(
                f'{tag}: pin {pin}: site {info["site"]!r} is not a '
                f'<prefix>_X<x>Y<y> site name')
        if info['tile'] == '-':
            stats['missing_tile'] += 1
            problems.append(
                f'{tag}: pin {pin}: mapped site {info["site"]} has no '
                f'tile (the consumer site-in-tile lookup would fail)')
        if info['bank'] == '-':
            stats['empty_bank'] += 1
        elif not info['bank'].isdigit():
            problems.append(
                f'{tag}: pin {pin}: bank {info["bank"]!r} is not an '
                f'integer or "-"')
        stats['prefixes'][site_prefix(info['site'])] += 1
        if tiles_sites is not None and info['site'] in tiles_sites:
            etile, etype = tiles_sites[info['site']]
            stats['tiles_checked'] += 1
            stats['types'][etype] += 1
            if etile != info['tile']:
                stats['tiles_unmatched'] += 1
                problems.append(
                    f'{tag}: pin {pin}: site {info["site"]} is in tile '
                    f'{etile} per the flow dumps, not {info["tile"]}')
    return problems, stats


def consumer_rows(records):
    """The CSV rows that satisfy the consumer contract, natural-sorted
    by pin name: mapped pins only (site != "-" -- both nextpnr
    consumers would KeyError on it), with a tile (arch-defs'
    site-in-tile lookup), not duplicated (arch-defs' uniqueness
    assert).  Missing values stay "-": the bank of the old DB's
    SYSMONE4 rows was empty upstream; "-" is the flow's
    missing-value marker and outside the consumer contract (fasm2frames
    uses bank only as a dict key)."""
    dups = set(records['duplicates'])
    rows = []
    for pin, info in records['pins'].items():
        if info['site'] == '-' or info['tile'] == '-' or pin in dups:
            continue
        rows.append((pin, info['bank'], info['site'], info['tile'],
                     info['pin_function']))
    rows.sort(key=lambda r: pin_sort_key(r[0]))
    return rows


def build_csv(records):
    """The package_pins.csv text: the exact five-column header, one
    row per consumer-contract row, natural order (the ordering of the
    upstream files the spec verified; Vivado collection order is not
    inherited -- the export is deterministic)."""
    lines = [CSV_HEADER]
    lines.extend(','.join(r) for r in consumer_rows(records))
    return '\n'.join(lines) + '\n'


def unmapped_groups(records):
    """Unmapped pins grouped by pin function with the trailing bank
    suffix stripped (MGTREFCLK0N_216 -> MGTREFCLK0N), the report's
    evidence table: the pins fuzzers/005-pins silently drops (the old
    DB's GT lanes) come out as GT-class groups.  Returns
    [(group, class, [pins])] sorted by class then group, pins in
    natural order."""
    groups = {}
    for pin, info in records['pins'].items():
        if info['site'] != '-':
            continue
        f = _BANK_SUFFIX_RE.sub('', info['pin_function'])
        cls = pin_class(info['pin_function'])
        groups.setdefault((cls, f), []).append(pin)
    return [(g, c, sorted(ps, key=pin_sort_key))
            for (c, g), ps in sorted(groups.items())]