#!/usr/bin/env python3
# Copyright 2020-2026 F4PGA Authors
# SPDX-License-Identifier: Apache-2.0
"""Configuration frame bits controlled by bitstream options (BITSTREAM.*),
from the option fuzzing bitstreams (generic/tcl/regfuzz.tcl).

Each option value becomes a feature of the tiles whose bits it changes:
  <outdir>/segbits_opt_<tile type>.db
      "<TYPE>.BITSTREAM.<option>=<value> <bit> ..."

=EXPLICIT encoding (maintainer decision 2026-12-19, Stage 1c): a bit
set for two or more values of the same option is a presence marker
("the option was explicitly set"; an explicit set-to-default sets
marker bits too -- review F3/C8) and is emitted once as
"<TYPE>.BITSTREAM.<option>=EXPLICIT", never inside a value feature
(split_markers).

--outdir is required and guarded (check_outdir): a git work tree root or
any path under a database/ directory is refused unless --allow-protected
(the published-DB incident class of 2026-12-19); build staging trees are
ordinary directories.  Outputs are written temp+rename (write_opt).
"""
import argparse
import collections
import glob
import json
import os

import bitstream
import mkdb as BD
import designdata as DD
import dies as dieslib


def check_outdir(path, allow):
    """Refuse protected destinations unless --allow-protected: a git
    work tree root (the published DB checkout is one -- the incident
    class of 2026-12-19, where an in-place rewrite propagated through
    hardlinked staging chains into it) or any path under a database/
    directory.  Build staging trees (build/db-*) are ordinary
    directories and pass without the flag."""
    real = os.path.realpath(path)
    problems = []
    if os.path.isdir(os.path.join(real, '.git')):
        problems.append('a git work tree root')
    if 'database' in real.split(os.sep):
        problems.append('under a database/ directory')
    if problems and not allow:
        raise SystemExit(
            f'error: --outdir {path} is {" and ".join(problems)} -- '
            'refusing to write into the published-DB incident class '
            '(pass --allow-protected if this is intentional)')


def split_markers(res):
    """The =EXPLICIT encoding (maintainer decision 2026-12-19, Stage
    1c): a bit set for TWO OR MORE values of the same option is a
    presence marker ("the option was explicitly set" -- review F3/C8:
    an explicit set-to-default sets marker bits too), never part of a
    value feature's identity.  Shared bits move to a single
    OPTION=EXPLICIT feature; value features keep their exclusive bits
    (a value whose bits are all shared emits no value feature).
    Returns a new res dict; counts keep the correlate's per-feature
    tallies (EXPLICIT features have no count entry -- informational)."""
    feat_bits = res['feat_bits']
    per_opt = collections.defaultdict(dict)
    for feat, bits in feat_bits.items():
        opt, _, val = feat.partition('=')
        per_opt[opt][val] = bits
    shared = set()
    explicit = collections.defaultdict(list)
    for opt, vals in per_opt.items():
        count = collections.Counter()
        for bits in vals.values():
            for b in bits:
                count[b] += 1
        for b, n in count.items():
            if n >= 2:
                shared.add((opt, b))
                explicit[opt].append(b)
    out = {}
    for feat, bits in feat_bits.items():
        opt, _, _ = feat.partition('=')
        keep = [b for b in bits if (opt, b) not in shared]
        if keep:
            out[feat] = keep
    for opt, bits in explicit.items():
        out[f'{opt}=EXPLICIT'] = sorted(set(bits))
    return dict(res, feat_bits=out)


def write_opt(outdir, tt, k, res):
    """segbits_opt_<suffix>.db via temp+rename: the destination gets a
    fresh inode, so a hardlinked staging tree cannot propagate the
    rewrite into its links (the mkdb write_db pattern, commit b67c51e;
    review finding F4).  Returns the path written."""
    suffix = tt.lower() + (f'.{k}' if k else '')
    path = os.path.join(outdir, f'segbits_opt_{suffix}.db')
    tmp = f'{path}.{os.getpid()}.tmp'
    with open(tmp, 'w') as f:
        for feat in sorted(res['feat_bits']):
            bits = sorted(b for b in res['feat_bits'][feat]
                          if not b.startswith('!'))
            if bits:
                f.write(f'{tt}.BITSTREAM.{feat} {" ".join(bits)}\n')
    os.replace(tmp, path)
    return path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--die', required=True)
    ap.add_argument('--dirs', required=True, nargs='+')
    ap.add_argument('--outdir', required=True,
                    help='write the segbits_opt_*.db files here (no '
                         'default -- the published DB is never a target; '
                         'see --allow-protected)')
    ap.add_argument('--allow-protected', action='store_true',
                    help='permit an outdir that is a git work tree root '
                         'or under a database/ directory')
    args = ap.parse_args()
    check_outdir(args.outdir, args.allow_protected)
    die = dieslib.load()[args.die]
    dbdir = os.path.join(dieslib.DB, die.arch)
    outdir = args.outdir
    tg = json.load(open(os.path.join(dbdir, die.name, 'tilegrid.json')))
    col = BD.Collector(die, tg)
    runs = []
    for d in args.dirs:
        for opts in sorted(glob.glob(os.path.join(d, 'r*.opts'))):
            bit = opts[:-5] + '.bit'
            if not os.path.exists(bit):
                continue
            frames = bitstream.frames_sequential(bit, die.arch, col.df.frames)
            far, word, b = bitstream.set_bits(frames, die.arch)
            ids = col.df.bit_ids(far, word, b)
            feats = set()
            for line in open(opts):
                p = line.split()
                if len(p) == 2:
                    feats.add(f'{p[0]}={p[1]}')
            runs.append((feats, set(ids.tolist())))
    common = set.intersection(*(s for _, s in runs))
    union = set.union(*(s for _, s in runs))
    varying = union - common
    print('runs', len(runs), 'varying frame bits', len(varying))
    import numpy as np
    per_type = collections.defaultdict(list)
    touched = set()
    vids = np.array(sorted(varying), dtype=np.int64)
    rb_all = col.region_bits(vids)
    for i in rb_all:
        touched.add(i)
    for feats, ids in runs:
        sel = np.array(sorted(varying & ids), dtype=np.int64)
        rb = col.region_bits(sel)
        for i in touched:
            tt = col.regions[i][1]
            k = col.tile_regions[col.regions[i][0]].index(i)
            per_type[(tt, k)].append((feats, rb.get(i, [])))
    for (tt, k), samples in per_type.items():
        res = split_markers(BD.correlate(samples))
        write_opt(outdir, tt, k, res)
        print(tt, k, 'features', len(res['feat_bits']), 'unexplained',
              len(res['unexplained']))
    unowned = col.unowned(vids)
    print('varying bits outside tiles', unowned)


if __name__ == '__main__':
    main()
