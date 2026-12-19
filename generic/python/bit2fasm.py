#!/usr/bin/env python3
# Copyright 2020-2026 F4PGA Authors
# SPDX-License-Identifier: Apache-2.0
"""Bitstream disassembly: .bit/.bin or design directories -> FASM text.

The disassembly direction of the FASM naming layer
(docs/format/fasm.rst, spec 5A): frames -> set bits -> RegionMap ->
per-region decode (check.py's engine, via check.check_ids) ->
"<tile instance>.<tile-relative feature>" lines as canonical (sorted,
unique) FASM text, with one annotation line per undocumented bit
(``{unknown_bit="<tile>.<frame>_<bit>"}``, the prjxray
fasm_disassembler annotation style).  What check.py --bit --fasm does
for its first input (and only), this does per input, with annotations,
a report and the --standard escaped view.

Usage:
  bit2fasm.py (--die <die> | --db <root> --die <die> [--arch <arch>])
      (--bit <file> | --designs <dir>) [options]

Build-tree mode (no --db, --die of the die registry -- check.py's
plumbing): the die's baseline gives the frame order, --bit streams go
through check.py's frames_explicit/frames_sequential fallback.
Published-DB mode (an explicit --db at a database checkout, e.g.
database/prjuray-db-ultrascaleplus): no build tree needed; the
architecture comes from --arch (or the die registry when it resolves
the .bit's part name), and the frame order comes from the input's own
explicit per-frame addresses -- so --bit inputs must be FULL
bitstreams (every frame in device order, as Vivado writes them): the
stream's own order indexes the frames, a gapped stream would shift the
region-relative codes (only missing base frames are rejected
outright).  --designs is build-tree mode only.

Options beyond check.py's input plumbing:

  --fasm FILE      canonical FASM text (single input: FILE; several:
                   FILE's stem + '.' + input name + '.fasm',
                   same-basename inputs disambiguated by their parent
                   directory); without the flag the text goes to stdout
  --report FILE    decode report: per input check.py's summary line
                   (set/unowned/undocumented/bits/baseline rows -- the
                   same numbers, same decode engine) plus per-tile-type
                   set/feature/undocumented counts
  --skip-defaults  omit DEFAULT BITS from the set accounting, never
                   omit features (the issue #24 view; the precise rule
                   is in docs/format/fasm.rst)
  --standard       the escaped (--standard) view: fasmnames.escape_name
                   over every feature line
  --tile-type RE   keep the lines/annotations of tile types matching RE
  --roi-x1 --roi-x2 --roi-y1 --roi-y2
                   keep the tiles whose NAME coordinates lie in the box
                   (a reading filter -- full ROI assembly is 5C)
  --muxgroups DIR  also run muxgroups.check_fasm over the decoded lines
                   (the Stage 3B semantic validator): the count and the
                   first violations go to stdout (check.py's shape),
                   the full list to --report; violations exit 1

Undocumented bits are reported, not errors (an incomplete database is
expected -- UltraScale dies carry thousands).  Exit status: 0 for a
successful disassembly, 1 when --muxgroups found violations (semantic
errors, check.py's exit-1 semantics), non-zero SystemExit for
input/database errors.
"""
import argparse
import collections
import functools
import json
import os
import re
import sys

import numpy as np

import bitstream
import check
import dbquery
import designdata as DD
import dies as dieslib
import fasmasm
import fasmnames
import mkdb
import muxgroups
import regionmap

# The minor-field width of the FAR layouts (bitstream.far_fields):
# a region's frames are consecutive minors of its frame column, so
# minor+frames must not overflow the field (no FAR carry).
_MINOR_LIMIT = {'Series7': 128, 'UltraScale': 128, 'UltraScalePlus': 256}


class PublishedCollector:
    """mkdb.Collector's interface without the build tree (published-DB
    mode): the regions of the tilegrid, frame addresses indexed by the
    input bitstream's own explicit frame order.  No baseline: bits in
    tileless rows cannot be told from design bits, so `hidden` stays 0
    and `unowned` counts every bit no region owns."""

    def __init__(self, tiles, arch, order):
        wpf = bitstream.ARCHES[arch]['words']
        findex = {f: i for i, f in enumerate(order)}
        missing = []
        self.regions = []
        for name, t in tiles.items():
            for r in t['bits']:
                base = int(r['base'], 16)
                if base not in findex:
                    missing.append(f'{name} ({r["base"]})')
                    continue
                self.regions.append((name, t['type'], findex[base],
                                     r['frames'], r['offset'], r['nbits']))
        if missing:
            raise SystemExit(
                'error: published-DB mode indexes frames by the '
                'input\'s own explicit order, and this input does not '
                'carry the base frame of '
                f'{len(missing)} tile region(s), e.g. '
                f'{", ".join(missing[:5])} -- use a bitstream that '
                'writes every frame, or build-tree mode (--die of the '
                'die registry, whose baseline gives the frame order)')
        # Per-region frame contiguity: in a full device-order stream a
        # region's frame j sits at stream position fi+j and carries the
        # FAR of minor j of its frame column -- base's block/half/row/
        # col with minor+j, no carry while the minor field holds
        # (_MINOR_LIMIT; the published xcku3p tilegrid verifies the
        # model: 56,610 regions, far_fields/make_far round-trip exact,
        # max minor+frames 256, overlapping regions share base+frames
        # exactly).  It is the region model mkdb/RegionMap assumes; a
        # stream that skips, reorders or pads inside a region would
        # shift the region-relative codes and mis-decode silently, so
        # reject it instead.
        broken = []
        limit = _MINOR_LIMIT[arch]
        for name, t in tiles.items():
            for r in t['bits']:
                base = int(r['base'], 16)
                fi = findex[base]
                _b, _h, _row, _col, minor = \
                    bitstream.far_fields(arch, base)
                if minor + r['frames'] > limit:
                    broken.append(f'{name}: {r["frames"]} frames from '
                                  f'minor {minor} exceed the '
                                  f'{limit}-value minor field')
                    continue
                for j in range(r['frames']):
                    if order[fi + j] != base + j:
                        broken.append(
                            f'{name}: stream position {fi + j} holds '
                            f'{order[fi + j]:08x}, its frame {j} needs '
                            f'{base + j:08x}')
                        break
        if broken:
            raise SystemExit(
                'error: published-DB mode indexes frames by the '
                'input\'s own explicit order, and this input does not '
                f'carry every tile\'s frame column contiguously '
                f'({len(broken)} region(s), e.g. '
                f'{"; ".join(broken[:5])} -- use a full bitstream '
                '(every frame in device order, as Vivado writes it), '
                'or build-tree mode (--die of the die registry, whose '
                'baseline gives the frame order)')
        self.tile_regions = collections.defaultdict(list)
        for i, r in enumerate(self.regions):
            self.tile_regions[r[0]].append(i)
        self.rmap = regionmap.RegionMap(self.regions, wpf * 32)
        self.hidden = 0
        self.order = [int(f) for f in order]
        self.wpf = wpf

    def unowned(self, ids, owned=None):
        if owned is None:
            owned = self.rmap.owned(ids)
        return int(len(ids)) - int(np.count_nonzero(owned))


def part_of_bit(path):
    """The part name of a .bit header (TLV 'b', e.g.
    'xcku3p-sfvb784-1-e'); None when the header does not yield one
    (pass --die / --arch then).  Heuristic, not a TLV-chain parse: a
    part-shaped scan of the first 4 KiB (a 'b' tag with a plausible
    length, a '-' and a digit in the value, letters/digits/``_./-``
    charset).  A headerless .bin's frame data could in principle
    false-positive (the value would have to align by chance); when it
    does, the die/architecture resolution errors say so and the
    explicit --die / --arch flags win."""
    with open(path, 'rb') as f:
        head = f.read(4096)
    i = head.find(b'b')
    while 0 <= i and i + 3 <= len(head):
        n = (head[i + 1] << 8) | head[i + 2]
        v = head[i + 3:i + 3 + n].rstrip(b'\x00')
        if 4 <= n <= 64 and b'-' in v and any(48 <= c <= 57 for c in v) \
                and re.fullmatch(rb'[A-Za-z0-9_./-]+', v):
            return v.decode('ascii')
        i = head.find(b'b', i + 1)
    return None


def load_registry():
    """The die registry, {} without a build tree."""
    try:
        return dieslib.load()
    except (OSError, KeyError, ValueError):
        return {}


def resolve(args, part):
    """(mode, die, arch, dbdir, die name) of the run.

    An explicit --db means published-DB mode: --db at a database
    checkout, the die directory named by --die or taken from the .bit's
    part name, --arch required unless the die registry resolves the
    part.  Without --db the die registry decides: --die (or the part
    name) resolving to a die is build-tree mode (check.py's plumbing;
    the die's family maps to the architecture through
    dies/bitstream ARCH_OF_FAMILY, the database root is URAY_DB /
    build/db/<arch>); a registry miss falls back to published-DB mode
    at the default database."""
    device = part.split('-')[0] if part else None
    registry = load_registry()
    if args.db is None:
        die = registry.get(args.die) if args.die else None
        if die is None and device:
            die = next((d for d in registry.values()
                        if device in d.devices or part in d.parts), None)
        if die is not None:
            arch = args.arch or die.arch
            dbdir = os.path.join(dieslib.DB, arch)
            return 'tree', die, arch, dbdir, die.name
        dbdir = dbquery.DEFAULT_DB
    else:
        dbdir = args.db
    if not os.path.isdir(dbdir):
        raise SystemExit(f'error: database not found: {dbdir} '
                         f'(use --db or URAY_DB)')
    dies = dbquery.find_dies(dbdir)
    die = args.die
    if die is None and device and device in dies:
        die = device
    if die is None:
        raise SystemExit('error: no die: --die is not in the die '
                         'registry and no part name was found in the '
                         'inputs (pass --die; the database holds '
                         f'{", ".join(dies[:8])}...)')
    if not os.path.isdir(os.path.join(dbdir, die)):
        raise SystemExit(f'error: no die directory {die} in {dbdir} '
                         f'(available: {", ".join(dies)})')
    arch = args.arch
    if arch is None and device:
        d = next((d for d in registry.values() if device in d.devices),
                 None)
        arch = d.arch if d else None
    if arch is None:
        raise SystemExit('error: --arch is required in published-DB '
                         'mode when the die registry does not resolve '
                         'the part (e.g. UltraScalePlus)')
    if arch not in bitstream.ARCHES:
        raise SystemExit(f'error: unknown architecture {arch} '
                         f'({", ".join(sorted(bitstream.ARCHES))})')
    return 'published', None, arch, dbdir, die


def load_bit_ids(path, arch, df=None):
    """(sorted global bit ids, the input's explicit frame order) of a
    .bit/.bin.  With df (build-tree mode): check.py's .bit plumbing
    verbatim (check.py:467-473 -- frames_explicit, frames_sequential
    fallback for streams that do not name every frame, set_bits, the
    baseline's frame index).  Without it (published-DB mode): the
    explicit per-frame addresses only."""
    _, frames, order = bitstream.frames_explicit(path, arch)
    if df is not None:
        if len(frames) < len(df.frames) // 2:
            frames = bitstream.frames_sequential(path, arch, df.frames)
        far, word, bit = bitstream.set_bits(frames, arch)
        return np.sort(df.bit_ids(far, word, bit)), order
    if not frames:
        raise SystemExit(
            f'error: {path}: no per-frame addresses found; published-DB '
            'mode reads explicit streams (build-tree mode handles '
            'normal streams through the die baseline)')
    index = {f: i for i, f in enumerate(order)}
    far, word, bit = bitstream.set_bits(frames, arch)
    wpf = bitstream.ARCHES[arch]['words']
    fi = np.array([index[int(f)] for f in far], dtype=np.int64)
    return np.sort((fi * wpf + word.astype(np.int64)) * 32 +
                   bit.astype(np.int64)), order


def decode_one(col, db, ids):
    """check.check_ids with the per-instance unknown granularity (the
    refactor bit2fasm needs; check.py's default path is untouched)."""
    fasm = []
    detail = {}
    unowned, unknown = check.check_ids(col, db, ids, fasm,
                                       unknown_instance=True,
                                       detail=detail)
    # the physical position of every set bit in no tile region (a
    # lossless disassembly carries them; the unowned / tileless-row
    # counts of the summary are unchanged)
    if hasattr(col, 'order'):
        order, wpf = col.order, col.wpf
    else:
        order, wpf = col.df.frames, col.df.wpf
    unowned_bits = []
    for gid in detail['unowned_ids'].tolist():
        cell, bit = divmod(gid, 32)
        fi, word = divmod(cell, wpf)
        unowned_bits.append((int(order[fi]), word, bit))
    return dict(fasm=fasm, unowned=unowned, unknown=unknown,
                unknown_k=detail['unknown_k'], unowned_bits=unowned_bits,
                nbits=check.check_ids.undocumented_bits,
                hidden=col.hidden)


def residual_lines(lines, tiles, arch, order, db, grid, ids):
    """Annotation lines that make the FASM text reassemble to exactly
    the input's bits.  The lines are assembled as fasm2frames would
    (defaults included) and compared with the input: a bit the
    assembly sets that the input has clear becomes a clear_bit
    annotation -- in practice a default of an unused tile that the
    design's bitstream does not carry and no feature explains -- and
    a bit of the input the assembly lacks an unowned_bit one.
    Returns (lines, cleared count, added count)."""
    fmap = fasmasm.FrameMap(tiles, arch, order)
    asm = fasmasm.Assembler(fmap, db, grid)
    asm.run([l for l in map(fasmnames.parse_line, lines)
             if l is not None])
    frames, _rep = asm.frames(sparse=True)
    far, word, bit = bitstream.set_bits(frames, arch)
    fi = np.array([fmap.findex[int(f)] for f in far], dtype=np.int64) \
        if len(far) else np.zeros(0, dtype=np.int64)
    ours = (fi * fmap.wpf + word.astype(np.int64)) * 32 + \
        bit.astype(np.int64)
    ids = np.asarray(ids, dtype=np.int64)
    out = []
    extra = np.setdiff1d(ours, ids)
    lack = np.setdiff1d(ids, ours)
    for name, gids in (('clear_bit', extra), ('unowned_bit', lack)):
        for g in gids.tolist():
            f, w, b = fmap.gid_to_phys(g)
            out.append(f'{{{name}="0x{f:08x} {w} {b}"}}')
    return out, len(extra), len(lack)


def default_bit_count(col, db, ids):
    """Distinct set bits that EVERY owning region lists as default
    (--skip-defaults accounting: those bits are the tiles' default
    state, not design features; features are never omitted)."""
    pos, reg, code = col.rmap.pairs(ids)
    if not len(reg):
        return 0
    kidx_of, keys = check.col_region_keys(col)
    kidx = kidx_of[reg]
    dflt = np.zeros(len(reg), dtype=bool)
    order = np.argsort(kidx, kind='stable')
    bounds = np.flatnonzero(np.diff(kidx[order])) + 1
    for grp in np.split(order, bounds):
        if not len(grp):
            continue
        tt, k = keys[kidx[grp[0]]]
        dflt[grp] = np.isin(code[grp], db.codes(tt, k).defaults)
    _, inv = np.unique(pos, return_inverse=True)
    cnt = np.bincount(inv)
    hit = np.bincount(inv, weights=dflt)
    return int(np.count_nonzero(hit == cnt))


def type_stats(col, ids):
    """{tile type: set-bit pair count} of one input (a bit in a region
    shared by several tiles counts once per owner -- check.py's
    undocumented accounting)."""
    _, reg, _ = col.rmap.pairs(ids)
    rtypes = [r[1] for r in col.regions]
    return collections.Counter([rtypes[r] for r in reg.tolist()])


def unknown_by_type(col, unknown):
    """The tile-type-keyed view of the per-instance unknowns (the same
    numbers check.py's report shows, from the finer granularity)."""
    itype = {r[0]: r[1] for r in col.regions}
    out = collections.defaultdict(collections.Counter)
    for inst, c in unknown.items():
        out[itype.get(inst, inst)].update(c)
    return out


def make_filter(args, grid):
    """keep(tile instance, tile type) of the --tile-type / --roi
    reading filters (the report's numbers stay unfiltered; only the
    emitted lines and annotations are filtered)."""
    tt_re = re.compile(args.tile_type) if args.tile_type else None
    roi = None
    if args.roi_x1 is not None:
        roi = (args.roi_x1, args.roi_x2, args.roi_y1, args.roi_y2)

    def keep(inst, ttype):
        if tt_re is not None and not tt_re.search(ttype or ''):
            return False
        if roi is not None:
            xy = grid.coordinates(inst)
            if xy is None:
                return False  # names without coordinates are outside
            x, y = xy
            x1, x2, y1, y2 = roi
            if not (x1 <= x <= x2 and y1 <= y <= y2):
                return False
        return True

    return keep


def fasm_targets(fasm_arg, names, single):
    """Output paths of the inputs' FASM files: the exact file for a
    single input; stem '.' input-name '.fasm' per input otherwise,
    same-basename inputs (a/s1 and b/s1) disambiguated by their parent
    directory name so neither overwrites the other."""
    if single:
        return [fasm_arg]
    stem = os.path.splitext(fasm_arg)[0]
    safe = [re.sub(r'[^A-Za-z0-9._-]', '_', os.path.basename(n))
            for n in names]
    out = []
    for n, s in zip(names, safe):
        if safe.count(s) > 1:
            parent = os.path.basename(os.path.dirname(os.path.abspath(n)))
            s = (re.sub(r'[^A-Za-z0-9._-]', '_', parent) + '.' + s)
        out.append(f'{stem}.{s}.fasm')
    return out


def main():
    ap = argparse.ArgumentParser(
        description='Bitstream disassembly to canonical FASM '
                    '(docs/format/fasm.rst).')
    ap.add_argument('--die', default=None,
                    help='die of the die registry (build-tree mode) or '
                         'a die directory of --db (published-DB mode)')
    ap.add_argument('--db', default=None, metavar='DIR',
                    help='database root -- an explicit --db means '
                         'published-DB mode (a database checkout, e.g. '
                         'database/prjuray-db-ultrascaleplus); without '
                         'it the die registry decides (URAY_DB '
                         'overrides the build tree\'s database root)')
    ap.add_argument('--arch', default=None,
                    help='override the architecture (Series7 / '
                         'UltraScale / UltraScalePlus)')
    ap.add_argument('--bit', action='append', default=[])
    ap.add_argument('--designs', default=None)
    ap.add_argument('--max', type=int, default=1000)
    ap.add_argument('--fasm', default=None, metavar='FILE')
    ap.add_argument('--report', default=None, metavar='FILE')
    ap.add_argument('--skip-defaults', action='store_true',
                    help='omit default bits from the set accounting '
                         '(never omit features; issue #24 view)')
    ap.add_argument('--standard', action='store_true',
                    help='the escaped (--standard) view of the names')
    ap.add_argument('--tile-type', default=None, metavar='REGEX',
                    help='keep the tile types matching REGEX')
    ap.add_argument('--roi-x1', type=int, default=None)
    ap.add_argument('--roi-x2', type=int, default=None)
    ap.add_argument('--roi-y1', type=int, default=None)
    ap.add_argument('--roi-y2', type=int, default=None)
    ap.add_argument('--muxgroups', default=None, metavar='DIR',
                    help='also check the decoded lines against the '
                         'muxgroup_*.json of DIR (check.py --muxgroups)')
    ap.add_argument('--exact', action='store_true',
                    help='add clear_bit / unowned_bit annotations for '
                         'every bit the FASM text would not reassemble '
                         'to (fasm2frames then reproduces the input '
                         'bit for bit); not with --tile-type / --roi')
    args = ap.parse_args()
    roi = [args.roi_x1, args.roi_x2, args.roi_y1, args.roi_y2]
    if any(v is not None for v in roi) and any(v is None for v in roi):
        ap.error('--roi-x1/--roi-x2/--roi-y1/--roi-y2 must be given '
                 'together')

    part = next((p for p in (part_of_bit(b) for b in args.bit) if p),
                None)
    mode, die, arch, dbdir, die_name = resolve(args, part)
    tg_path = os.path.join(dbdir, die_name, 'tilegrid.json')
    if not os.path.exists(tg_path):
        raise SystemExit(f'error: no tilegrid at {tg_path}')
    tiles = json.load(open(tg_path))
    grid = fasmnames.TileGrid(tiles)
    db = check.Database(dbdir)
    keep = make_filter(args, grid)
    mux = muxgroups.load_index(args.muxgroups) if args.muxgroups else None

    jobs = []  # (name, ids, collector)
    if mode == 'tree':
        col = mkdb.Collector(die, tiles)
        for b in args.bit:
            ids, _order = load_bit_ids(b, arch, col.df)
            jobs.append((b, ids, col))
        if args.designs:
            for d in DD.design_dirs(args.designs)[:args.max]:
                jobs.append((d, DD.load_bits(col.df, d), col))
    else:
        if args.designs:
            raise SystemExit('error: --designs needs build-tree mode '
                             '(--die of the die registry: the design '
                             'bits.npz frame indices come from the '
                             'die baseline)')
        for b in args.bit:
            ids, order = load_bit_ids(b, arch)
            jobs.append((b, ids, PublishedCollector(tiles, arch, order)))
    if not jobs:
        ap.error('no inputs: pass --bit <file> and/or --designs <dir>')

    single = len(jobs) == 1
    paths = fasm_targets(args.fasm, [n for n, _i, _c in jobs], single) \
        if args.fasm else [None] * len(jobs)
    report = []
    # Without --fasm the FASM text goes to stdout: keep it to the text
    # alone, so that a redirect yields a readable FASM file.
    info = functools.partial(
        print, file=sys.stderr if args.fasm is None else sys.stdout)
    to_stdout = args.fasm is None
    unfiltered = args.tile_type is None and args.roi_x1 is None
    rc = 0
    for (name, ids, col), path in zip(jobs, paths):
        res = decode_one(col, db, ids)
        nd = default_bit_count(col, db, ids) if args.skip_defaults \
            else 0
        nset = len(ids) - nd
        n_undoc = sum(sum(c.values()) for c in res['unknown'].values())
        summary = (f'{name}: set {nset} unowned {res["unowned"]} '
                   f'undocumented {n_undoc} bits {res["nbits"]} '
                   f'baseline_in_tileless_rows {res["hidden"]}'
                   + (f' default_bits {nd}' if args.skip_defaults else ''))
        info(summary)
        viol = muxgroups.check_fasm(res['fasm'], mux) if mux \
            else []
        if viol:
            # check.py's exit-1 semantics: a mux violation is a
            # semantic error of the decoded design (undocumented bits
            # stay reported-not-failed -- an incomplete database is
            # expected).  The count and the first violations go to
            # stdout, the full list to the report.
            rc = 1
            info(f'{name}: {len(viol)} mux group violation(s)')
            for v in viol[:10]:
                info(f'  {v}')
            if len(viol) > 10:
                info(f'  ... {len(viol) - 10} more')
        # The report's numbers stay unfiltered (check.py equivalence);
        # the filters shape the emitted lines only.
        by_type = unknown_by_type(col, res['unknown'])
        pairs = type_stats(col, ids)
        feats = collections.Counter()
        for line in res['fasm']:
            feats[grid.type_of(line.partition('.')[0]) or '?'] += 1
        report.append(f'== {name}')
        report.append(summary)
        report.append('undocumented bits by tile type:')
        for tt in sorted(by_type, key=lambda t: -sum(by_type[t].values())):
            c = by_type[tt]
            report.append(f'{tt}: {sum(c.values())} ({len(c)} distinct)')
        report.append('per tile type (set-bit pairs / feature lines / '
                      'undocumented distinct bits):')
        for tt in sorted(set(pairs) | set(by_type)):
            report.append(f'{tt}: set {pairs.get(tt, 0)} '
                          f'features {feats.get(tt, 0)} '
                          f'undocumented {len(by_type.get(tt, ()))}')
        if viol:
            report.append(f'mux group violations: {len(viol)}')
            report.extend(f'  {v}' for v in viol)
        lines = []
        for line in res['fasm']:
            inst = line.partition('.')[0]
            if not keep(inst, grid.type_of(inst)):
                continue
            lines.append(line)
        for inst in sorted(res['unknown']):
            if not keep(inst, grid.type_of(inst)):
                continue
            for bit in sorted(res['unknown'][inst]):
                # the region index within the tile is named when it is
                # not the first (block RAM tiles have two regions)
                for k in sorted(res['unknown_k'][(inst, bit)]):
                    lines.append(
                        f'{{unknown_bit="{inst}.{bit}"}}' if k == 0 else
                        f'{{unknown_bit="{inst}.{bit}", region="{k}"}}')
        if unfiltered:
            # bits in no tile region have no tile to filter by
            for far, word, bit in res['unowned_bits']:
                lines.append(
                    f'{{unowned_bit="0x{far:08x} {word} {bit}"}}')
        if unfiltered and args.exact:
            # what the lines so far do not reassemble exactly
            order = col.order if hasattr(col, 'order') else col.df.frames
            try:
                extra, ncl, nadd = residual_lines(
                    lines, tiles, arch, order, db, grid, ids)
            except SystemExit as e:
                print(f'{name}: no residual annotations, the decoded '
                      f'lines do not assemble: {e}', file=sys.stderr)
            else:
                lines += extra
                if ncl or nadd:
                    report.append(f'residual annotations: clear_bit '
                                  f'{ncl} unowned_bit {nadd}')
        if args.standard:
            lines = [l if l.startswith('{') else fasmnames.escape_name(l)
                     for l in lines]
        text = '\n'.join(fasmnames.canonical_lines(lines))
        if args.fasm:
            with open(path, 'w') as f:
                f.write(text + '\n' if text else '')
            print(f'{name}: FASM {path}', file=sys.stderr)
        elif to_stdout:
            sys.stdout.write(text + '\n' if text else '')
    if args.report:
        head = [f'# bit2fasm report '
                f'({"build-tree" if mode == "tree" else "published-DB"} '
                f'mode, die {die_name})']
        if args.standard:
            head.append('# --standard: escaped names (fasmnames)')
        if args.skip_defaults:
            head.append('# --skip-defaults: default bits out of the '
                        'set accounting; features never omitted')
        if args.tile_type or args.roi_x1 is not None:
            head.append(f'# filters: --tile-type={args.tile_type} '
                        f'roi={roi} (reading filters; the report '
                        f'counts unfiltered inputs)')
        with open(args.report, 'w') as f:
            f.write('\n'.join(head + report) + '\n')
        print(f'report {args.report}', file=sys.stderr)
    return rc


if __name__ == '__main__':
    sys.exit(main())