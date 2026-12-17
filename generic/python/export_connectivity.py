#!/usr/bin/env python3
# Copyright 2020-2026 F4PGA Authors
# SPDX-License-Identifier: Apache-2.0
"""Export the tile connectivity of an architecture (connectivity.py CLI).

Inputs are the raw dumps of generic/tcl/dump_connectivity.tcl
(build/meta/connectivity/<die>.txt, run on a Vivado machine by
generic/dump_connectivity.sh).  Output (build/db/<arch>/connectivity/):

* tile_type_<TYPE>.json per tile type (prjxray-db schema, see
  connectivity.py), tileconn.json (arch level: the union over the dies)
  and per die <die>/tileconn.json
* <die>/tilegrid_nextpnr.json with --tilegrid-adapter: the die's tile
  grid in the nextpnr shape (Vivado grid coordinates and site lists from
  build/meta/tiles/<die>.tsv; the frame-oriented tilegrid.json of the
  bit database is left untouched)
* .digests: per output file the digest of its input records, so an
  unchanged type is not rewritten (the mkdb task-reuse convention)
* a consistency report (--report, default build/logs/connectivity_
  <arch>.md): per-type pip / wire census against the NUM_ARCS of
  build/meta/types/<die>.txt, multi-instance disagreements, the segbits
  join statistics, tileconn sanity and the type coverage gaps.

Options: --types <regex> filters the tile types; --node-map
<int_nodes_<arch>.txt> cross-checks the tileconn against the flow's
trusted INT node map (pilot gate G1-6: matched / missing / unexpected
entries in the report); --timing annotates wires and pips with speed
model values (wire res/cap, pip src_to_dst delay) from the timing dump
of build/timing/<version>/<arch>/<die>/ (off by default: consumers
treat absent timing as 0); --no-cache rewrites every file.
"""
import argparse
import collections
import glob
import hashlib
import json
import os
import re
import sys

import connectivity as conn

HERE = os.path.dirname(os.path.abspath(__file__))
URAY_DIR = os.path.dirname(os.path.dirname(HERE))
BUILD = os.environ.get('URAY_BUILD', os.path.join(URAY_DIR, 'build'))
EXPORT_VERSION = 1

SAMPLE = 12  # report examples per category


def raw_path(raw_dir, die):
    return os.path.join(raw_dir, die + '.txt')


def file_digest(path):
    """sha256 of a file's contents."""
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def load_digests(outdir):
    path = os.path.join(outdir, '.digests')
    if os.path.exists(path):
        try:
            with open(path) as f:
                d = json.load(f)
            if d.get('version') == EXPORT_VERSION:
                return d
        except (ValueError, OSError):
            pass
    return {'version': EXPORT_VERSION, 'files': {}}


def write_out(path, obj, digests, key, obj_digest, inputs, no_cache,
              sort_keys=True):
    """Write a JSON output file unless its contents are unchanged: the
    sidecar records, per file, the digest of the output contents and of
    its input files (the raw dumps / tiles TSV, spec 4.2 -- the mkdb
    task-reuse convention), so a raw dump change only rewrites the tile
    types its records feed.  Returns True when written."""
    entry = {'content': obj_digest, 'inputs': inputs}
    old = digests['files'].get(key)
    if (not no_cache and isinstance(old, dict)
            and old.get('content') == obj_digest and os.path.exists(path)):
        digests['files'][key] = entry
        return False
    conn.write_json(path, obj, sort_keys=sort_keys)
    digests['files'][key] = entry
    return True


def digest_of(obj):
    return hashlib.sha256(
        (json.dumps(obj, sort_keys=True, default=sorted)).encode()
    ).hexdigest()


def read_types_txt(path):
    """build/meta/types/<die>.txt -> {type: (count, npips, nsites,
    nwires)} (dump_types.tcl tiletype records)."""
    out = {}
    if not os.path.exists(path):
        return out
    with open(path) as f:
        for line in f:
            p = line.split()
            if p and p[0] == 'tiletype' and len(p) >= 7:
                out[p[1]] = (int(p[2]), int(p[4]), int(p[5]), int(p[6]))
    return out


def load_timing(arch, dies, build):
    """{(tile type, kind, name): timing value} from the timing dumps
    (timing.py json output): per tile type the most common speed index
    row of the die's tiles, resolved through the speed model tables.
    kind is "wires" (-> {"res", "cap"}) or "pips" (-> {"delay": [...]}).
    Dies without a timing dump are skipped (counted in the report)."""
    import numpy as np
    root = os.environ.get('URAY_TIMING') or os.path.join(build, 'timing')
    if not os.path.isdir(root):
        return {}, 0
    out = {}
    missing = 0
    for die in dies:
        dirs = sorted(glob.glob(os.path.join(root, '*', arch, die)))
        if not dirs:
            missing += 1
            continue
        d = dirs[0]
        npz_path = os.path.join(d, 'tile_timing.npz')
        if not os.path.exists(npz_path):
            missing += 1
            continue
        models = {}
        for path in glob.glob(os.path.join(d, 'speed_models', '*.json')):
            with open(path) as f:
                for m in json.load(f).values():
                    models[m['index']] = m
        z = np.load(npz_path, allow_pickle=False)
        for ttype in {k.split(':')[0] for k in z.files}:
            if f'{ttype}:pips:names' not in z.files:
                continue
            for kind in ('pips', 'wires'):
                names = z[f'{ttype}:{kind}:names']
                variants = z[f'{ttype}:{kind}:variants']
                counts = collections.Counter(map(tuple, variants))
                row = max(counts, key=counts.get)
                for j, name in enumerate(names):
                    idx = int(row[j])
                    m = models.get(idx)
                    if m is None:
                        continue
                    if kind == 'wires':
                        res, cap = m.get('WIRE_RES'), m.get('WIRE_CAP')
                        if res or cap:
                            out[(ttype, kind, name)] = {
                                'res': '%.3f' % (res or 0.0),
                                'cap': '%.3f' % (cap or 0.0),
                            }
                    else:
                        delays = [m.get(k) for k in
                                  ('FAST_MIN', 'FAST_MAX', 'SLOW_MIN',
                                   'SLOW_MAX')]
                        if all(v is not None for v in delays):
                            out[(ttype, kind, name)] = {
                                'delay': ['%.3f' % v for v in delays],
                            }
    return out, missing


def census(records, types_txt):
    """Per tile type of one die: instance / pip / wire counts against
    the NUM_ARCS and wire count of build/meta/types/<die>.txt (the
    per-instance pip count must equal NUM_ARCS -- pilot gate G1-2)."""
    by_type = collections.defaultdict(list)
    for tile, t in records['tiles'].items():
        by_type[t['type']].append(tile)
    n_wires = collections.Counter(t for (t, _) in records['wires'])
    n_pips = collections.Counter(t for (t, _) in records['pips'])
    rows = []
    for tt in sorted(by_type):
        tiles = sorted(by_type[tt])
        npips = sum(n_pips[t] for t in tiles)
        nwires = sum(n_wires[t] for t in tiles)
        exp = types_txt.get(tt)
        rows.append({
            'type': tt,
            'instances': len(tiles),
            'pips': npips,
            'wires': nwires,
            'num_arcs': exp[1] if exp else None,
            'num_wires': exp[3] if exp else None,
            'mismatch': (exp is not None and
                         (npips != exp[1] * len(tiles) or
                          nwires != exp[3] * len(tiles))),
        })
    return rows


def merge_tileconn(per_die):
    """Union the per-die tileconn entries into the arch level one
    (entries of different dies merge by (tile types, delta); identical
    until SLR findings force per-die files, spec Q3)."""
    entries = collections.defaultdict(set)
    for die, (tileconn, _) in sorted(per_die.items()):
        for e in tileconn:
            key = (tuple(e['tile_types']), tuple(e['grid_deltas']))
            for p in e['wire_pairs']:
                entries[key].add(tuple(p))
    out = []
    for key in sorted(entries):
        tt0, tt1 = key[0]
        dx, dy = key[1]
        pairs = entries[key]
        out.append({
            'grid_deltas': [dx, dy],
            'tile_types': [tt0, tt1],
            'wire_pairs': sorted((list(p) for p in pairs),
                                 key=lambda p: tuple(
                                     map(int, re.findall(r'\d+',
                                                         ' '.join(p))))),
        })
    return out


def tileconn_problems(tileconn, protos):
    """Wire pairs whose wire is not in either tile type's wire set (a
    bug); entries of tile types outside the exported set are skipped
    (a --types filter dumps only part of the types)."""
    problems = []
    for e in tileconn:
        tt0, tt1 = e['tile_types']
        if tt0 not in protos or tt1 not in protos:
            continue
        w0 = protos[tt0]['wires']
        w1 = protos[tt1]['wires']
        for p in e['wire_pairs']:
            if p[0] not in w0 or p[1] not in w1:
                problems.append((e['tile_types'], list(p)))
    return problems


def parse_node_map(path):
    """The int_nodes_<arch>.txt node map (generic/data/, consumed by
    features.py _park_data in the same format): [(wire, dx, dy, wire2)]
    -- the wires of one INT node in other INT tiles, dx/dy in INT_X/Y
    tile-name (= grid) coordinates."""
    out = []
    with open(path) as f:
        for line in f:
            if line.startswith('#') or not line.strip():
                continue
            w, dx, dy, w2 = line.split()
            out.append((w, int(dx), int(dy), w2))
    return out


def node_map_diff(node_map, tileconn, tile_type='INT'):
    """Pilot gate G1-6 as a one-command check: every node-map line
    (wire dx dy wire) must appear in the tileconn as a pair of two
    <tile_type> tiles at that grid delta.  Comparison semantics: a
    canonical tileconn entry stores each wire pair sorted and the delta
    from the smaller (type, wire, coord) side, and the map has no
    absolute coordinates, so a line matches an entry whose delta is
    (dx, dy) or (-dx, -dy) and whose unordered pair is {wire, wire2}.
    "unexpected" counts tileconn INT-INT pairs no map line covers --
    expected to be numerous (the hand-made map is a trusted subset, not
    the full graph); "missing" is what G1-6 requires to be ~0, which
    needs near-full <tile_type> density in the dump (both tiles of each
    node dumped)."""
    present = set()
    int_int = 0
    for e in tileconn:
        if e['tile_types'] != [tile_type, tile_type]:
            continue
        dx, dy = e['grid_deltas']
        for w0, w1 in e['wire_pairs']:
            present.add((dx, dy, frozenset((w0, w1))))
            int_int += 1
    covered = set()
    matched = 0
    missing = []
    for w, dx, dy, w2 in node_map:
        fs = frozenset((w, w2))
        if (dx, dy, fs) in present or (-dx, -dy, fs) in present:
            matched += 1
            covered.add((dx, dy, fs))
            covered.add((-dx, -dy, fs))
        elif len(missing) < SAMPLE:
            missing.append((w, dx, dy, w2))
    unexpected = sorted(p for p in present if p not in covered)
    return {
        'lines': len(node_map),
        'matched': matched,
        'missing_count': len(node_map) - matched,
        'missing_examples': missing,
        'unexpected_count': len(unexpected),
        'unexpected_examples': [
            ((dx, dy), sorted(fs)) for dx, dy, fs in unexpected[:SAMPLE]
        ],
        'int_int_pairs': int_int,
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--arch', required=True)
    ap.add_argument('--dies', required=True,
                    help='comma separated dies to export')
    ap.add_argument('--out',
                    help='default <build>/db/<arch>/connectivity')
    ap.add_argument('--raw-dir',
                    help='default <build>/meta/connectivity')
    ap.add_argument('--types', help='tile type regex to export')
    ap.add_argument('--timing', action='store_true',
                    help='annotate wires / pips with speed model values')
    ap.add_argument('--tilegrid-adapter', action='store_true',
                    help='write per-die nextpnr-shape tilegrid.json')
    ap.add_argument('--node-map',
                    help='cross-check the tileconn against an '
                         'int_nodes_<arch>.txt node map (pilot gate '
                         'G1-6): report matched / missing / unexpected '
                         'INT-INT entries')
    ap.add_argument('--report',
                    help='default <build>/logs/connectivity_<arch>.md')
    ap.add_argument('--no-cache', action='store_true',
                    help='rewrite every output file')
    args = ap.parse_args()

    build = BUILD
    raw_dir = args.raw_dir or os.path.join(build, 'meta', 'connectivity')
    outdir = args.out or os.path.join(build, 'db', args.arch,
                                      'connectivity')
    dbdir = os.path.join(build, 'db', args.arch)
    report = args.report or os.path.join(
        build, 'logs', f'connectivity_{args.arch}.md')
    dies = [d for d in args.dies.split(',') if d]
    type_re = re.compile(args.types) if args.types else None

    # Parse and merge the raw dumps of all dies.
    records = dict(tiles={}, wires={}, pips={}, sites={}, sitepins={},
                   sitepips=[], nodes={}, pkgpins=[])
    per_die = {}
    for die in dies:
        path = raw_path(raw_dir, die)
        if not os.path.exists(path):
            sys.exit(f'{args.arch}: no connectivity dump {path}')
        rec = conn.parse(path)
        per_die[die] = rec
        conn.merge_records(records, rec)
    if type_re:
        tmap = {t: v['type'] for t, v in records['tiles'].items()}
        records['tiles'] = {t: v for t, v in records['tiles'].items()
                            if type_re.match(v['type'])}
        for key in ('wires', 'pips'):
            records[key] = {k: v for k, v in records[key].items()
                            if type_re.match(tmap.get(k[0], ''))}
        records['sites'] = {k: v for k, v in records['sites'].items()
                            if type_re.match(v['tile'])}
        kept_sites = {s for s, v in records['sites'].items()}
        records['sitepins'] = {k: v for k, v
                               in records['sitepins'].items()
                               if k[0] in kept_sites}
        records['nodes'] = {
            k: v for k, v in records['nodes'].items()
            if type_re.match(tmap.get(k.partition('/')[0], ''))}
    protos, disagreements = conn.reduce_types(records)

    os.makedirs(outdir, exist_ok=True)
    digests = load_digests(outdir)
    # Input digests recorded per output file (spec 4.2).
    rawd = {die: file_digest(raw_path(raw_dir, die)) for die in dies}

    # Timing annotation (off by default).
    timing_all, timing_missing = {}, 0
    if args.timing:
        timing_all, timing_missing = load_timing(args.arch, dies, build)

    # Per-type tile_type_<TYPE>.json + segbits join statistics.
    joins = {}
    unresolved = {}
    nwritten = 0
    for tt, proto in sorted(protos.items()):
        timing = {k[1:]: v for k, v in timing_all.items() if k[0] == tt}
        tj, unres = conn.build_tiletype_json(tt, proto, timing)
        unresolved[tt] = unres
        feats = conn.segbits_features(dbdir, tt)
        joins[tt] = conn.segbits_join(tt, tj, feats) if feats else None
        path = os.path.join(outdir, f'tile_type_{tt}.json')
        if write_out(path, tj, digests, f'tile_type_{tt}.json',
                     digest_of(tj), rawd, args.no_cache):
            nwritten += 1

    # tileconn: per die from that die's nodes, arch level as the union.
    per_die_tc = {}
    for die, rec in per_die.items():
        tileconn, stats = conn.nodes_to_tileconn(rec['nodes'], rec['tiles'])
        per_die_tc[die] = (tileconn, stats)
        d = os.path.join(outdir, die)
        os.makedirs(d, exist_ok=True)
        write_out(os.path.join(d, 'tileconn.json'), tileconn, digests,
                  f'{die}/tileconn.json', digest_of(tileconn),
                  {die: rawd[die]}, args.no_cache)
    tileconn = merge_tileconn(per_die_tc)
    write_out(os.path.join(outdir, 'tileconn.json'), tileconn, digests,
              'tileconn.json', digest_of(tileconn), rawd, args.no_cache)
    problems = tileconn_problems(tileconn, protos)

    # Per-die tilegrid adapter (nextpnr shape).
    adapters = {}
    if args.tilegrid_adapter:
        for die in dies:
            tsv = os.path.join(build, 'meta', 'tiles', die + '.tsv')
            if not os.path.exists(tsv):
                sys.exit(f'{args.arch}: no tiles TSV {tsv}')
            _, tiles = conn.parse_tiles_tsv(tsv)
            adapters[die] = conn.tilegrid_adapter(tiles)
            d = os.path.join(outdir, die)
            os.makedirs(d, exist_ok=True)
            write_out(os.path.join(d, 'tilegrid_nextpnr.json'),
                      adapters[die], digests,
                      f'{die}/tilegrid_nextpnr.json',
                      digest_of(adapters[die]), {die: file_digest(tsv)},
                      args.no_cache, sort_keys=False)

    with open(os.path.join(outdir, '.digests'), 'w') as f:
        json.dump(digests, f, indent=1, sort_keys=True)

    # Consistency report.
    out = []
    w = out.append
    w(f'# Connectivity export {args.arch}\n')
    w(f'* raw dumps: `{raw_dir}/<die>.txt` for '
      f'{", ".join(dies)}')
    w(f'* database: `{dbdir}` (segbits join), output: `{outdir}`')
    w(f'* tile types exported: {len(protos)}'
      + (f' (--types {args.types})' if type_re else '')
      + f'; files written: {nwritten} of {len(protos)} (cached: '
      f'{len(protos) - nwritten})')
    if args.timing:
        w(f'* timing annotation: on (dies without a timing dump: '
          f'{timing_missing})')
    w('')

    for die in dies:
        rec = per_die[die]
        types_txt = read_types_txt(
            os.path.join(build, 'meta', 'types', die + '.txt'))
        rows = census(rec, types_txt)
        _, tc_stats = per_die_tc[die]
        w(f'## Die {die}\n')
        bad = [r for r in rows if r['mismatch']]
        if types_txt:
            w(f'Tile types dumped: {len(rows)} of {len(types_txt)} in '
              f'build/meta/types/{die}.txt.\n')
        else:
            w(f'Tile types dumped: {len(rows)} (no '
              f'build/meta/types/{die}.txt to compare against).\n')
        w('| type | instances | pips | NUM_ARCS | wires | wires/type '
          '| directional | pseudo | sites | site pins | null pins |')
        w('| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | '
          '--- |')
        for r in rows:
            proto = protos.get(r['type'])
            n_dir = n_ps = 0
            n_sites = n_pins = n_null = 0
            if proto:
                for p in proto['pips'].values():
                    n_dir += p['is_dir'] == '1'
                    n_ps += p['is_pseudo'] == '1'
                for s in proto['sites']:
                    n_sites += 1
                    for info in s['site_pins'].values():
                        n_pins += 1
                        n_null += info['wire'] is None
            w(f'| {r["type"]} | {r["instances"]} | {r["pips"]} | '
              f'{r["num_arcs"] if r["num_arcs"] is not None else "-"} | '
              f'{r["wires"]} | '
              f'{r["num_wires"] if r["num_wires"] is not None else "-"} | '
              f'{n_dir} | {n_ps} | {n_sites} | {n_pins} | {n_null} |')
        w('')
        if bad:
            w(f'**PIPs / wires per instance do not match NUM_ARCS of '
              f'build/meta/types/{die}.txt for {len(bad)} type(s)** '
              f'({", ".join(r["type"] for r in bad[:SAMPLE])}'
              f'{" ..." if len(bad) > SAMPLE else ""}): an extraction '
              f'bug, not a data difference (pilot gate G1-2).\n')
        missing_types = sorted(set(types_txt) - {r['type'] for r in rows})
        if missing_types:
            w(f'Tile types with no dump ({len(missing_types)}): '
              + ', '.join(missing_types[:2 * SAMPLE])
              + (' ...' if len(missing_types) > 2 * SAMPLE else '')
              + '\n')
        die_tiles = set(rec['tiles'])
        die_dis = [d for d in disagreements
                   if d.split(':', 1)[0] in die_tiles]
        if any(r['instances'] > 1 for r in rows) or die_dis:
            w(f'Multi-instance disagreements: {len(die_dis)}'
              + (f' (of {len(disagreements)} over all dies)'
                 if len(die_dis) != len(disagreements) else '')
              + '\n')
            for d in die_dis[:SAMPLE]:
                w(f'* {d}')
            if len(die_dis) > SAMPLE:
                w(f'* ... {len(die_dis) - SAMPLE} more\n')
        w('### tileconn\n')
        w(f'Entries (this die): {tc_stats["entries"]}, wire pairs: '
          f'{tc_stats["wire pairs"]}; nodes: {tc_stats["nodes"]}, '
          f'weird/GND/VCC skipped: {tc_stats["nodes weird/GND/VCC"]}, '
          f'undumped-tile nodes: '
          f'{tc_stats["nodes with undumped tiles"]}, long-hop pairs '
          f'emitted: {tc_stats["pairs long-hop emitted"]} (kept: '
          f'prjxray-db and the INT node map are majority long-hop), '
          f'same-tile pairs: '
          f'{tc_stats["same-tile wire pairs"]}.\n')

    w('## Architecture\n')
    w('### segbits join\n')
    w('Per tile type, the non-pseudo pips joined against the features of '
      'the architecture\'s segbits database (both orientations of a '
      'bidirectional pip).\n')
    w('| type | pips | matched | missing | pseudo | bidir reversed |'
      ' note |')
    w('| --- | --- | --- | --- | --- | --- | --- |')
    zero = []
    for tt, j in sorted(joins.items()):
        if j is None:
            continue
        note = ''
        if j['pips'] and j['matched'] == 0 and j['pseudo'] == 0:
            note = '**zero joined pips**'
            zero.append(tt)
        w(f'| {tt} | {j["pips"]} | {j["matched"]} | {j["missing"]} | '
          f'{j["pseudo"]} | {j["bidi_reversed"]} | {note} |')
        if j['missing_examples']:
            w('')
            w('Missing (sample): '
              + ', '.join(f'`{n}`' for n in
                          j['missing_examples'][:SAMPLE // 2]))
    w('')
    nosql = sorted(tt for tt, j in joins.items() if j is None)
    if nosql:
        w(f'Types without a segbits database (no join to check): '
          f'{len(nosql)}'
          + (': ' + ', '.join(nosql[:SAMPLE])
             if len(nosql) <= SAMPLE else '') + '\n')
    if zero:
        w('Types with a segbits database but zero joined pips: '
          + ', '.join(zero) + ' (red flag, pilot gate G1-7).\n')
    w('### tileconn\n')
    w(f'tileconn.json entries: {len(tileconn)}, wire pairs: '
      f'{sum(len(e["wire_pairs"]) for e in tileconn)} (union over the '
      f'dies; per-die files in <out>/<die>/).\n')
    if len(per_die_tc) > 1:
        keys = [frozenset(
            (tuple(e['tile_types']), tuple(e['grid_deltas']),
             frozenset(map(tuple, e['wire_pairs']))) for e in tc)
            for tc, _ in per_die_tc.values()]
        if any(k != keys[0] for k in keys[1:]):
            w('**The dies disagree on their connectivity** -- tileconn '
              'must stay per die (pilot gate G1-4, spec Q3).\n')
        else:
            w('All dies agree on their connectivity (arch level '
              'tileconn.json is the per-die one).\n')
    if problems:
        w(f'tileconn sanity: {len(problems)} wire pair(s) whose wire is '
          f'not in the tile type wire set (sample):\n')
        for ttypes, pair in problems[:SAMPLE]:
            w(f'* {ttypes}: {pair[0]} / {pair[1]}')
        w('')
    if args.node_map:
        nd = node_map_diff(parse_node_map(args.node_map), tileconn)
        w('### node map cross-check (G1-6)\n')
        w(f'`{args.node_map}`: {nd["lines"]} lines, matched '
          f'{nd["matched"]}, **missing {nd["missing_count"]}**, '
          f'unexpected INT-INT pairs {nd["unexpected_count"]} of '
          f'{nd["int_int_pairs"]} (the map is a trusted subset, not the '
          f'full graph, so unexpected pairs are expected; missing must '
          f'be ~0 -- that needs near-full INT density in the dump, both '
          f'tiles of each node).\n')
        if nd['missing_examples']:
            w('Missing (sample): ' + ', '.join(
                f'`{w} {dx} {dy} {w2}`'
                for w, dx, dy, w2 in nd['missing_examples']))
            w('')
        if nd['unexpected_examples']:
            w('Unexpected (sample): ' + ', '.join(
                f'{sorted(fs)} @{list(d)}'
                for d, fs in nd['unexpected_examples']))
            w('')
    unres = {tt: u for tt, u in unresolved.items() if u}
    if unres:
        w('Pips with no src/dst wire in any instance (kept out of the '
          'JSON):\n')
        for tt, u in sorted(unres.items()):
            w(f'* {tt}: {len(u)} '
              + ', '.join(f'`{n}`' for n in u[:SAMPLE // 2])
              + (' ...' if len(u) > SAMPLE // 2 else ''))
        w('')

    os.makedirs(os.path.dirname(os.path.abspath(report)), exist_ok=True)
    with open(report, 'w') as f:
        f.write('\n'.join(out) + '\n')
    print(f'{args.arch}: {len(protos)} tile types, tileconn '
          f'{len(tileconn)} entries, report {report}', file=sys.stderr)


if __name__ == '__main__':
    main()