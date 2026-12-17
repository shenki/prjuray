#!/usr/bin/env python3
# Copyright 2020-2026 F4PGA Authors
# SPDX-License-Identifier: Apache-2.0
"""Per-die required_features.fasm + raw-bits sidecar from the baseline.

Usage:
  export_required_features.py --die <die> [--db <root>] [--out DIR]

The US+ equivalent of 7-series' per-part ``required_features.fasm``
(spec 5B): the die's baseline (``designdata.DieFrames.base`` --
Vivado's empty-design stream, ``build/meta/base/<die>/baseline_crc.bit``)
decodes against the database:

* the bits features explain become FASM feature lines -- the required
  features a writer must not clear (one line per tile instance, the
  check.py/bit2fasm ``<tile instance>.<feature>`` shape);
* the bits no feature explains (and the baseline bits no tile region
  owns) go to the documented raw-bits sidecar
  ``required_bits_<die>.txt`` -- one ``0x<far> <word> <bit>`` line per
  physical bit, the honest answer to "the baseline has bits the
  vocabulary doesn't name".  fasm2frames auto-discovers both files in
  the die directory and applies the sidecar as an extra defaults-like
  layer below features.

Default output: the build tree's database die directory
(``<DB>/<arch>/<die>/``), where ``generic/export_db.sh`` stages it for
publication.  Build-tree mode only: the baseline lives in the build
tree.  Report: the baseline-bit breakdown (default-documented /
feature-explained / sidecar), the G5-3 evidence.
"""
import argparse
import json
import os
import sys

import numpy as np

import check
import dies as dieslib
import fasmnames
import mkdb


def export(die, dbdir, outdir):
    """The export itself; returns the report lines."""
    tg_path = os.path.join(dbdir, die.name, 'tilegrid.json')
    if not os.path.exists(tg_path):
        raise SystemExit(f'error: no tilegrid at {tg_path}')
    baseline = os.path.join(die.base_dir, 'baseline_crc.bit')
    if not os.path.exists(baseline):
        raise SystemExit(f'error: no baseline at {baseline} '
                         '(the export needs the build tree)')
    tiles = json.load(open(tg_path))
    col = mkdb.Collector(die, tiles)
    df = col.df
    db = check.Database(dbdir)
    ids = np.unique(df.base)
    pos, reg, code = col.rmap.pairs(ids)
    names = col.rmap.names(code.tolist())
    kidx_of, keys = check.col_region_keys(col)
    req = set()
    sidecar = set()
    n_default = n_feature = 0
    # group the pairs by region (the check.py decode accounting)
    order = np.argsort(reg, kind='stable')
    bounds = np.flatnonzero(np.diff(reg[order])) + 1
    for grp in np.split(order, bounds):
        if not len(grp):
            continue
        r = reg[grp[0]]
        tt, k = keys[kidx_of[r]]
        instance = col.regions[r][0]
        bits = {names[i] for i in grp.tolist()}
        matched, doc = db.decode(tt, k, bits)
        for m in matched:
            req.add(f'{instance}.{m.split(".", 1)[1]}')
        defaults = db.get(tt, k)[1]
        for i in grp.tolist():
            nm = names[i]
            if nm in doc:
                if nm in defaults:
                    n_default += 1
                else:
                    n_feature += 1
            else:
                far, w, b = df.decode_id(int(ids[pos[i]]))
                sidecar.add((far, w, b))
    # baseline bits no region owns (tileless rows): unowned, sidecar
    owned = set(pos.tolist())
    n_unowned = 0
    for p in range(len(ids)):
        if p not in owned:
            far, w, b = df.decode_id(int(ids[p]))
            sidecar.add((far, w, b))
            n_unowned += 1
    os.makedirs(outdir, exist_ok=True)
    fasm_path = os.path.join(outdir, 'required_features.fasm')
    with open(fasm_path, 'w') as f:
        text = '\n'.join(fasmnames.canonical_lines(req))
        f.write(text + '\n' if text else '')
    bits_path = os.path.join(outdir, f'required_bits_{die.name}.txt')
    with open(bits_path, 'w') as f:
        f.write('# Baseline bits no database feature explains (the '
                'required_features raw-bits sidecar, spec 5B): '
                '0x<far> <word> <bit> per line, applied by fasm2frames '
                'as a defaults-like layer below features.\n')
        for far, w, b in sorted(sidecar):
            f.write(f'0x{far:08X} {w} {b}\n')
    return [f'{die.name}: baseline bits {len(ids)}',
            f'default-documented {n_default}',
            f'feature-explained {n_feature}',
            f'sidecar {len(sidecar)} '
            f'(of which unowned {n_unowned})',
            f'required_features.fasm lines {len(req)}',
            f'-> {fasm_path}',
            f'-> {bits_path}']


def main():
    ap = argparse.ArgumentParser(
        description='Per-die required_features.fasm from the baseline '
                    '(docs/format/fasm.rst).')
    ap.add_argument('--die', required=True,
                    help='die of the die registry')
    ap.add_argument('--db', default=None, metavar='DIR',
                    help='database root (default: the die registry\'s '
                         '<DB>/<arch>)')
    ap.add_argument('--out', default=None, metavar='DIR',
                    help='output directory (default: the database die '
                         'directory, where export_db.sh stages it)')
    args = ap.parse_args()
    try:
        registry = dieslib.load()
    except (OSError, KeyError, ValueError) as e:
        raise SystemExit(f'error: no die registry (build tree?): {e}')
    if args.die not in registry:
        raise SystemExit(f'error: die {args.die} not in the registry '
                         f'({", ".join(sorted(registry)[:8])}...)')
    die = registry[args.die]
    dbdir = args.db or os.path.join(dieslib.DB, die.arch)
    if not os.path.isdir(os.path.join(dbdir, die.name)):
        raise SystemExit(f'error: no die directory {die.name} in {dbdir}')
    outdir = args.out or os.path.join(dbdir, die.name)
    for line in export(die, dbdir, outdir):
        print(line)
    return 0


if __name__ == '__main__':
    sys.exit(main())