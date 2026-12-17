# Copyright 2020-2026 F4PGA Authors
# SPDX-License-Identifier: Apache-2.0
"""Query and validate a prjuray bit database.

The database (e.g. a checkout of prjuray-db-ultrascaleplus) holds, per
architecture:

* ``segbits_<tiletype>.db`` — one line per feature:
  ``<TYPE>.<feature> <frame>_<bit> ... !<frame>_<bit> ...``
  (bare bits are set by the feature, ``!``-prefixed bits must be clear;
  ``<frame>`` is the 2-digit minor within the tile's frame column and
  ``<bit>`` the 3-digit offset — see generic/python/regionmap.py)
* ``defaults_<tiletype>.db`` — bits set in every unused instance
* ``registers.db`` / ``registers.txt`` — BITSTREAM.* option -> register
  bit effects (see generic/python/regdb.py)
* ``<die>/tilegrid.json`` — every tile: ``{type, gx, gy, bits: [{base,
  block, col, frames, half, row, offset, nbits}]}`` where ``base`` is the
  FAR of minor 0 and ``frames`` the minor count
* ``<die>/colmap.json`` — grid-column -> frame-column map

Usage::

    dbquery.py stats                          # database overview
    dbquery.py types                          # tile types + coverage gaps
    dbquery.py features CLEL_L [--grep RE]    # segbit features of a type
    dbquery.py defaults CLEL_L                # default bits of a type
    dbquery.py tiles --type CLEL_L [--die D]  # tiles of a type
    dbquery.py tile CLEL_L_X0Y0 [--die D]     # one tile's regions
    dbquery.py far 0x04C16800 [--die D]       # which tile owns a FAR
    dbquery.py registers [--grep RE]          # option -> register bits

``--db`` (or ``URAY_DB``) selects the database root; the default is
``database/prjuray-db-ultrascaleplus`` under the repository root.
"""
import argparse
import collections
import glob
import json
import os
import re
import sys

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
DEFAULT_DB = os.path.join(REPO_ROOT, 'database',
                          'prjuray-db-ultrascaleplus')


def db_path(args):
    p = args.db or os.environ.get('URAY_DB', DEFAULT_DB)
    if not os.path.isdir(p):
        raise SystemExit(f'error: database not found: {p} '
                         f'(use --db or URAY_DB)')
    return p


def find_dies(root):
    """Die directories containing a tilegrid.json."""
    out = []
    for entry in sorted(os.listdir(root)):
        d = os.path.join(root, entry)
        if os.path.isdir(d) and os.path.exists(
                os.path.join(d, 'tilegrid.json')):
            out.append(entry)
    return out


def segbits_path(root, ttype, k=None):
    suffix = ttype.lower() + (f'.{k}' if k else '')
    p = os.path.join(root, f'segbits_{suffix}.db')
    return p if os.path.exists(p) else None


def iter_segbits(root, ttype, k=None):
    """Yield (feature_name, set_bits, clear_bits) from segbits files."""
    p = segbits_path(root, ttype, k)
    if p is None:
        return
    for line in open(p):
        parts = line.split()
        if not parts:
            continue
        name = parts[0]
        bits = parts[1:]
        set_bits = [b for b in bits if not b.startswith('!')]
        clear_bits = [b[1:] for b in bits if b.startswith('!')]
        yield name, set_bits, clear_bits


def load_tilegrid(root, die):
    path = os.path.join(root, die, 'tilegrid.json')
    with open(path) as f:
        return json.load(f)


def build_far_index(tilegrid, arch='UltraScalePlus'):
    """(block, half, row, col) -> [(tile, region)] for FAR ownership."""
    import bitstream
    index = collections.defaultdict(list)
    for tile, info in tilegrid.items():
        for reg in info.get('bits', []):
            base = int(reg['base'], 16) if isinstance(reg['base'], str) \
                else reg['base']
            block, _half, row, col, _minor = bitstream.far_fields(
                arch, base)
            key = (block, reg.get('half', 0), row, col)
            index[key].append((tile, reg))
    return index


def find_owner(index, arch, far):
    """Tiles whose regions contain the given FAR."""
    import bitstream
    block, half, row, col, minor = bitstream.far_fields(arch, far)
    out = []
    for tile, reg in index.get((block, half, row, col), ()):
        if minor < reg['frames']:
            out.append((tile, reg))
    return out


# ---------------------------------------------------------------------------
# subcommands
# ---------------------------------------------------------------------------

def cmd_stats(args):
    root = db_path(args)
    segs = sorted(glob.glob(os.path.join(root, 'segbits_*.db')))
    defs = sorted(glob.glob(os.path.join(root, 'defaults_*.db')))
    empty = [os.path.basename(p) for p in segs
             if os.path.getsize(p) == 0]
    dies = find_dies(root)
    total_features = 0
    for p in segs:
        with open(p) as f:
            total_features += sum(1 for _ in f)
    print(f'database: {root}')
    print(f'tile types with segbits files: {len(segs)}')
    print(f'  empty (no bits documented): {len(empty)}')
    for e in empty:
        print(f'    - {e}')
    print(f'defaults files: {len(defs)}')
    print(f'dies with tilegrid.json: {len(dies)}'
          + (f' ({", ".join(dies)})' if dies and args.verbose else ''))
    print(f'total features across segbits files: {total_features}')
    for extra in ('registers.db', 'registers.txt', 'devices.json'):
        p = os.path.join(root, extra)
        if os.path.exists(p):
            print(f'{extra}: {os.path.getsize(p)} bytes')
    return 0


def cmd_types(args):
    root = db_path(args)
    rows = []
    for p in sorted(glob.glob(os.path.join(root, 'segbits_*.db'))):
        base = os.path.basename(p)[len('segbits_'):-len('.db')]
        ttype = base.split('.')[0].upper()
        region = base.split('.')[1] if '.' in base else ''
        size = os.path.getsize(p)
        n = 0
        if size:
            with open(p) as f:
                n = sum(1 for _ in f)
        rows.append((ttype, region, size, n, p))
    print(f"{'TYPE':24} {'REGION':7} {'BYTES':>9} {'FEATURES':>9}")
    for ttype, region, size, n, _ in rows:
        flag = '  <-- EMPTY' if size == 0 else ''
        print(f'{ttype:24} {region:7} {size:9d} {n:9d}{flag}')
    return 0


def cmd_features(args):
    root = db_path(args)
    k = args.region
    found = False
    pat = re.compile(args.grep) if args.grep else None
    n = 0
    for name, set_bits, clear_bits in iter_segbits(root, args.type, k):
        if pat and not pat.search(name):
            continue
        found = True
        n += 1
        if args.limit and n > args.limit:
            print(f'... (limited to {args.limit}; drop --limit)')
            break
        line = f'{name}: ' + ' '.join(set_bits)
        if clear_bits:
            line += '  !' + ' !'.join(clear_bits)
        print(line)
    if not found:
        p = segbits_path(root, args.type, k)
        if p is None:
            raise SystemExit(f'error: no segbits file for {args.type}'
                             f'{f".{k}" if k else ""} in {root}')
        print('(no matching features)')
    return 0


def cmd_defaults(args):
    root = db_path(args)
    suffix = args.type.lower() + (f'.{args.region}' if args.region else '')
    p = os.path.join(root, f'defaults_{suffix}.db')
    if not os.path.exists(p):
        raise SystemExit(f'error: no defaults file for {args.type}')
    for line in open(p):
        if line.strip():
            print(line.rstrip())
    return 0


def cmd_tiles(args):
    root = db_path(args)
    dies = [args.die] if args.die else find_dies(root)
    if not dies:
        raise SystemExit('error: no dies with tilegrid.json found')
    total = 0
    for die in dies:
        tg = load_tilegrid(root, die)
        hits = [(name, info) for name, info in tg.items()
                if info.get('type', '').upper() == args.type.upper()]
        total += len(hits)
        if not args.quiet:
            for name, info in sorted(hits):
                nreg = len(info.get('bits', []))
                print(f'{die}: {name}  (gx={info["gx"]} gy={info["gy"]} '
                      f'regions={nreg})')
    print(f'total {args.type} tiles: {total}'
          + ('' if args.quiet else f' across {len(dies)} die(s)'))
    return 0


def cmd_tile(args):
    root = db_path(args)
    dies = [args.die] if args.die else find_dies(root)
    for die in dies:
        tg = load_tilegrid(root, die)
        if args.tile in tg:
            info = tg[args.tile]
            print(f'{die}: {args.tile}  type={info.get("type")} '
                  f'gx={info.get("gx")} gy={info.get("gy")}')
            for i, reg in enumerate(info.get('bits', [])):
                base = reg['base']
                base = base if isinstance(base, str) else f'{base:08X}'
                print(f'  region[{i}]: block={reg["block"]} row={reg["row"]} '
                      f'col={reg["col"]} half={reg.get("half", 0)} '
                      f'frames={reg["frames"]} base=0x{int(base, 16):08X} '
                      f'offset={reg["offset"]} nbits={reg["nbits"]}')
            return 0
    raise SystemExit(f'error: tile {args.tile} not found in {dies}')


def cmd_far(args):
    root = db_path(args)
    arch = args.arch or 'UltraScalePlus'
    die = args.die or (find_dies(root) or [None])[0]
    if die is None:
        raise SystemExit('error: no die with tilegrid.json found')
    far = int(args.far, 0)
    tg = load_tilegrid(root, die)
    index = build_far_index(tg, arch)
    owners = find_owner(index, arch, far)
    import bitstream
    b, h, r, c, m = bitstream.far_fields(arch, far)
    print(f'FAR 0x{far:08X} [{arch}] -> block={b} row={r} col={c} '
          f'minor={m} (die {die})')
    if not owners:
        print('  no tile owns this FAR')
        return 1
    for tile, reg in owners:
        info = tg[tile]
        print(f'  owned by {tile} (type={info.get("type")}) '
              f'frames={reg["frames"]} offset={reg["offset"]} '
              f'nbits={reg["nbits"]}')
    return 0


def cmd_registers(args):
    root = db_path(args)
    pat = re.compile(args.grep) if args.grep else None
    p = os.path.join(root, 'registers.db')
    if not os.path.exists(p):
        raise SystemExit('error: no registers.db in database')
    n = 0
    for line in open(p):
        if pat and not pat.search(line):
            continue
        print(line.rstrip())
        n += 1
        if args.limit and n >= args.limit:
            print(f'... (limited to {args.limit})')
            break
    if n == 0:
        print('(no matching register options)')
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--db', default=None,
                    help='database root (default: URAY_DB or '
                         'database/prjuray-db-ultrascaleplus)')
    sub = ap.add_subparsers(dest='cmd', required=True)

    s = sub.add_parser('stats', help='database overview')
    s.add_argument('--verbose', '-v', action='store_true')
    s.set_defaults(fn=cmd_stats)

    t = sub.add_parser('types', help='tile types and coverage gaps')
    t.set_defaults(fn=cmd_types)

    f = sub.add_parser('features', help='segbits features of a tile type')
    f.add_argument('type')
    f.add_argument('--grep', default=None)
    f.add_argument('--limit', type=int, default=0)
    f.add_argument('--region', default=None,
                   help='region index k for multi-region types (bram.1)')
    f.set_defaults(fn=cmd_features)

    d = sub.add_parser('defaults', help='default bits of a tile type')
    d.add_argument('type')
    d.add_argument('--region', default=None)
    d.set_defaults(fn=cmd_defaults)

    tl = sub.add_parser('tiles', help='tiles of a type')
    tl.add_argument('--type', required=True)
    tl.add_argument('--die', default=None)
    tl.add_argument('--quiet', '-q', action='store_true')
    tl.set_defaults(fn=cmd_tiles)

    ti = sub.add_parser('tile', help='one tile\'s regions')
    ti.add_argument('tile')
    ti.add_argument('--die', default=None)
    ti.set_defaults(fn=cmd_tile)

    fr = sub.add_parser('far', help='which tile owns a FAR')
    fr.add_argument('far')
    fr.add_argument('--die', default=None)
    fr.add_argument('--arch', default=None,
                    choices=('Series7', 'UltraScale', 'UltraScalePlus'))
    fr.set_defaults(fn=cmd_far)

    rg = sub.add_parser('registers', help='BITSTREAM option -> reg bits')
    rg.add_argument('--grep', default=None)
    rg.add_argument('--limit', type=int, default=0)
    rg.set_defaults(fn=cmd_registers)

    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == '__main__':
    sys.exit(main())