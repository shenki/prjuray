#!/usr/bin/env python3
# Copyright 2020-2026 F4PGA Authors
# SPDX-License-Identifier: Apache-2.0
"""Connectivity export library: raw dumps -> prjxray-schema tile types.

Reads the TSV written by generic/tcl/dump_connectivity.tcl
(build/meta/connectivity/<die>.txt), reduces the dumped instances of a
tile type to one prototype (the superset of wires / pips / site pins,
pip flags asserted equal -- the pattern of
fuzzers/004-tileinfo/reduce_tile_types.py), builds the inter-tile
connectivity (tileconn.json, the prjxray format read by nextpnr-xilinx
and the VPR flow, from the node records) and exports
tile_type_<TYPE>.json in the prjxray-db schema:

* wires: every wire that appears in a pip or site pin (value null; a
  {"res", "cap"} dict only with speed model annotation)
* pips: "<TT>.<src>->><dst>" (directional) / "<TT>.<src><<->><dst>"
  (bidirectional) with the string flags "0"/"1" for is_directional /
  is_pseudo / can_invert (the chipdb generators int() them);
  is_pass_transistor is omitted until the mapping from Vivado's
  IS_BUFFERED_2_0/2_1 against prjxray-db is resolved (spec Q1 --
  consumers then default to "buffered")
* sites: relative names (X0Y0, ...), the primary site type and the
  site-pin -> tile-wire mapping (the site/fabric join)

No Vivado anywhere: the raw dump is the only input (the unit tests use
synthetic dumps).
"""
import collections
import json
import os
import re

# Wire / node prefixes that span tiles that are not adjacent, or are the
# global GND / VCC nets the consumers detect by wire name
# (nextpnr xilinx_device.py Wire.is_gnd / is_vcc): never become tileconn
# entries (fuzzers/004-tileinfo/generate_grid.py weird_nodes).
WEIRD_PREFIXES = (
    'CLK_HROUTE', 'CLK_HDISTR', 'CLK_TEST_BUF', 'CLK_VDISTR', 'CLK_VROUTE',
    'HDIO_IOBPAIR', 'HPIO_IOBPAIR', 'HPIO_IOBSNGL', 'GND_WIRE', 'VCC_WIRE',
)

# Pip flags asserted equal between the instances of a tile type (the
# three prjxray-db exports; reduce_tile_types.py:165-167).
PIP_FLAGS = ('is_dir', 'is_pseudo', 'can_invert')

# Raw UG912 attributes: not in the tile_type JSON (the is_pass_transistor
# mapping is unresolved, spec Q1), so instance disagreements are reported
# as notes rather than aborting the export.
PIP_SOFT_FLAGS = ('is_fixed_inv', 'buf20', 'buf21')

_SITE_XY = re.compile(r'^(.*)_X(\d+)Y(\d+)$')


class ConflictError(Exception):
    """Instances of a tile type disagree where the superset cannot
    merge (different pip names, conflicting wires or flags)."""


def pip_name_parts(name):
    """Split a pip NAME ("<TT>.<src>->><dst>" / "<TT>.<src><<->><dst>")
    into (src, dst, bidirectional), the separators dump_pips.tcl and
    dump_features.tcl split on ("->>" or "->" directional, "<<->>"
    bidirectional)."""
    dot = name.find('.')
    rest = name[dot + 1:] if dot >= 0 else name
    if '<<->>' in rest:
        src, dst = rest.split('<<->>', 1)
        return src, dst, True
    for sep in ('->>', '->'):
        if sep in rest:
            src, dst = rest.split(sep, 1)
            return src, dst, False
    raise ValueError(f'not a pip name: {name!r}')


def parse(path):
    """Parse a dump_connectivity.tcl output file into typed records:

      tiles    {tile: {type, grid_x, grid_y, int_x, int_y}}
      wires    {(tile, wire): speed indices seen across instances, set}
      pips     {(tile, pip name): record with src, dst, flags, ...}
      sites    {site: {tile, type, alts}}
      sitepins {(site, pin): {dir, node}}
      sitepips [(site, bel, from_pin, to_pin)]
      nodes    {node: ['tile/wire', ...]}
      pkgpins  [(site, package pin)]
    """
    tiles = {}
    wires = {}
    pips = {}
    sites = {}
    sitepins = {}
    sitepips = []
    nodes = {}
    pkgpins = []
    with open(path) as f:
        lines = f
        for line in lines:
            line = line.rstrip('\n')
            if not line or line.startswith('#'):
                continue
            p = line.split('\t')
            kind = p[0]
            if kind == 'tile':
                tiles[p[1]] = dict(type=p[2], grid_x=int(p[3]),
                                   grid_y=int(p[4]), int_x=int(p[5]),
                                   int_y=int(p[6]))
            elif kind == 'wire':
                si = p[3]
                wires[(p[1], p[2])] = set() if si == '-' else {si}
            elif kind == 'pip':
                name = p[2]
                try:
                    n_src, n_dst, n_bidir = pip_name_parts(name)
                except ValueError:
                    n_src = n_dst = None
                    n_bidir = None
                pips[(p[1], name)] = {
                    'src': None if p[3] == '-' else p[3],
                    'dst': None if p[4] == '-' else p[4],
                    'is_dir': p[5],
                    'is_pseudo': p[6],
                    'can_invert': p[7],
                    'is_fixed_inv': p[8],
                    'buf20': p[9],
                    'buf21': p[10],
                    'speed_indices': set() if p[11] == '-' else {p[11]},
                    'full': p[12],
                    'name_src': n_src,
                    'name_dst': n_dst,
                    'name_bidir': n_bidir,
                }
            elif kind == 'site':
                sites[p[2]] = dict(tile=p[1], type=p[3],
                                   alts=[] if p[4] == '-'
                                   else p[4].split(','))
            elif kind == 'sitepin':
                sitepins[(p[1], p[2])] = dict(
                    dir=p[3], node=None if p[4] == '-' else p[4])
            elif kind == 'sitepip':
                sitepips.append((p[1], p[2], p[3], p[4]))
            elif kind == 'pkgpin':
                pkgpins.append((p[1], p[2]))
            elif kind == 'node':
                nodes[p[1]] = p[2:]
    return dict(tiles=tiles, wires=wires, pips=pips, sites=sites,
                sitepins=sitepins, sitepips=sitepips, nodes=nodes,
                pkgpins=pkgpins)


def merge_records(out, rec):
    """Add another die's records to a combined record set (tile and site
    names are globally unique, so this is a plain union)."""
    for key, val in rec.items():
        if isinstance(val, dict):
            out[key].update(val)
        else:
            out[key].extend(val)
    return out


def site_xy(site):
    """('SLICE_X40Y40' -> (prefix, x, y); unparsable names sort first)."""
    m = _SITE_XY.match(site)
    if m:
        return (m.group(1), int(m.group(2)), int(m.group(3)))
    return (site, 0, 0)


def index_records(records):
    """Per-tile / per-site views of the records (reduce_types indexes
    once instead of scanning the whole dump per instance)."""
    wires = collections.defaultdict(dict)
    for (tile, w), si in records['wires'].items():
        wires[tile][w] = si
    pips = collections.defaultdict(dict)
    for (tile, name), p in records['pips'].items():
        pips[tile][name] = p
    pins = collections.defaultdict(dict)
    for (site, pin), info in records['sitepins'].items():
        pins[site][pin] = info
    return wires, pips, pins


def _instance(records, index, tile):
    """One dumped tile as a prototype-shaped instance: wires, pips, and
    sites with relative names and pins resolved to tile wires through
    their node (one wire per pin: the one named like the node, else the
    only one, fuzzers/004-tileinfo/reduce_tile_types.py
    flatten_site_pins)."""
    wires_by_tile, pips_by_tile, pins_by_site = index
    wires = dict(wires_by_tile[tile])
    pips = {name: dict(p) for name, p in pips_by_tile[tile].items()}
    notes = []

    # Cross-check of the pip NAME separators against the object model
    # (spec 3.2 calls NAME parsing "a fine cross-check"): the object
    # model (uphill / downhill wires) is the exported truth, disagreeing
    # instances are reported -- relevant to the bidirectional
    # driving-side naming (spec Q4, Stage 5).
    for name, p in pips.items():
        if p['name_bidir'] is None:
            continue
        if p['name_bidir']:
            same = {p['name_src'], p['name_dst']} == {p['src'], p['dst']}
        else:
            same = (p['name_src'] == p['src']
                    and p['name_dst'] == p['dst'])
        if not same:
            notes.append(
                f'{tile}: pip {name}: NAME wires '
                f'{p["name_src"]}/{p["name_dst"]} differ from the '
                f'object model {p["src"]}/{p["dst"]}')

    # Relative site names of this instance: the per-axis minima of the
    # same-prefix sites (the old fuzzer's find_origin_coordinate; a
    # lexicographic minimum could yield negative relative coordinates
    # for non-monotonic layouts).
    inst_sites = sorted((s for s, v in records['sites'].items()
                         if v['tile'] == tile), key=site_xy)
    origins = {}
    for s in inst_sites:
        prefix, x, y = site_xy(s)
        ox, oy = origins.get(prefix, (x, y))
        origins[prefix] = (min(ox, x), min(oy, y))

    sites = []
    for s in inst_sites:
        prefix, x, y = site_xy(s)
        ox, oy = origins[prefix]
        pins = {}
        for pin, info in pins_by_site[s].items():
            wire = None
            if info['node'] is not None:
                members = [
                    m for m in records['nodes'].get(info['node'], [])
                    if m.startswith(tile + '/')
                ]
                short = info['node'].partition('/')[2]
                for m in members:
                    if m.partition('/')[2] == short:
                        wire = short
                        break
                if wire is None and members:
                    wire = members[0].partition('/')[2]
                    notes.append(
                        f'{tile}: site pin {s}/{pin} node {info["node"]} '
                        f'has {len(members)} wires in the tile, took '
                        f'{wire}')
                if wire is not None and wire not in wires:
                    raise ConflictError(
                        f'{tile}: site pin {s}/{pin} wire {wire} (from '
                        f'node {info["node"]}) is not a wire of the tile')
            pins[pin] = dict(wire=wire, dir=info['dir'])
        sites.append(dict(name=f'X{x - ox}Y{y - oy}', prefix=prefix, x=x,
                          y=y, type=records['sites'][s]['type'],
                          site_pins=pins))
    return dict(tile=tile, wires=wires, pips=pips, sites=sites, notes=notes)


def _merge_flag(q, p, k, tile, name, dis, soft=False):
    if q[k] == '-' or p[k] == '-':
        if q[k] == '-' and p[k] != '-':
            q[k] = p[k]
        return
    if q[k] != p[k]:
        if soft:
            # Raw UG912 attributes are not exported; report, don't abort.
            dis.append(f'{tile}: pip {name}: {k} {q[k]} != {p[k]} '
                       f'(instance disagreement, not exported)')
            return
        raise ConflictError(f'{tile}: pip {name}: {k} {q[k]} != {p[k]}')


def _merge_pips(proto, new, tile, dis):
    """compare_and_update_pips (fuzzers/004-tileinfo/reduce_tile_types.py
    :139-166): the same pip names, src/dst wires filled from the instance
    that has them, flags asserted equal."""
    if set(proto['pips']) != set(new):
        diff = sorted(set(proto['pips']) ^ set(new))
        raise ConflictError(
            f'{tile}: pip names differ from the prototype '
            f'({len(diff)}: {", ".join(diff[:5])})')
    for name, p in new.items():
        q = proto['pips'][name]
        for k in ('src', 'dst'):
            if q[k] is not None and p[k] is not None:
                if q[k] != p[k]:
                    raise ConflictError(
                        f'{tile}: pip {name}: {k}_wire {q[k]} != {p[k]}')
            elif q[k] is None:
                if p[k] is not None:
                    q[k] = p[k]
                    dis.append(f'{tile}: pip {name}: {k}_wire filled from '
                               f'another instance')
        for k in PIP_FLAGS:
            _merge_flag(q, p, k, tile, name, dis)
        for k in PIP_SOFT_FLAGS:
            _merge_flag(q, p, k, tile, name, dis, soft=True)
        q['speed_indices'] |= p['speed_indices']
        if q['name_bidir'] != p['name_bidir']:
            raise ConflictError(f'{tile}: pip {name}: name orientation '
                                f'differs between instances')


def _merge_sites(proto, new, tile, dis):
    """Sites of the instances are expected to be the same (site names,
    types and pins); a pin wire one instance lacks is filled from
    another (reduce_tile_types.py compare_sites_and_update)."""
    old = {s['name'] + ':' + s['prefix']: s for s in proto}
    inst = {s['name'] + ':' + s['prefix']: s for s in new}
    if set(old) != set(inst):
        diff = sorted(set(old) ^ set(inst))
        raise ConflictError(
            f'{tile}: sites differ from the prototype ({", ".join(diff)})')
    for key, s in inst.items():
        q = old[key]
        if q['type'] != s['type']:
            raise ConflictError(f'{tile}: site {key}: type {q["type"]} != '
                                f'{s["type"]}')
        for pin, info in s['site_pins'].items():
            qinfo = q['site_pins'].get(pin)
            if qinfo is None:
                # A pin one instance lacks is taken from another.
                q['site_pins'][pin] = dict(info)
                continue
            if qinfo['dir'] != info['dir']:
                raise ConflictError(
                    f'{tile}: site pin {key}/{pin}: direction '
                    f'{qinfo["dir"]} != {info["dir"]}')
            if qinfo['wire'] is not None and info['wire'] is not None:
                if qinfo['wire'] != info['wire']:
                    raise ConflictError(
                        f'{tile}: site pin {key}/{pin}: wire '
                        f'{qinfo["wire"]} != {info["wire"]}')
            elif qinfo['wire'] is None:
                if info['wire'] is not None:
                    qinfo['wire'] = info['wire']
                    dis.append(f'{tile}: site pin {key}/{pin}: wire filled '
                               f'from another instance')


def reduce_types(records):
    """Reduce the dumped instances of every tile type to one prototype:
    wires, pips and site pins are unioned across instances (a wire one
    instance lacks is filled from another), flags are asserted equal and
    conflicts raise ConflictError.

    Returns ({type: prototype, ...}, disagreements) where each prototype
    has wires / pips / sites in the shape _instance() builds and
    disagreements lists the filled / ambiguous merges and the reported
    anomalies as strings.

    Wire speed indices are unioned across instances rather than asserted
    equal (a deliberate deviation from reduce_tile_types.py:248-253:
    UltraScale(+) pips and wires have instance-specific speed models,
    generic/README.md "Timing data"; they are not part of the exported
    JSON).
    """
    by_type = collections.defaultdict(list)
    for tile, t in records['tiles'].items():
        by_type[t['type']].append(tile)
    index = index_records(records)
    types = {}
    disagreements = []
    for tt in sorted(by_type):
        proto = None
        for tile in sorted(by_type[tt]):
            inst = _instance(records, index, tile)
            disagreements.extend(inst['notes'])
            if proto is None:
                proto = inst
                proto['tile_type'] = tt
            else:
                _merge_pips(proto, inst['pips'], tile, disagreements)
                _merge_sites(proto['sites'], inst['sites'], tile,
                             disagreements)
                for w, si in inst['wires'].items():
                    if w not in proto['wires']:
                        proto['wires'][w] = set(si)
                    else:
                        proto['wires'][w] |= si
        types[tt] = proto
    return types, disagreements


def nodes_to_tileconn(nodes, tiles):
    """Inter-tile connectivity from the node records: the wires of one
    node in two different tiles that are both in the dumped set become a
    tileconn entry -- at any grid distance.  Skipped: same-tile pairs
    (prjxray-db has no (0, 0) entries), the weird / GND / VCC node
    classes (the consumers detect GND/VCC by wire name; prjxray-db has
    no entries with a weird-prefix wire), and nodes with a wire in a
    tile outside the dumped set.

    No adjacency filter: long hops are real connections.  Ground truth
    (counted from the local checkouts): 441 of the 748 entries of
    prjxray-db-openxc7/artix7/xc7a50t/tileconn.json have max|delta| > 1
    (BRAM IMUX / cascade, deltas to +-21), and only 24.7% of
    generic/data/int_nodes_UltraScale.txt -- the flow's own trusted US+
    INT node map, whose every entry the G1-6 pilot gate requires in the
    generated tileconn.json -- are within Chebyshev <= 1 (spans to
    (0, +-19); its 464 GCLK_B entries are emitted too -- GCLK_B is not
    a weird prefix).  An adjacency-only rule (spec 1.3) would drop
    ~75% of the real graph.  The in-repo 004 fuzzer's process_node
    (generate_grid.py:248-268) does filter on (size-aware) adjacency
    (line 266: same_tile or adjcent_tile or is_weird_node); the rule
    here follows the prjxray 074 generator that produced prjxray-db
    (no explicit adjacency filter), as decided by the counts above.

    Returns (entries, stats): entries is the prjxray tileconn.json list
    ([{"grid_deltas": [dx, dy], "tile_types": [t0, t1], "wire_pairs":
    [[w0, w1], ...]}, ...]), stats a Counter of the node / pair outcomes.
    """
    entries = collections.defaultdict(set)
    stats = collections.Counter()
    for node, members in nodes.items():
        stats['nodes'] += 1
        short = node.partition('/')[2] or node
        if short.startswith(WEIRD_PREFIXES):
            stats['nodes weird/GND/VCC'] += 1
            continue
        by_tile = collections.defaultdict(list)
        for m in members:
            tile, _, wire = m.partition('/')
            by_tile[tile].append(wire)
        if any(t not in tiles for t in by_tile):
            stats['nodes with undumped tiles'] += 1
            continue
        tl = sorted(by_tile)
        for i, t1 in enumerate(tl):
            for t2 in tl[i + 1:]:
                i1, i2 = tiles[t1], tiles[t2]
                dx = i2['grid_x'] - i1['grid_x']
                dy = i2['grid_y'] - i1['grid_y']
                if max(abs(dx), abs(dy)) > 1:
                    # diagnostic only: emitted, not skipped (see above)
                    stats['pairs long-hop emitted'] += \
                        len(by_tile[t1]) * len(by_tile[t2])
                for w1 in by_tile[t1]:
                    for w2 in by_tile[t2]:
                        e1 = (i1['type'], w1, i1['grid_x'], i1['grid_y'])
                        e2 = (i2['type'], w2, i2['grid_x'], i2['grid_y'])
                        if e1 > e2:
                            key = (e2[0], e1[0], -dx, -dy)
                            pair = (w2, w1)
                        else:
                            key = (e1[0], e2[0], dx, dy)
                            pair = (w1, w2)
                        entries[key].add(pair)
        # Wires of one node inside one tile: an intra-tile short, not a
        # tileconn entry (prjxray tileconn.json has no (0, 0) entries).
        for wires in by_tile.values():
            n = len(wires)
            if n > 1:
                stats['same-tile wire pairs'] += n * (n - 1) // 2
    entries = {k: v for k, v in entries.items() if v}

    def num_key(s):
        return tuple(map(int, re.findall(r'\d+', s)))

    out = []
    for (tt0, tt1, dx, dy), pairs in sorted(entries.items()):
        out.append({
            'grid_deltas': [dx, dy],
            'tile_types': [tt0, tt1],
            'wire_pairs': sorted((list(p) for p in pairs),
                                 key=lambda p: num_key(' '.join(p))),
        })
    stats['entries'] = len(out)
    stats['wire pairs'] = sum(len(e['wire_pairs']) for e in out)
    return out, stats


def build_tiletype_json(tile_type, proto, timing=None):
    """The prjxray-db tile_type_<TYPE>.json schema (see the module
    docstring and export_connectivity.py for the field-by-field
    justification): wires dict (null or {"res", "cap"}), pips dict with
    the string "0"/"1" flags (is_pass_transistor omitted until Q1
    resolves), sites with relative names and site-pin -> wire.  timing is
    an optional {(kind, name): value} of speed model values.

    Returns (json, unresolved) where unresolved lists pips whose src or
    dst wire stayed unknown in every instance (kept out of the JSON --
    the consumers look src_wire / dst_wire up in the wire dict).
    """
    timing = timing or {}
    wires = {w: timing.get(('wires', w)) for w in sorted(proto['wires'])}
    pips = {}
    unresolved = []
    for name in sorted(proto['pips']):
        p = proto['pips'][name]
        if p['src'] is None or p['dst'] is None:
            unresolved.append(name)
            continue
        # check_wires (reduce_tile_types.py:170-185): every kept pip end
        # must be a wire of the tile (the consumers look src_wire /
        # dst_wire up in the wire dict).
        for end in ('src', 'dst'):
            if p[end] not in wires:
                raise ConflictError(
                    f'{tile_type}: pip {name}: {end}_wire {p[end]} is '
                    f'not a wire of the tile')
        d = {
            'src_wire': p['src'],
            'dst_wire': p['dst'],
            'is_directional': '1' if p['is_dir'] == '1' else '0',
            'is_pseudo': '1' if p['is_pseudo'] == '1' else '0',
            'can_invert': '1' if p['can_invert'] == '1' else '0',
        }
        src_dst = timing.get(('pips', name))
        if src_dst is not None:
            d['src_to_dst'] = src_dst
        pips[name] = d
    sites = []
    for s in sorted(proto['sites'], key=lambda s: (s['prefix'], s['x'],
                                                   s['y'])):
        sites.append({
            'name': s['name'],
            'prefix': s['prefix'],
            'type': s['type'],
            'site_pins': {
                pin: (None if info['wire'] is None else {
                    'wire': info['wire'],
                    'direction': info['dir'],
                })
                for pin, info in sorted(s['site_pins'].items())
            },
        })
    tj = {'tile_type': tile_type, 'wires': wires, 'pips': pips,
          'sites': sites}
    return tj, unresolved


def segbits_features(dbdir, tile_type):
    """Feature names (after "<TT>.") of a type's segbits files:
    segbits_<type>.db plus its region files (.1, .2, ...; mkdb.py
    write_db)."""
    feats = set()
    if not os.path.isdir(dbdir):
        return feats
    pat = re.compile(r'^segbits_%s(\.\d+)?\.db$'
                     % re.escape(tile_type.lower()))
    for name in sorted(os.listdir(dbdir)):
        if not pat.match(name):
            continue
        with open(os.path.join(dbdir, name)) as f:
            for line in f:
                p = line.split()
                if p:
                    feats.add(p[0].split('.', 1)[1])
    return feats


def segbits_join(tile_type, tj, feats):
    """Join a tile type's non-pseudo pips against its segbits features:
    a directional pip as "<src>-><dst>", a bidirectional one in either
    orientation ("<a><-><b>" or "<b><-><a>" -- prjuray segbits name them
    from the driving side, so both orientations must match).  Returns a
    stats dict; pips without a bit are reported, not an error (the prjxray
    ppips / PIP_CFG_NO_BITS class)."""
    r = {
        'pips': len(tj['pips']),
        'pseudo': 0,
        'matched': 0,
        'missing': 0,
        'bidi_reversed': 0,
        'missing_examples': [],
    }
    for name, p in sorted(tj['pips'].items()):
        if p['is_pseudo'] == '1':
            r['pseudo'] += 1
            continue
        src, dst = p['src_wire'], p['dst_wire']
        if p['is_directional'] == '1':
            cands = [f'{src}->{dst}']
        else:
            cands = [f'{src}<->{dst}', f'{dst}<->{src}']
        hit = next((c for c in cands if c in feats), None)
        if hit is not None:
            r['matched'] += 1
            if len(cands) > 1 and hit == cands[1]:
                r['bidi_reversed'] += 1
        else:
            r['missing'] += 1
            if len(r['missing_examples']) < 12:
                r['missing_examples'].append(name)
    return r


def parse_tiles_tsv(path):
    """build/meta/tiles/<die>.tsv -> (part, {tile: {type, grid_x, grid_y,
    sites: {site: site type}}}) (dump_tiles.tcl records)."""
    part = None
    tiles = {}
    with open(path) as f:
        for line in f:
            p = line.rstrip('\n').split()
            if not p:
                continue
            if p[0] == 'part' and part is None:
                part = p[1]
            elif p[0] == 'tile':
                sites = {}
                if p[6] != '-':
                    for s in p[6].split(','):
                        name, _, st = s.partition(':')
                        sites[name] = st
                tiles[p[1]] = {
                    'type': p[2],
                    'grid_x': int(p[3]),
                    'grid_y': int(p[4]),
                    'sites': sites,
                }
    return part, tiles


def tilegrid_adapter(tiles):
    """The nextpnr <fabric>/tilegrid.json shape
    {"<TILE>": {grid_x, grid_y, type, sites: {<SITE>: <SITE_TYPE>}}} from
    the tiles TSV, with Vivado grid coordinates (not the learned gx/gy of
    the frame-oriented tilegrid.json).  Sites are sorted by
    (prefix, x, y) -- the ordering openXC7's xilinx_device.py needs (its
    digit-boundary fix); NULL tiles are included.  Written without
    sort_keys so the site order survives."""
    out = {}
    for tile in sorted(tiles):
        t = tiles[tile]
        out[tile] = {
            'grid_x': t['grid_x'],
            'grid_y': t['grid_y'],
            'type': t['type'],
            'sites': dict(
                sorted(t['sites'].items(), key=lambda kv: site_xy(kv[0]))),
        }
    return out


def write_json(path, obj, sort_keys=True):
    with open(path + '.tmp', 'w') as f:
        json.dump(obj, f, indent=2, sort_keys=sort_keys)
        f.write('\n')
    os.replace(path + '.tmp', path)