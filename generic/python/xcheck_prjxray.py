#!/usr/bin/env python3
# Copyright 2020-2026 F4PGA Authors
# SPDX-License-Identifier: Apache-2.0
"""Cross-check the generic Series7 database against a prjxray-db checkout.

For every prjxray-db device whose die we have a tile grid for, compare:

1. The tile grid: prjxray `baseaddr/frames/offset/words` (per CLB_IO_CLK and
   BLOCK_RAM block) against our regions (`base/frames/offset/nbits`, offset
   and size in bits; one 7-series word is 32 bits).
2. The bits: prjxray `segbits_<type>[.block_ram].db` against our
   `segbits_<type>[.1].db`, `segbits_opt_<type>.db` and `defaults_<type>.db`.
   prjxray bits are `<frame>_<bit>` relative to the tile's baseaddr and
   `offset * 32`; ours are relative to the region's base and first bit.  The
   per tile type offset difference found by the tile grid comparison is
   applied when mapping prjxray bits to ours.

Usage:
  xcheck_prjxray.py --prjxray-db <path> --out <report.md>
      [--db build/db/Series7] [--build build] [--tilegrid-only]
      [--connectivity [DIR]] [--site-types [DIR]]
      [--package-pins [DIR]]
"""
import argparse
import collections
import glob
import json
import os
import re
import sys

import packagepins as pp

HERE = os.path.dirname(os.path.abspath(__file__))
URAY_DIR = os.path.dirname(os.path.dirname(HERE))

FAMILIES = ('artix7', 'kintex7', 'spartan7', 'zynq7', 'virtex7')
# Other architectures (tile grid comparison only): prjuray-db families.
ARCH_FAMILIES = {
    'Series7': FAMILIES,
    'UltraScale': ('kintexu', ),
    'UltraScalePlus': ('zynqusp', 'kintexuplus'),
}
ARCH = 'Series7'
BLOCKS = {'CLB_IO_CLK': 0, 'BLOCK_RAM': 1}
PX_SUFFIX = {0: '', 1: '.block_ram'}
WORD = 32  # bits per tile grid word (prjuray-db: 16, see main)
SAMPLE = 12


def far_fields(far):
    """Frame address -> (block, half, row, col, minor)."""
    if ARCH != 'Series7':
        import bitstream
        return bitstream.far_fields(ARCH, far)
    return ((far >> 23) & 7, (far >> 22) & 1, (far >> 17) & 0x1f,
            (far >> 7) & 0x3ff, far & 0x7f)


def parse_bit(s):
    f, b = s.split('_')
    return int(f), int(b)


def fmt_bit(fb):
    return '%02d_%03d' % fb


# ---------------------------------------------------------------------------
# Tile grid


def nbad(c):
    """Real mismatches in a Counter of comparison results."""
    return sum(v for k, v in c.items() if k not in ('ok', 'frames+'))


def ours_regions(tile):
    out = {}
    for r in tile['bits']:
        out.setdefault(r['block'], r)
    return out


def compare_tilegrid(px, ours):
    """Returns a dict of per-die results."""
    res = {
        'tiles': 0,
        'regions': 0,
        'ok': 0,
        # identical except that our region spans more minors
        'ok_frames': 0,
        # (type, block) -> Counter((frames, nbits)) of our regions
        'shape': collections.defaultdict(collections.Counter),
        # (type, block) -> Counter(kind of mismatch)
        'by_type': collections.defaultdict(collections.Counter),
        # (type, block) -> Counter((dframe, dbit)) offset deltas
        'delta': collections.defaultdict(collections.Counter),
        'examples': collections.defaultdict(list),
        # gx -> Counter((px col, our col)) for block 0
        'cols': collections.defaultdict(collections.Counter),
        'col_types': collections.defaultdict(set),
        # (px half,row) -> Counter((our half,row))
        'rows': collections.defaultdict(collections.Counter),
        'px_only': collections.Counter(),
        'ours_only': collections.Counter(),
        'missing_tiles': collections.Counter(),
        # prjxray (block, half, row) -> Counter(col) of regions missing in ours
        'missing_at': collections.defaultdict(collections.Counter),
        # tile type -> (alias type, start_offset)
        'alias': {},
    }
    for name, t in px.items():
        o = ours.get(name)
        if o is None:
            if t['bits']:
                res['missing_tiles'][t['type']] += 1
            continue
        res['tiles'] += 1
        oregs = ours_regions(o)
        pblocks = set()
        for bt, b in t['bits'].items():
            block = BLOCKS.get(bt)
            if block is None:
                continue
            pblocks.add(block)
            if 'alias' in b:
                res['alias'][t['type']] = (b['alias']['type'],
                                           b['alias']['start_offset'])
            key = (t['type'], block)
            r = oregs.get(block)
            if r is None:
                res['px_only'][key] += 1
                res['by_type'][key]['missing in ours'] += 1
                pf = far_fields(int(b['baseaddr'], 16))
                res['missing_at'][pf[:3]][pf[3]] += 1
                if len(res['examples'][key]) < 3:
                    res['examples'][key].append(
                        (name, b, None))
                continue
            res['regions'] += 1
            pbase = int(b['baseaddr'], 16)
            obase = int(r['base'], 16)
            pf = far_fields(pbase)
            of = far_fields(obase)
            bad = []
            if pf[:4] != of[:4]:
                if pf[1:3] != of[1:3]:
                    bad.append('row')
                if pf[3] != of[3]:
                    bad.append('col')
                if pf[0] != of[0]:
                    bad.append('block')
            if pf[4] != of[4]:
                bad.append('minor')
            # prjxray gives INT/HCLK tiles only the minors they use (26/28)
            # while our regions span the whole frame column: "frames+"
            # (ours larger) is a convention difference, "frames-" is not.
            if b['frames'] < r['frames']:
                bad.append('frames+')
            elif b['frames'] > r['frames']:
                bad.append('frames-')
            if b['offset'] * WORD != r['offset']:
                bad.append('offset')
            if b['words'] * WORD != r['nbits']:
                bad.append('size')
            res['delta'][key][(of[4] - pf[4],
                               r['offset'] - b['offset'] * WORD)] += 1
            if block == 0:
                res['cols'][t['grid_x']][(pf[3], of[3])] += 1
                res['col_types'][t['grid_x']].add(t['type'])
                res['rows'][pf[1:3]][of[1:3]] += 1
            if not bad:
                res['ok'] += 1
                res['by_type'][key]['ok'] += 1
            elif bad == ['frames+']:
                res['ok_frames'] += 1
                res['by_type'][key]['frames+'] += 1
            else:
                for x in bad:
                    res['by_type'][key][x] += 1
                if len(res['examples'][key]) < 3:
                    res['examples'][key].append((name, b, r))
        for block in oregs:
            if block not in pblocks:
                res['ours_only'][(t['type'], block)] += 1
    for t in ours.values():
        for block, r in ours_regions(t).items():
            res['shape'][(t['type'], block)][(r['frames'], r['nbits'])] += 1
    return res


def fmt_region_px(b):
    return '%s f%d o%d w%d (%d bits @%d)' % (
        b['baseaddr'].lower(), b['frames'], b['offset'], b['words'],
        b['words'] * WORD, b['offset'] * WORD)


def fmt_region_ours(r):
    if r is None:
        return '-'
    return '%s f%d %d bits @%d' % (r['base'], r['frames'], r['nbits'],
                                    r['offset'])


def px_regions(res):
    return res['regions'] + sum(res['px_only'].values())


def report_tilegrid(out, device, die, res):
    w = out.append
    w(f'### {device} (our die `{die}`)\n')
    w(f'Common tiles: {res["tiles"]}, prjxray regions: {px_regions(res)}, '
      f'identical: {res["ok"]}, identical except ours spans more minors: '
      f'{res["ok_frames"]}, missing in ours: {sum(res["px_only"].values())}, '
      f'different: {res["regions"] - res["ok"] - res["ok_frames"]}.\n')
    if res['missing_tiles']:
        w('Tiles with prjxray bits missing from our tile grid: ' +
          ', '.join(f'{k} ({v})' for k, v in
                    res['missing_tiles'].most_common()) + '\n')
    bad = [(k, c) for k, c in res['by_type'].items()
           if nbad(c)]
    if bad:
        w('| tile type | block | ok | mismatches | offset delta (frame, bits) '
          '| example (prjxray / ours) |')
        w('| --- | --- | --- | --- | --- | --- |')
        for (tt, block), c in sorted(bad, key=lambda x: (
                -nbad(x[1]), x[0])):
            mism = ', '.join(f'{k} {v}' for k, v in sorted(c.items())
                             if k != 'ok')
            deltas = ', '.join(f'{d} x{n}' for d, n in
                               res['delta'][(tt, block)].most_common(3))
            ex = res['examples'][(tt, block)]
            exs = '; '.join(f'`{n}` {fmt_region_px(b)} / {fmt_region_ours(r)}'
                            for n, b, r in ex[:1])
            w(f'| {tt} | {block} | {c.get("ok", 0)} | {mism} | {deltas} '
              f'| {exs} |')
        w('')
    else:
        w('All compared regions are identical.\n')
    if res['missing_at']:
        w('Regions missing in ours, by prjxray frame address '
          '(block, top/bottom, row): prjxray columns (regions):\n')
        for k in sorted(res['missing_at']):
            c = res['missing_at'][k]
            w(f'* {k}: ' + ', '.join(f'{col} ({n})'
                                     for col, n in sorted(c.items())))
        w('')
    if res['ours_only']:
        w('Regions only in our tile grid (prjxray has no bits for them): ' +
          ', '.join(f'{t}/{b} ({n})' for (t, b), n in
                    sorted(res['ours_only'].items())) + '\n')
    wrong_cols = []
    for gx in sorted(res['cols']):
        c = res['cols'][gx]
        wrong = [(p, o, n) for (p, o), n in c.items() if p != o]
        if wrong:
            wrong_cols.append((gx, wrong, sum(c.values())))
    if wrong_cols:
        w('Grid columns whose frame column differs (CLB_IO_CLK):\n')
        w('| grid x | tile types | prjxray col -> our col (tiles) |')
        w('| --- | --- | --- |')
        for gx, wrong, tot in wrong_cols:
            types = ', '.join(sorted(res['col_types'][gx]))
            s = ', '.join(f'{p}->{o} ({n}/{tot})' for p, o, n in wrong)
            w(f'| {gx} | {types} | {s} |')
        w('')
    else:
        w('All frame columns agree.\n')
    wrong_rows = []
    for pr in sorted(res['rows']):
        c = res['rows'][pr]
        wrong = [(o, n) for o, n in c.items() if o != pr]
        if wrong:
            wrong_rows.append((pr, wrong, sum(c.values())))
    if wrong_rows:
        w('Clock region rows whose frame row differs '
          '(prjxray (top/bottom, row) -> ours):\n')
        for pr, wrong, tot in wrong_rows:
            w(f'* {pr} -> ' + ', '.join(f'{o} ({n}/{tot} tiles)'
                                        for o, n in wrong))
        w('')
    else:
        w('All frame rows agree.\n')


# ---------------------------------------------------------------------------
# Bits


def load_px_segbits(pxdb):
    """(TYPE, block) -> {feature: (pos set, neg set)}, union over families,
    and (TYPE, block) -> families.  Features whose bits differ between
    families keep the first definition (conflicts are counted)."""
    feats = collections.defaultdict(dict)
    fams = collections.defaultdict(set)
    conflicts = collections.Counter()
    masks = collections.defaultdict(set)
    for fam in FAMILIES:
        d = os.path.join(pxdb, fam)
        if not os.path.isdir(d):
            continue
        for path in sorted(glob.glob(os.path.join(d, 'segbits_*.db'))):
            base = os.path.basename(path)[len('segbits_'):-len('.db')]
            if base.endswith('.origin_info'):
                continue
            block = 0
            if base.endswith('.block_ram'):
                block = 1
                base = base[:-len('.block_ram')]
            ttype = base.upper()
            fams[(ttype, block)].add(fam)
            for line in open(path):
                p = line.split()
                if not p:
                    continue
                name = p[0].split('.', 1)[1]
                pos = frozenset(parse_bit(b) for b in p[1:]
                                if not b.startswith('!'))
                neg = frozenset(parse_bit(b[1:]) for b in p[1:]
                                if b.startswith('!'))
                old = feats[(ttype, block)].get(name)
                if old is None:
                    feats[(ttype, block)][name] = (pos, neg)
                elif old != (pos, neg):
                    conflicts[(ttype, block)] += 1
        for path in sorted(glob.glob(os.path.join(d, 'mask_*.db'))):
            base = os.path.basename(path)[len('mask_'):-len('.db')]
            if base.endswith('.origin_info'):
                continue
            block = 0
            if base.endswith('.block_ram'):
                block = 1
                base = base[:-len('.block_ram')]
            for line in open(path):
                p = line.split()
                if len(p) == 2 and p[0] == 'bit':
                    masks[(base.upper(), block)].add(parse_bit(p[1]))
    return feats, fams, conflicts, masks


def load_ours(dbdir, ttype, block):
    suffix = ttype.lower() + (f'.{block}' if block else '')
    feats = {}
    for path in (os.path.join(dbdir, f'segbits_{suffix}.db'),
                 os.path.join(dbdir, f'segbits_opt_{suffix}.db')):
        if not os.path.exists(path):
            continue
        for line in open(path):
            p = line.split()
            if not p:
                continue
            name = p[0].split('.', 1)[1]
            pos = frozenset(parse_bit(b) for b in p[1:]
                            if not b.startswith('!'))
            neg = frozenset(parse_bit(b[1:]) for b in p[1:]
                            if b.startswith('!'))
            feats[name] = (pos, neg)
    defaults = set()
    path = os.path.join(dbdir, f'defaults_{suffix}.db')
    if os.path.exists(path):
        for line in open(path):
            if line.strip():
                defaults.add(parse_bit(line.split()[0]))
    have = any(os.path.exists(os.path.join(dbdir, f'{p}_{suffix}.db'))
               for p in ('segbits', 'segbits_opt', 'defaults'))
    return feats, defaults, have


def ours_pip_index(feats):
    """(dst, src) -> our feature name for plain PIP features."""
    idx = {}
    for name in feats:
        if '&' in name:
            continue
        if '<->' in name:
            a, b = name.split('<->', 1)
            idx.setdefault((a, b), name)
            idx.setdefault((b, a), name)
        elif '->' in name:
            src, dst = name.split('->', 1)
            idx.setdefault((dst, src), name)
    return idx


def compare_bits(pxf, pxmask, ours, defaults, delta, shape=None):
    """Maps prjxray bits onto ours and compares them.  delta = (our first
    minor - prjxray first minor, our first bit - prjxray first bit)."""
    df, db = delta

    def m(fb):
        return (fb[0] - df, fb[1] - db)

    px = {n: (frozenset(map(m, p)), frozenset(map(m, q)))
          for n, (p, q) in pxf.items()}
    pxmask = set(map(m, pxmask))
    px_bits = collections.defaultdict(list)
    for n, (p, q) in px.items():
        for b in p | q:
            px_bits[b].append(n)
    our_bits = collections.defaultdict(list)
    for n, (p, q) in ours.items():
        for b in p | q:
            our_bits[b].append(n)
    for b in defaults:
        our_bits[b].append('<default>')
    r = {}
    r['px_bits'] = len(px_bits)
    r['our_bits'] = len(our_bits)
    r['common'] = len(set(px_bits) & set(our_bits))
    px_only = sorted(set(px_bits) - set(our_bits))
    # prjxray bits outside our region of the tile type are a tile grid
    # difference (the bits belong to another tile of ours, or to none).
    if shape is not None:
        frames, nbits = shape
        r['px_only'] = [b for b in px_only
                        if 0 <= b[0] < frames and 0 <= b[1] < nbits]
        r['px_outside'] = [b for b in px_only
                           if not (0 <= b[0] < frames and 0 <= b[1] < nbits)]
    else:
        r['px_only'] = px_only
        r['px_outside'] = []
    r['shape'] = shape
    r['our_only'] = sorted(set(our_bits) - set(px_bits))
    r['our_only_not_mask'] = sorted(set(r['our_only']) - pxmask) \
        if pxmask else None
    r['px_bits_map'] = px_bits
    r['our_bits_map'] = our_bits
    # Name correspondence of PIPs.
    pipidx = ours_pip_index(ours)
    same, diff, nomatch_pip = [], [], []
    by_pos = collections.defaultdict(list)
    for n, (p, q) in ours.items():
        if p:
            by_pos[p].append(n)
    bitmatch, nomatch = [], []
    for n, (p, q) in sorted(px.items()):
        parts = n.split('.')
        on = None
        if len(parts) == 2:
            on = pipidx.get((parts[0], parts[1]))
        if on is not None:
            if ours[on][0] == p:
                same.append((n, on))
            else:
                diff.append((n, on))
            continue
        if len(parts) == 2 and not n.startswith(('SLICE', 'IOB', 'OLOGIC',
                                                 'ILOGIC', 'IDELAY', 'RAMB')):
            nomatch_pip.append(n)
        cand = by_pos.get(p) if p else None
        if cand:
            bitmatch.append((n, cand))
        else:
            nomatch.append(n)
    r['pip_same'] = same
    r['pip_diff'] = diff
    # ours has extra bits (correlation noise or bits shared with other
    # features) / misses bits / other.
    r['pip_diff_kind'] = collections.Counter(
        'extra' if ours[on][0] > px[n][0] else
        'missing' if ours[on][0] < px[n][0] else 'other'
        for n, on in diff)
    r['pip_nomatch'] = nomatch_pip
    r['bitmatch'] = bitmatch
    r['nomatch'] = nomatch
    r['px_feats'] = len(px)
    r['our_feats'] = len(ours)
    r['px'] = px
    r['ours'] = ours
    return r


def pick_delta(tg_results, ttype, block):
    c = collections.Counter()
    for res in tg_results:
        c.update(res['delta'].get((ttype, block), {}))
    if not c:
        return (0, 0), None
    d, n = c.most_common(1)[0]
    return d, (n, sum(c.values()))


def pick_shape(tg_results, ttype, block):
    """Most common (frames, nbits) of our regions of a tile type."""
    c = collections.Counter()
    for res in tg_results:
        c.update(res['shape'].get((ttype, block), {}))
    return c.most_common(1)[0][0] if c else None


def report_bits(out, key, fams, conflicts, r, delta, dstat):
    w = out.append
    ttype, block = key
    w(f'### {ttype}' + (' (BLOCK_RAM)' if block else '') + '\n')
    w(f'prjxray families: {", ".join(sorted(fams))}'
      + (f'; {conflicts} features differ between families'
         if conflicts else '') + '.  ')
    if delta != (0, 0):
        w(f'Bit mapping delta (frame, bits) applied: {delta} '
          f'(seen on {dstat[0]}/{dstat[1]} tiles).  ')
    w(f'Features: prjxray {r["px_feats"]}, ours {r["our_feats"]}.  '
      f'Bits: prjxray {r["px_bits"]}, ours {r["our_bits"]}, '
      f'common {r["common"]}.\n')

    def bitlist(bits, where, n=SAMPLE):
        s = []
        for b in bits[:n]:
            fs = where[b]
            s.append(f'`{fmt_bit(b)}` ({fs[0]}' +
                     (f' +{len(fs) - 1}' if len(fs) > 1 else '') + ')')
        return ', '.join(s) + (' ...' if len(bits) > n else '')

    if r['px_only']:
        w(f'* **prjxray bits absent from all our features/defaults: '
          f'{len(r["px_only"])}**: '
          + bitlist(r['px_only'], r['px_bits_map']))
    if r['px_outside']:
        w(f'* prjxray bits outside our region of the tile type '
          f'({r["shape"][0]} frames x {r["shape"][1]} bits): '
          f'{len(r["px_outside"])}: '
          + bitlist(r['px_outside'], r['px_bits_map'], 6))
    if r['our_only']:
        w(f'* our bits absent from prjxray segbits: {len(r["our_only"])}'
          + (f' ({len(r["our_only_not_mask"])} also outside the prjxray '
             f'mask)' if r['our_only_not_mask'] is not None else '')
          + ': ' + bitlist(r['our_only'], r['our_bits_map']))
    np_ = len(r['pip_same']) + len(r['pip_diff'])
    if np_ or r['pip_nomatch']:
        w(f'* PIP names: {np_} prjxray PIPs found in ours, '
          f'{len(r["pip_same"])} with identical bits, '
          f'{len(r["pip_diff"])} with different bits ('
          + ', '.join(f'ours {k} {v}' for k, v in
                      sorted(r['pip_diff_kind'].items())) + '); '
          f'{len(r["pip_nomatch"])} prjxray PIP-like features have no '
          f'name match.')
        for n, on in r['pip_diff'][:5]:
            pp = ' '.join(map(fmt_bit, sorted(r['px'][n][0])))
            op = ' '.join(map(fmt_bit, sorted(r['ours'][on][0])))
            w(f'  * differ: `{n}` [{pp}] vs `{on}` [{op}]')
    w(f'* prjxray features (not matched as a PIP by name) with an our '
      f'feature of identical set bits: {len(r["bitmatch"])}; with none: '
      f'{len(r["nomatch"])}.')
    ex = r['pip_same'][:3] + [(n, c[0]) for n, c in r['bitmatch'][:6]]
    for n, on in ex:
        w(f'  * `{ttype}.{n}` = `{ttype}.{on}`')
    if r['nomatch']:
        w('  * unmatched prjxray features (sample): ' +
          ', '.join(f'`{n}`' for n in r['nomatch'][:8]))
    w('')


# ---------------------------------------------------------------------------


def checkout_rev(path):
    """Commit id of a checkout, read from its HEAD file (None if unknown)."""
    d = os.path.join(path, '.git')
    head = os.path.join(d, 'HEAD')
    if not os.path.exists(head):
        return None
    ref = open(head).read().strip()
    if not ref.startswith('ref: '):
        return ref
    ref = ref[5:]
    p = os.path.join(d, ref)
    if os.path.exists(p):
        return open(p).read().strip()
    p = os.path.join(d, 'packed-refs')
    if os.path.exists(p):
        for line in open(p):
            x = line.split()
            if len(x) == 2 and x[1] == ref:
                return x[0]
    return None


# ---------------------------------------------------------------------------
# Tile connectivity (--connectivity): our connectivity export (generic/
# python/export_connectivity.py) against a prjxray-db checkout.


def load_ours_conn(conn_dir):
    """{tile type: tile_type JSON} of our connectivity export."""
    out = {}
    for path in sorted(glob.glob(os.path.join(
            conn_dir, 'tile_type_*.json'))):
        tt = os.path.basename(path)[len('tile_type_'):-len('.json')]
        with open(path) as f:
            out[tt] = json.load(f)
    return out


def conn_keyset(path):
    """tileconn.json -> {(tile_types, grid_deltas): wire pair set}."""
    with open(path) as f:
        d = {}
        for e in json.load(f):
            k = (tuple(e['tile_types']), tuple(e['grid_deltas']))
            d[k] = set(map(tuple, e['wire_pairs']))
    return d


def conn_family_section(ours, conn_dir, pxdb, fam, dev, die):
    """One "### <device>" section: per shared tile type the pip / wire
    counts, the per-pip is_directional / is_pseudo / can_invert diffs and
    the tileconn wire-pair diffs against the prjxray-db family."""
    out = []
    w = out.append
    pxdir = os.path.join(pxdb, fam)
    pxtypes = {}
    for path in sorted(glob.glob(os.path.join(
            pxdir, 'tile_type_*.json'))):
        tt = os.path.basename(path)[len('tile_type_'):-len('.json')]
        pxtypes[tt] = path
    if not pxtypes:
        return out
    w(f'### {dev} (our die `{die}`)\n')
    shared = sorted(set(ours) & set(pxtypes))
    w(f'Tile types: ours {len(ours)}, prjxray {len(pxtypes)}, shared '
      f'{len(shared)} (we dump sampled tiles, prjxray-db the whole '
      f'part).\n')
    w('| tile type | our pips | px pips | our wires | px wires '
      '| flag diffs | pips only (ours / px) |')
    w('| --- | --- | --- | --- | --- | --- | --- |')
    for tt in shared:
        with open(pxtypes[tt]) as f:
            px = json.load(f)
        o = ours[tt]
        both = set(o['pips']) & set(px['pips'])
        pdiff = []
        for n in sorted(both):
            a, b = o['pips'][n], px['pips'][n]
            for k in ('is_directional', 'is_pseudo', 'can_invert'):
                if str(a.get(k)) != str(b.get(k)):
                    pdiff.append((n, k, a.get(k), b.get(k)))
        ex = ', '.join(f'`{n}` {k} {x!r} vs {y!r}'
                       for n, k, x, y in pdiff[:3])
        w(f'| {tt} | {len(o["pips"])} | {len(px["pips"])} | '
          f'{len(o["wires"])} | {len(px["wires"])} | {len(pdiff)}'
          + (f' ({ex})' if pdiff else '')
          + f' | {len(set(o["pips"]) - set(px["pips"]))} / '
          f'{len(set(px["pips"]) - set(o["pips"]))} |')
    w('')
    only_px = sorted(set(pxtypes) - set(ours))
    only_ours = sorted(set(ours) - set(pxtypes))
    if only_ours:
        w('Tile types only in our export: ' + ', '.join(only_ours) + '\n')
    if only_px:
        w('Tile types only in prjxray-db: ' + ', '.join(only_px[:24])
          + (f' (+{len(only_px) - 24} more)'
             if len(only_px) > 24 else '') + '\n')
    pxtc = os.path.join(pxdir, dev, 'tileconn.json')
    ourtc = os.path.join(conn_dir, 'tileconn.json')
    if os.path.exists(pxtc) and os.path.exists(ourtc):
        a = conn_keyset(ourtc)
        b = conn_keyset(pxtc)
        sharedk = sorted(set(a) & set(b))
        pdiff = [(k, sorted(a[k] - b[k]), sorted(b[k] - a[k]))
                 for k in sharedk if a[k] != b[k]]
        w(f'tileconn: entries ours {len(a)}, prjxray {len(b)}, shared '
          f'{len(sharedk)}; {len(pdiff)} shared entries with different '
          f'wire pairs.\n')
        for k, onlya, onlyb in pdiff[:6]:
            w(f'* {k[0]} {list(k[1])}: ours only '
              + ', '.join(f'{x}/{y}' for x, y in onlya[:4])
              + (' ...' if len(onlya) > 4 else '') + '; prjxray only '
              + ', '.join(f'{x}/{y}' for x, y in onlyb[:4])
              + (' ...' if len(onlyb) > 4 else ''))
        w('')
    return out


def report_connectivity(conn_dir, pxdb, devices):
    """The --connectivity section: our connectivity export vs a
    prjxray-db checkout, per device."""
    out = ['## Tile connectivity\n']
    w = out.append
    w('Our `tile_type_*.json` against the prjxray-db checkout: pip / '
      'wire counts, per-pip `is_directional` / `is_pseudo` / '
      '`can_invert` diffs and tileconn wire-pair diffs.  We dump '
      'sampled tiles of each type and prjxray-db dumps the whole part, '
      'so one-sided counts and prjxray-only tileconn pairs are '
      'expected.\n')
    ours = load_ours_conn(conn_dir)
    if not ours:
        w(f'No tile_type_*.json in `{conn_dir}` (run '
          'generic/dump_connectivity.sh + export_connectivity.py '
          'first).\n')
        return out
    for fam, dev, die, _ in devices:
        out.extend(conn_family_section(ours, conn_dir, pxdb, fam, dev,
                                       die))
    return out


# ---------------------------------------------------------------------------
# Site types (--site-types): our site-type export (generic/python/
# export_sitetypes.py) against a prjxray-db checkout -- pilot gate G3-3.
# The site-type files are family level; the prjxray-db layout is flat
# (<fam>/site_type_<ST>.json), the old prjuray-db used a site_types/
# subdirectory (<fam>/site_types/site_type_<ST>.json, e.g. zynqusp).


def load_ours_sitetypes(st_dir):
    """{site type: site_type JSON} of our site-type export (the additive
    bels / alternate_types fields are ignored by the comparison)."""
    out = {}
    for path in sorted(glob.glob(os.path.join(
            st_dir, 'site_type_*.json'))):
        st = os.path.basename(path)[len('site_type_'):-len('.json')]
        with open(path) as f:
            out[st] = json.load(f)
    return out


def px_sitetypes(pxdb, fam):
    """{site type: path} of a family's site-type files, in either
    layout (flat prjxray-db, or site_types/ subdirectory)."""
    out = {}
    for d in (os.path.join(pxdb, fam),
              os.path.join(pxdb, fam, 'site_types')):
        for path in sorted(glob.glob(os.path.join(d, 'site_type_*.json'))):
            st = os.path.basename(path)[len('site_type_'):-len('.json')]
            out.setdefault(st, path)
    return out


# A site-pin key may carry the Vivado hierarchical NAME of the site
# (<SITE>_X<col>Y<row>/<pin>, e.g. BSCAN_X0Y0/CAPTURE): our legacy
# exports (the dump's get_site_pins NAME, per-instance keys) and the
# Stage 2 tile_type sites.  The published prjxray-db schema keys
# site_pins per TYPE with bare names -- the 275-file verification
# corpus (commit b47e478: 234 prjxray-db-openxc7 + 41 old prjuray-db
# zynqusp/site_types files) carries 51336 pin keys, none structured
# (SCHEMA_DECISION.md) -- so the comparison normalises both sides to
# the bare convention.  A bare key never matches the pattern (it would
# need the _X<col>Y<row>/ structure), so the normalisation is a no-op
# on published files.
SITE_PIN_PREFIX_RE = re.compile(
    r'^[A-Za-z0-9]+(?:_[A-Za-z0-9]+)*_X[0-9]+Y[0-9]+/')


def norm_site_pins(pins):
    """{bare pin: direction} of a site_pins dict whose keys may carry
    the hierarchical site prefix; returns (view, conflicts) where
    conflicts lists (pin, first, other) -- directions one side's own
    keys disagreed on once collapsed onto one bare pin (the legacy
    per-instance keys hid exactly this class of disagreement, so a
    conflict is reported, never silently deduped)."""
    view = {}
    conflicts = []
    for key in sorted(pins):
        bare = SITE_PIN_PREFIX_RE.sub('', key, count=1)
        d = pins[key].get('direction')
        if bare in view and view[bare] != d:
            conflicts.append((bare, view[bare], d))
        else:
            view[bare] = d
    return view, conflicts


def compare_site_types(o, px):
    """site_pins name + direction and site_pips key + from/to pairs of
    two site-type JSONs (prjxray-db schema; our additive fields ignored)
    -> per-type diff dict.  The pin keys are normalised to the bare
    per-type convention on both sides (norm_site_pins), so a legacy
    instance-prefixed export compares against a published bare-keyed
    one; pin_conflicts lists the directions one side's own keys
    disagreed on."""
    r = {
        'pins_ok': 0, 'pins_missing': [], 'pins_extra': [],
        'dir_mismatch': [], 'pin_conflicts': [],
        'pips_ok': 0, 'pips_missing': [], 'pips_extra': [],
        'pips_pair_diff': [],
    }
    op, oconf = norm_site_pins(o.get('site_pins', {}))
    pp, pconf = norm_site_pins(px.get('site_pins', {}))
    r['pin_conflicts'] = (
        [f'ours: site pin {n} instances disagree ({a!r} vs {b!r})'
         for n, a, b in oconf]
        + [f'prjxray: site pin {n} instances disagree ({a!r} vs {b!r})'
           for n, a, b in pconf])
    for name in sorted(set(op) & set(pp)):
        if op[name] == pp[name]:
            r['pins_ok'] += 1
        else:
            r['dir_mismatch'].append((name, op[name], pp[name]))
    r['pins_missing'] = sorted(set(op) - set(pp))
    r['pins_extra'] = sorted(set(pp) - set(op))
    kp = lambda d: {k: (v.get('from_pin'), v.get('to_pin'))
                    for k, v in d.items()}
    kp_o, kp_p = kp(o.get('site_pips', {})), kp(px.get('site_pips', {}))
    for key in sorted(set(kp_o) & set(kp_p)):
        if kp_o[key] == kp_p[key]:
            r['pips_ok'] += 1
        else:
            r['pips_pair_diff'].append((key, kp_o[key], kp_p[key]))
    r['pips_missing'] = sorted(set(kp_o) - set(kp_p))
    r['pips_extra'] = sorted(set(kp_p) - set(kp_o))
    return r


def report_site_types(st_dir, pxdb, devices):
    """The --site-types section: our site_type_*.json against the
    prjxray-db checkout, per family (site types are family level, so
    the sections are per family, not per device).  Series7 types are
    the ones with a prjxray-db counterpart; other families are listed
    as prjxray-only or ours-only when they exist in the checkout."""
    out = ['## Site types\n']
    w = out.append
    w('Our `site_type_*.json` against the prjxray-db checkout: '
      '`site_pins` name + direction sets and `site_pips` key sets with '
      'their from / to pairs (our additive `bels` / `alternate_types` '
      'fields are ignored).  Pin keys are normalised to the bare '
      'per-type convention on both sides (an instance-prefixed legacy '
      'export compares against the published keys; a direction '
      'disagreement between one side\'s own instance keys is a '
      'conflict, reported not deduped).  Pilot gate G3-3; US+ site '
      'types have no prjxray-db counterpart and stay ours-only.\n')
    ours = load_ours_sitetypes(st_dir)
    if not ours:
        w(f'No site_type_*.json in `{st_dir}` (run '
          'generic/dump_sitetypes.sh + export_sitetypes.py first).\n')
        return out
    seen = set()
    thin_fams = []
    for fam, _dev, _die, _path in devices:
        if fam in seen:
            continue
        seen.add(fam)
        pxtypes = px_sitetypes(pxdb, fam)
        if not pxtypes:
            # A family dir in the checkout without site_type files is a
            # thin checkout, not an absence of counterparts: recorded
            # so the ours-only list does not misread it.
            thin_fams.append(fam)
            continue
        shared = sorted(set(ours) & set(pxtypes))
        w(f'### {fam}\n')
        w(f'Site types: ours {len(ours)}, prjxray {len(pxtypes)}, '
          f'shared {len(shared)}.\n')
        w('| site type | pins ok | pins only (ours / px) | '
          'direction mismatches | pips ok | pips only (ours / px) | '
          'from/to diffs |')
        w('| --- | --- | --- | --- | --- | --- | --- |')
        bad = 0
        for st in shared:
            with open(pxtypes[st]) as f:
                px = json.load(f)
            r = compare_site_types(ours[st], px)
            bad += len(r['pins_missing']) + len(r['pins_extra']) \
                + len(r['dir_mismatch']) + len(r['pin_conflicts']) \
                + len(r['pips_missing']) + len(r['pips_extra']) \
                + len(r['pips_pair_diff'])
            ex = ', '.join(f'`{n}` {x!r} vs {y!r}'
                           for n, x, y in r['dir_mismatch'][:3])
            w(f'| {st} | {r["pins_ok"]} | '
              f'{len(r["pins_missing"])} / {len(r["pins_extra"])} | '
              f'{len(r["dir_mismatch"])}'
              + (f' ({ex})' if r['dir_mismatch'] else '')
              + f' | {r["pips_ok"]} | '
              f'{len(r["pips_missing"])} / {len(r["pips_extra"])} | '
              f'{len(r["pips_pair_diff"])} |')
        w('')
        if bad == 0:
            w('All shared site types match (G3-3 target: 0 '
              'unexplained deltas; prjxray\'s known gaps are listed '
              'per type above).\n')
        for st in shared:
            with open(pxtypes[st]) as f:
                px = json.load(f)
            r = compare_site_types(ours[st], px)
            diffs = []
            if r['pins_missing']:
                diffs.append('pins only in ours: '
                             + ', '.join(f'`{n}`'
                                         for n in r['pins_missing'][:6]))
            if r['pins_extra']:
                diffs.append('pins only in prjxray: '
                             + ', '.join(f'`{n}`'
                                         for n in r['pins_extra'][:6]))
            for n, x, y in r['dir_mismatch'][:6]:
                diffs.append(f'direction `{n}` {x!r} vs {y!r}')
            for c in r['pin_conflicts'][:6]:
                diffs.append(c)
            if r['pips_missing']:
                diffs.append('site PIPs only in ours: '
                             + ', '.join(f'`{k}`'
                                         for k in r['pips_missing'][:6]))
            if r['pips_extra']:
                diffs.append('site PIPs only in prjxray: '
                             + ', '.join(f'`{k}`'
                                         for k in r['pips_extra'][:6]))
            for k, x, y in r['pips_pair_diff'][:6]:
                diffs.append(f'`{k}` {x} vs {y}')
            if diffs:
                w(f'* `{st}`: ' + '; '.join(diffs))
        if shared:
            w('')
        only_px = sorted(set(pxtypes) - set(ours))
        if only_px:
            w('Site types only in prjxray-db: '
              + ', '.join(only_px[:24])
              + (f' (+{len(only_px) - 24} more)'
                 if len(only_px) > 24 else '') + '\n')
    only_ours = sorted(set(ours) - set(
        st for f in seen
        for st in px_sitetypes(pxdb, f)))
    if thin_fams:
        w('Checkout families without site_type_*.json (a thin checkout, '
          'not a real absence of counterparts): '
          + ', '.join(thin_fams) + '\n')
    if only_ours:
        w('Site types only in our export (no prjxray-db counterpart -- '
          'expected for UltraScale(Plus)): '
          + ', '.join(only_ours[:24])
          + (f' (+{len(only_ours) - 24} more)'
             if len(only_ours) > 24 else '') + '\n')
    return out


# ---------------------------------------------------------------------------
# Package pins (--package-pins): our package-pin export (generic/python/
# export_packagepins.py) against a prjxray-db / prjuray-db checkout --
# pilot gate G4-5.  Both DBs use the per-device-directory layout
# (<fam>/<part>/package_pins.csv; the old prjuray-db names the devices
# by part, e.g. zynqusp/xczu3eg-sfvc784-1-e), matched against our
# <part>.csv by full part name.


PP_FIELDS = ('bank', 'site', 'tile', 'pin_function')

# Part-name mapping (G4-5): our Vivado-canonical parts vs the reference
# DB's part directories.  Two layouts, verified over the checkouts: the
# Series7 concatenation (xa7s15cpga196-1I <-> xc7s15cpga196-1 / -1IL /
# -1Q / -2) and the dashed US+ / old-prjuray-db form
# (xazu1eg-sbva484-1-i <-> xczu3eg-sfvc784-1-e).  The mismatch
# originates in the reference's naming, not ours: openxc7/prjxray-db
# uses the commercial vendor part numbers where our build tree carries
# the Vivado-canonical automotive ones (SCHEMA_DECISION.md).  The
# mapping is registry-driven and conservative: the device of an
# exported part comes from the die registry (the parts.txt device
# column via dies.load()), the candidate reference devices are that
# device and its xa<->xc swap, and a match requires the same family
# directory, the device as a directory prefix, the same package (the
# exact remainder -- never a different package) and the same
# speed-grade digits; the temp letter ranks the candidates (exact,
# then the reference's grade-less base name, then any -- prjxray-db
# publishes byte-identical CSVs across the grades of a package,
# packagepins.py, so the ranking never changes the compared pins),
# and the report names the matched pair.


def swap_family_prefix(device):
    """xa7s15 -> xc7s15 and xc7s15 -> xa7s15 (the fork's "a" family
    prefix vs the vendor prefix; None when the device carries neither,
    so no swap is ever guessed)."""
    if device.startswith('xa'):
        return 'xc' + device[2:]
    if device.startswith('xc'):
        return 'xa' + device[2:]
    return None


def parse_part_tail(name):
    """(package, speed-grade digits, temp) of a part-name remainder,
    or None when it is not <package>[-<grade><qual>][-<temp>].  The
    package vocabulary of build/meta/parts.txt (every package of every
    family): [a-z]{3,4}[0-9]{3,4} -- cpga196, clg485, ffva676,
    sfvc784 ...; the grade is the leading digits (US+ qualifiers L/LV
    and the Series7 temp letters I/Q/IL rank, they do not key)."""
    m = re.match(r'^-?([a-z]{3,4}[0-9]{3,4})'
                 r'(?:-([0-9]+)([A-Za-z]*))?'
                 r'(?:-([A-Za-z]+))?$', name)
    if m is None:
        return None
    return m.group(1), m.group(2) or '', (m.group(3) or '') + \
        (m.group(4) or '')


def map_our_part(part, pxparts, owner):
    """(reference part directory, mapping note) for one of our exports
    in one family's reference part directories, or (None, None).

    ``owner`` is the part's (device, arch) from the die registry; only
    a device of the run's ARCH maps.  A candidate directory must start
    with the registry device or its family-prefix swap and its
    remainder must parse to the same package and the same speed-grade
    digits; the temp letter ranks the candidates (exact, then the
    reference's grade-less base name, then any)."""
    if owner is None or owner[1] != ARCH:
        return None, None
    dev = owner[0]
    if not part.startswith(dev):
        return None, None
    ours = parse_part_tail(part[len(dev):])
    if ours is None:
        return None, None
    pkg, grade, temp = ours
    devices = [dev]
    swap = swap_family_prefix(dev)
    if swap is not None:
        devices.append(swap)
    best = None
    for ref in sorted(pxparts):
        cand = next((c for c in devices if ref.startswith(c)), None)
        if cand is None:
            continue
        tail = parse_part_tail(ref[len(cand):])
        if tail is None or tail[0] != pkg or tail[1] != grade:
            continue
        rank = (0 if tail[2].lower() == temp.lower()
                else 1 if not tail[2] else 2)
        if best is None or (rank, ref) < (best[0], best[1]):
            best = (rank, ref, cand, tail[2])
    if best is None:
        return None, None
    rank, ref, cand, rtemp = best
    note = (f'{part} -> {ref}: device {dev}'
            + ('' if cand == dev else f' -> {cand}')
            + f', package {pkg}, speed grade {grade}, '
              f'temp {temp or "-"} vs {rtemp or "-"}')
    return ref, note


def load_ours_packagepins(pp_dir):
    """{part: {pin: (bank, site, tile, pin_function)}} of our
    package-pin export."""
    out = {}
    for path in sorted(glob.glob(os.path.join(pp_dir, '*.csv'))):
        part = os.path.basename(path)[:-len('.csv')]
        out[part] = pp.read_csv(path)
    return out


def compare_package_pins(ours, px):
    """Per-pin (bank, site, tile, pin_function) comparison of two
    package_pins.csv row sets -> ok / missing / extra / field-diff
    classification, with the old prjuray-db quirks named rather than
    counted as diffs:

    * an empty upstream bank vs our "-" (the SYSMONE4 normalization of
      our TCL) is an expected diff, counted separately;
    * pins only in ours whose SITE / TILE is transceiver-class are
      the old DB's silently dropped GT rows (fuzzers/005-pins/
      generate.tcl skips every pin whose get_sites is empty --
      whether ours has them is the G4-1 probe outcome; the function
      name alone would misclassify the Zynq PS-MGT pins);
    * pins only in prjxray-db are real missing rows (a bonding or
      extraction difference)."""
    r = {'ok': 0, 'bank_norm': 0, 'missing': [], 'extra': [],
         'gt_dropped': [], 'field_diff': []}
    for pin in sorted(set(ours) | set(px)):
        o = ours.get(pin)
        p = px.get(pin)
        if o is None:
            r['missing'].append((pin, p))
            continue
        if p is None:
            if pp.looks_gt(o[1] + o[2]):
                r['gt_dropped'].append((pin, o))
            else:
                r['extra'].append((pin, o))
            continue
        diffs = []
        norm = False
        for i, name in enumerate(PP_FIELDS):
            if o[i] != p[i]:
                if name == 'bank' and o[i] == '-' and p[i] == '':
                    norm = True
                else:
                    diffs.append(f'{name} {p[i]!r} (px) vs '
                                 f'{o[i]!r} (ours)')
        if diffs:
            r['field_diff'].append((pin, diffs))
        else:
            r['ok'] += 1
            if norm:
                r['bank_norm'] += 1
    return r


def report_package_pins(pp_dir, pxdb, owners=None):
    """The --package-pins section: our <part>.csv exports against the
    prjxray-db / prjuray-db checkout, per family, per shared part.

    ``owners`` maps our part names to their (device, arch) from the
    die registry; it enables the counterpart mapping (map_our_part)
    for the exports whose names differ from the reference's by the
    family prefix / the speed-temp suffix.  Without it only the exact
    part-directory names match (the pre-mapping behaviour)."""
    out = ['## Package pins\n']
    w = out.append
    w('Our `<part>.csv` exports against the prjxray-db / prjuray-db '
      'checkouts: per-pin `pin -> (bank, site, tile, pin_function)` '
      'tuples, ok / missing / extra / field-diff per part.  The old '
      'prjuray-db quirks are classified, not counted as diffs: its '
      'SYSMONE4 rows carry an empty bank (ours: `-`), and it silently '
      'dropped the fabric-GT rows whose `get_sites` was empty '
      '(fuzzers/005-pins/generate.tcl) -- pins only in ours with a '
      'transceiver-class site / tile are those drops.\n')
    if owners:
        w('Part directories match by exact name or through the die-'
          'registry counterpart mapping: the same silicon under the '
          'reference\'s vendor part numbers (family-prefix swap '
          'xa<->xc, same package, same speed-grade digits; the temp '
          'letter ranks, the reference\'s grade-less name the base) '
          '-- the matched pairs are listed per family.\n')
    ours = load_ours_packagepins(pp_dir)
    if not ours:
        w(f'No *.csv in `{pp_dir}` (run generic/dump_packagepins.sh + '
          'export_packagepins.py first).\n')
        return out
    matched = set()
    for fam in ARCH_FAMILIES[ARCH]:
        pxparts = {}
        for path in sorted(glob.glob(os.path.join(
                pxdb, fam, '*', 'package_pins.csv'))):
            pxparts[os.path.basename(os.path.dirname(path))] = path
        if not pxparts:
            continue
        pairs = {}
        for part in sorted(ours):
            if part in pxparts:
                pairs[part] = (part, None)
                continue
            ref, note = map_our_part(part, pxparts,
                                     (owners or {}).get(part))
            if ref is not None:
                pairs[part] = (ref, note)
        w(f'### {fam}\n')
        if not pairs:
            w('No part directory of this family matches an export of '
              'ours.\n')
            continue
        w('| part | pins ok | only in prjxray-db | GT drops '
          '(ours only) | other extras | field diffs |')
        w('| --- | --- | --- | --- | --- | --- |')
        results = {}
        norm_total = 0
        for part, (ref, _note) in pairs.items():
            matched.add(part)
            px = pp.read_csv(pxparts[ref])
            r = compare_package_pins(ours[part], px)
            results[part] = r
            norm_total += r['bank_norm']
            w(f'| {part} | {r["ok"]} | {len(r["missing"])} | '
              f'{len(r["gt_dropped"])} | {len(r["extra"])} | '
              f'{len(r["field_diff"])} |')
        w('')
        notes = [n for _ref, n in pairs.values() if n]
        if notes:
            w('Counterpart mapping (registry device + family-prefix '
              'swap, same package, same speed-grade digits):')
            for n in notes:
                w(f'* {n}')
            w('')
        if norm_total:
            w(f'Empty-bank normalizations: {norm_total} (the old '
              'DB\'s SYSMONE4 rows carry an empty bank field, ours '
              'the `-` marker -- expected, not a diff).\n')
        bad = [p for p in pairs
               if results[p]['missing'] or results[p]['extra']
               or results[p]['gt_dropped'] or results[p]['field_diff']]
        if not bad:
            w('All shared parts match pin-for-pin (G4-5 target: 0 '
              'unexplained deltas; Vivado-version drift and the '
              'classified old-DB quirks are the expected diffs).\n')
        for part in bad:
            r = results[part]
            diffs = []
            if r['missing']:
                diffs.append('pins only in prjxray-db: '
                             + ', '.join(f'`{p}`'
                                         for p, _ in r['missing'][:6]))
            if r['gt_dropped']:
                diffs.append('GT-class pins only in ours (the old DB '
                             'dropped them): '
                             + ', '.join(f'`{p}` ({o[1]})'
                                         for p, o in r['gt_dropped'][:6]))
            if r['extra']:
                diffs.append('pins only in ours: '
                             + ', '.join(f'`{p}`'
                                         for p, _ in r['extra'][:6]))
            for pin, dd in r['field_diff'][:6]:
                diffs.append(f'`{pin}`: ' + '; '.join(dd))
            if len(r['field_diff']) > 6:
                diffs.append(f'... {len(r["field_diff"]) - 6} more '
                             'field-diff pins')
            w(f'* `{part}`: ' + '; '.join(diffs))
        w('')
    unmatched = sorted(set(ours) - matched)
    if unmatched:
        w('Our exports without a counterpart part directory in the '
          'checkout: ' + ', '.join(unmatched[:24])
          + (f' (+{len(unmatched) - 24} more)'
             if len(unmatched) > 24 else '') + '\n')
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--prjxray-db', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--build', default=os.environ.get(
        'URAY_BUILD', os.path.join(URAY_DIR, 'build')))
    ap.add_argument('--db', help='default: <build>/db/Series7')
    ap.add_argument('--devices', help='comma separated prjxray devices')
    ap.add_argument('--arch', default='Series7',
                    help='Series7 (prjxray-db) or UltraScale(Plus) '
                    '(prjuray-db, implies --tilegrid-only)')
    ap.add_argument('--tilegrid-only', action='store_true',
                    help='compare the tile grids only (no bits)')
    ap.add_argument('--connectivity', nargs='?', const='', default=None,
                    metavar='DIR',
                    help='add a tile connectivity comparison section '
                         '(DIR: our connectivity export, default '
                         '<db>/connectivity)')
    ap.add_argument('--site-types', nargs='?', const='', default=None,
                    metavar='DIR',
                    help='add a site-type comparison section '
                         '(DIR: our site-type export, default '
                         '<db>/sitetypes; pilot gate G3-3)')
    ap.add_argument('--package-pins', nargs='?', const='', default=None,
                    metavar='DIR',
                    help='add a package-pin comparison section '
                         '(DIR: our package-pin export, default '
                         '<db>/packagepins; pilot gate G4-5)')
    args = ap.parse_args()
    os.environ['URAY_BUILD'] = args.build
    sys.path.insert(0, HERE)
    import dies as dieslib
    global ARCH, WORD
    ARCH = args.arch
    # prjuray-db counts offset / words in 16 bit units (a UltraScale(+)
    # CLB row is 48 bits = 3 words), prjxray-db in 32 bit words.
    WORD = 32 if ARCH == 'Series7' else 16
    if ARCH != 'Series7':
        args.tilegrid_only = True
    dbdir = args.db or os.path.join(args.build, 'db', ARCH)

    alldies = dieslib.load()
    # The die registry's ownership of every exported part: part ->
    # (device, arch) for the package-pin counterpart mapping (the
    # device is the registry device the part name starts with -- the
    # parts.txt device column DieInfo.parts was built from).
    owners = {}
    for d in alldies.values():
        for p in d.parts:
            dev = max((x for x in d.devices if p.startswith(x)),
                      key=len, default=d.name)
            owners.setdefault(p, (dev, d.arch))
    # Device aliases for the reference's vendor naming: the fork's
    # dies carry the "a" family prefix (xa7s15) where prjxray-db uses
    # the vendor prefix (xc7s15) -- same silicon, same family, and
    # only within one arch.  A name claimed by two dies of the arch
    # is dropped (never guess).
    aliases = {}
    banned = set()
    for d in alldies.values():
        if d.arch != ARCH:
            continue
        for dev in d.devices:
            for name in (dev, swap_family_prefix(dev)):
                if name is None or name in banned:
                    continue
                old = aliases.get(name)
                if old is None:
                    aliases[name] = d.name
                elif old != d.name:
                    banned.add(name)
                    del aliases[name]
    devices = []
    for fam in ARCH_FAMILIES[ARCH]:
        for path in sorted(glob.glob(os.path.join(
                args.prjxray_db, fam, '*', 'tilegrid.json'))):
            dev = os.path.basename(os.path.dirname(path))
            if args.devices and dev not in args.devices.split(','):
                continue
            die = None
            for d in alldies.values():
                # prjuray-db names devices by part
                if dev in d.devices or dev in d.parts:
                    die = d.name
            if die is None:
                # the vendor-prefix naming of the same silicon
                die = aliases.get(dev)
            devices.append((fam, dev, die, path))

    out = []
    w = out.append
    w('# Cross-check of the generic Series7 database against prjxray-db\n')
    w(f'* prjxray-db: `{os.path.abspath(args.prjxray_db)}`')
    rev = checkout_rev(args.prjxray_db)
    if rev:
        w(f'* prjxray-db commit: `{rev}`')
    w(f'* our database: `{os.path.abspath(dbdir)}`\n')

    tg_results = []
    summary = []
    tg_sections = []
    for fam, dev, die, path in devices:
        ours_path = os.path.join(dbdir, die or '-', 'tilegrid.json')
        if die is None or not os.path.exists(ours_path):
            summary.append((fam, dev, die, None))
            continue
        print(f'tilegrid {dev} vs {die}', file=sys.stderr)
        with open(path) as f:
            px = json.load(f)
        with open(ours_path) as f:
            ours = json.load(f)
        res = compare_tilegrid(px, ours)
        nwrong = sum(1 for c in res['cols'].values()
                     if any(p != o for p, o in c))
        print(f'summary {dev} {die}: regions {px_regions(res)} identical '
              f'{res["ok"] + res["ok_frames"]} missing '
              f'{sum(res["px_only"].values())} different '
              f'{res["regions"] - res["ok"] - res["ok_frames"]} '
              f'wrong grid columns {nwrong}', file=sys.stderr)
        tg_results.append(res)
        summary.append((fam, dev, die, res))
        sec = []
        report_tilegrid(sec, dev, die, res)
        tg_sections.append(sec)

    w('## Tile grid summary\n')
    w('"regions" are prjxray tile regions (CLB_IO_CLK / BLOCK_RAM); '
      '"identical" includes regions where only our frame count is larger '
      '(prjxray gives INT/HCLK tiles 26-28 minors, ours the whole frame '
      'column); "missing" regions have no region of the same block in our '
      'tile grid.\n')
    w('| family | prjxray device | our die | common tiles | regions | '
      'identical | missing | different | mismatching tile types '
      '(regions) |')
    w('| --- | --- | --- | --- | --- | --- | --- | --- | --- |')
    for fam, dev, die, res in summary:
        if res is None:
            w(f'| {fam} | {dev} | {die or "not a WebPACK die"} | - | - | - '
              f'| - | - | {"no tilegrid for our die" if die else ""} |')
            continue
        nreg = px_regions(res)
        ok = res['ok'] + res['ok_frames']
        miss = sum(res['px_only'].values())
        bad = collections.Counter()
        for (tt, b), c in res['by_type'].items():
            n = nbad(c)
            if n:
                bad[tt + ('/BRAM' if b else '')] += n
        badtxt = ', '.join(f'{t} ({n})' for t, n in bad.most_common(6))
        if len(bad) > 6:
            badtxt += f', +{len(bad) - 6} types'
        w(f'| {fam} | {dev} | {die} | {res["tiles"]} | {nreg} | '
          f'{ok} ({100.0 * ok / max(1, nreg):.1f}%) | {miss} | '
          f'{res["regions"] - ok} | {badtxt} |')
    w('')

    # Tile types mismatching in several dies.
    agg = collections.defaultdict(collections.Counter)
    dies_bad = collections.defaultdict(set)
    for (fam, dev, die, res) in summary:
        if res is None:
            continue
        for key, c in res['by_type'].items():
            agg[key].update(c)
            if nbad(c):
                dies_bad[key].add(die)
    rows = [(k, c) for k, c in agg.items()
            if nbad(c)]
    if rows:
        w('### Mismatching tile types over all dies\n')
        w('| tile type | block | ok | mismatches | dies |')
        w('| --- | --- | --- | --- | --- |')
        for (tt, b), c in sorted(rows, key=lambda x: (
                -nbad(x[1]), x[0])):
            mism = ', '.join(f'{k} {v}' for k, v in sorted(c.items())
                             if k != 'ok')
            w(f'| {tt} | {b} | {c.get("ok", 0)} | {mism} | '
              f'{", ".join(sorted(dies_bad[(tt, b)]))} |')
        w('')

    # Tile connectivity (--connectivity): our export vs prjxray-db.
    conn_lines = []
    if args.connectivity is not None:
        conn_dir = args.connectivity or os.path.join(dbdir,
                                                     'connectivity')
        if os.path.isdir(conn_dir):
            conn_lines = report_connectivity(conn_dir, args.prjxray_db,
                                             devices)
        else:
            print(f'no connectivity export {conn_dir}', file=sys.stderr)

    # Site types (--site-types): our export vs prjxray-db (G3-3).
    st_lines = []
    if args.site_types is not None:
        st_dir = args.site_types or os.path.join(dbdir, 'sitetypes')
        if os.path.isdir(st_dir):
            st_lines = report_site_types(st_dir, args.prjxray_db,
                                         devices)
        else:
            print(f'no site-type export {st_dir}', file=sys.stderr)

    # Package pins (--package-pins): our export vs prjxray-db (G4-5).
    pp_lines = []
    if args.package_pins is not None:
        pp_dir = args.package_pins or os.path.join(dbdir,
                                                   'packagepins')
        if os.path.isdir(pp_dir):
            pp_lines = report_package_pins(pp_dir, args.prjxray_db,
                                           owners)
        else:
            print(f'no package-pin export {pp_dir}', file=sys.stderr)

    if args.tilegrid_only:
        w('## Tile grid details\n')
        for sec in tg_sections:
            out.extend(sec)
        out.extend(conn_lines)
        out.extend(st_lines)
        out.extend(pp_lines)
        os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
        with open(args.out, 'w') as f:
            f.write('\n'.join(out) + '\n')
        print(f'wrote {args.out}', file=sys.stderr)
        return

    # Bits.
    print('loading prjxray segbits', file=sys.stderr)
    pxfeats, pxfams, conflicts, masks = load_px_segbits(args.prjxray_db)
    bit_sections = []
    bsum = []
    only_px_types = []
    for key in sorted(pxfeats):
        ttype, block = key
        ours, defaults, have = load_ours(dbdir, ttype, block)
        if not have:
            only_px_types.append(key)
            continue
        delta, dstat = pick_delta(tg_results, ttype, block)
        r = compare_bits(pxfeats[key], masks.get(key, set()), ours,
                         defaults, delta,
                         pick_shape(tg_results, ttype, block))
        sec = []
        report_bits(sec, key, pxfams[key], conflicts.get(key, 0), r, delta,
                    dstat)
        bit_sections.append(sec)
        bsum.append((key, r, delta))
    # Tile types prjxray documents as an alias of another type (*_SING,
    # *_BOT_UTURN): compare ours with the aliased type's segbits.
    aliases = {}
    for res in tg_results:
        aliases.update(res['alias'])
    for atype, (base, start) in sorted(aliases.items()):
        if (atype, 0) in pxfeats or (base, 0) not in pxfeats or start:
            continue
        ours, defaults, have = load_ours(dbdir, atype, 0)
        if not have:
            continue
        delta, dstat = pick_delta(tg_results, atype, 0)
        r = compare_bits(pxfeats[(base, 0)], masks.get((base, 0), set()),
                         ours, defaults, delta,
                         pick_shape(tg_results, atype, 0))
        sec = []
        report_bits(sec, (atype, 0), pxfams[(base, 0)],
                    conflicts.get((base, 0), 0), r, delta, dstat)
        sec.insert(1, f'Compared with prjxray alias type {base}.\n')
        bit_sections.append(sec)
        bsum.append(((atype, 0), r, delta))
    px_types = set(k[0] for k in pxfeats) | set(aliases)
    our_types = set()
    for path in glob.glob(os.path.join(dbdir, 'segbits_*.db')):
        base = os.path.basename(path)[len('segbits_'):-len('.db')]
        if base.startswith('opt_'):
            base = base[4:]
        our_types.add(base.split('.')[0].upper())

    w('## Bit summary\n')
    w('prjxray bits are mapped onto our region coordinates (frame, bit from '
      'the region start); "prjxray only" bits are used by some prjxray '
      'feature (set or `!`) but by no feature or default of ours, i.e. '
      'candidate undocumented bits for us; "outside" prjxray bits fall '
      'outside our region of the tile type (a tile grid difference).  '
      '"PIP names" counts prjxray PIPs `<TYPE>.<dst>.<src>` found as our '
      '`<TYPE>.<src>-><dst>` with identical / different set bits; "bit '
      'match" counts the other prjxray features with an our feature of '
      'identical set bits.\n')
    w('| tile type | block | prjxray feats | our feats | prjxray bits | '
      'our bits | common | prjxray only | outside | ours only | PIP names '
      'same/diff | bit match | delta |')
    w('| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- '
      '| --- | --- |')
    for (tt, b), r, delta in sorted(bsum, key=lambda x: -len(x[1]['px_only'])):
        w(f'| {tt} | {b} | {r["px_feats"]} | {r["our_feats"]} | '
          f'{r["px_bits"]} | {r["our_bits"]} | {r["common"]} | '
          f'{len(r["px_only"])} | {len(r["px_outside"])} | '
          f'{len(r["our_only"])} | '
          f'{len(r["pip_same"])}/{len(r["pip_diff"])} | '
          f'{len(r["bitmatch"])} | {delta} |')
    w('')
    if only_px_types:
        w('Tile types with prjxray segbits but no database of ours: ' +
          ', '.join(t + ('/BRAM' if b else '')
                    for t, b in only_px_types) + '\n')
    w('Tile types with a database of ours but no prjxray segbits: ' +
      ', '.join(sorted(our_types - px_types)) + '\n')

    w('## Tile grid details\n')
    for sec in tg_sections:
        out.extend(sec)
    out.extend(conn_lines)
    out.extend(st_lines)
    out.extend(pp_lines)
    w('## Bit details\n')
    for sec in bit_sections:
        out.extend(sec)

    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, 'w') as f:
        f.write('\n'.join(out) + '\n')
    print(f'wrote {args.out}', file=sys.stderr)


if __name__ == '__main__':
    main()
