#!/usr/bin/env python3
# Copyright 2020-2026 F4PGA Authors
# SPDX-License-Identifier: Apache-2.0
"""Tests for the connectivity export (generic/python/connectivity.py,
generic/python/export_connectivity.py).

Everything runs on synthetic raw dumps -- no Vivado, no build tree: the
dump fixtures stand in for what generic/tcl/dump_connectivity.tcl writes
(same philosophy as tests/conftest.py's synthetic bitstream builder and
tests/test_dbquery.py's mini database).
"""
import json
import os
import re
import sys

import pytest

import connectivity as conn
import export_connectivity as exp

# A minimal dump of two CLEM instances and one INT tile.  Field order per
# dump_connectivity.tcl's header; pip names carry the "->>" / "<<->>"
# separators and the "<TT>." type prefix like Vivado's PIP NAMEs.


def _t(*fields):
    return '\t'.join(str(f) for f in fields)


def _pip(tile, name, src, dst, is_dir, is_pseudo, speed):
    full = f'{tile}/{name}'
    return _t('pip', tile, name, src, dst, is_dir, is_pseudo, 0, 0, 0, 0,
              speed, full)


DUMP = '\n'.join([
    _t('tile', 'CLEM_X0Y0', 'CLEM', 10, 100, 10, 100),
    _t('tile', 'CLEM_X10Y0', 'CLEM', 20, 100, 10, 100),
    _t('tile', 'INT_X0Y0', 'INT', 10, 99, 10, 99),
    _t('wire', 'CLEM_X0Y0', 'A1', 12, 3, 1),
    _t('wire', 'CLEM_X0Y0', 'AX', 13, 0, 2),
    _t('wire', 'CLEM_X0Y0', 'AFF', 14, 0, 0),
    _t('wire', 'CLEM_X0Y0', 'BYPTHRU', 15, 1, 1),
    _t('wire', 'CLEM_X10Y0', 'A1', 12, 3, 1),
    _t('wire', 'CLEM_X10Y0', 'AX', 13, 0, 2),
    _t('wire', 'CLEM_X10Y0', 'AFF', 14, 0, 0),
    _t('wire', 'CLEM_X10Y0', 'BYPTHRU', 15, 1, 1),
    _t('wire', 'INT_X0Y0', 'H0', 16, 0, 4),
    _t('wire', 'INT_X0Y0', 'H1', 16, 0, 4),
    _pip('CLEM_X0Y0', 'CLEM.A1->>AFF', 'A1', 'AFF', 1, 0, 12),
    # the src end of this pip is missing in the first instance (filled
    # from the second by the reducer)
    _pip('CLEM_X0Y0', 'CLEM.AX->>AFF', '-', 'AFF', 1, 0, 13),
    _pip('CLEM_X0Y0', 'CLEM.A1<<->>AX', 'A1', 'AX', 0, 0, 13),
    _pip('CLEM_X0Y0', 'CLEM.AX->>BYPTHRU', 'AX', 'BYPTHRU', 1, 1, 15),
    _pip('CLEM_X10Y0', 'CLEM.A1->>AFF', 'A1', 'AFF', 1, 0, 12),
    _pip('CLEM_X10Y0', 'CLEM.AX->>AFF', 'AX', 'AFF', 1, 0, 13),
    _pip('CLEM_X10Y0', 'CLEM.A1<<->>AX', 'A1', 'AX', 0, 0, 13),
    _pip('CLEM_X10Y0', 'CLEM.AX->>BYPTHRU', 'AX', 'BYPTHRU', 1, 1, 15),
    _pip('INT_X0Y0', 'INT.H0->>H1', '-', 'H1', 1, 0, 16),
    _t('site', 'CLEM_X0Y0', 'SLICE_X2Y1', 'SLICEL', '-'),
    _t('site', 'CLEM_X0Y0', 'SLICE_X3Y1', 'SLICEM', 'SLICEL'),
    _t('site', 'CLEM_X10Y0', 'SLICE_X42Y1', 'SLICEL', '-'),
    _t('site', 'CLEM_X10Y0', 'SLICE_X43Y1', 'SLICEM', '-'),
    _t('sitepin', 'SLICE_X2Y1', 'A', 'IN', 'CLEM_X0Y0/A1'),
    _t('sitepin', 'SLICE_X2Y1', 'O', 'OUT', '-'),
    _t('sitepin', 'SLICE_X3Y1', 'A', 'IN', 'CLEM_X0Y0/A1'),
    _t('sitepin', 'SLICE_X42Y1', 'A', 'IN', 'CLEM_X10Y0/A1'),
    _t('sitepin', 'SLICE_X42Y1', 'O', 'OUT', '-'),
    _t('sitepin', 'SLICE_X43Y1', 'A', 'IN', 'CLEM_X10Y0/A1'),
    _t('sitepip', 'SLICE_X2Y1', 'FDRE', 'D', 'A'),
    _t('sitepip', 'SLICE_X42Y1', 'FDRE', 'D', 'A'),
    _t('node', 'CLEM_X0Y0/A1', 'CLEM_X0Y0/A1'),
    _t('node', 'CLEM_X10Y0/A1', 'CLEM_X10Y0/A1'),
    _t('pkgpin', 'SLICE_X2Y1', 'A1'),
]) + '\n'

TILES_TSV = '\n'.join([
    'part xc7k420t-fg676-1 kintex7 XC7K420T',
    'tile NULL_X0Y0 NULL 0 0 - - 0 0',
    'tile CLBLL_L_X2Y5 CLBLL_L 2 5 CLOCKREGION_X0Y0 '
    'SLICE_X0Y5:SLICEL,SLICE_X1Y5:SLICEM 2 5',
    'tile CLBLL_L_X2Y6 CLBLL_L 2 6 CLOCKREGION_X0Y0 '
    'SLICE_X9Y6:SLICEL,SLICE_X10Y6:SLICEM 2 6',
]) + '\n'


@pytest.fixture
def dump(tmp_path):
    def _dump(name='conn.txt', text=DUMP):
        p = tmp_path / name
        p.write_text(text)
        return str(p)
    return _dump


# ---------------------------------------------------------------------------
# 1. Parser


def test_pip_name_parts():
    assert conn.pip_name_parts('CLEM.A1->>AFF') == ('A1', 'AFF', False)
    assert conn.pip_name_parts('INT_R.BYP_ALT0->>BYP_BOUNCE0') == (
        'BYP_ALT0', 'BYP_BOUNCE0', False)
    assert conn.pip_name_parts('INT_L.A1<<->>AX') == ('A1', 'AX', True)
    # dump_pips.tcl also accepts the single "->" separator.
    assert conn.pip_name_parts('CLEM.A->B') == ('A', 'B', False)
    with pytest.raises(ValueError):
        conn.pip_name_parts('CLEM.NOSEPARATOR')


def test_parse(dump):
    r = conn.parse(dump())
    assert r['tiles']['CLEM_X0Y0'] == dict(type='CLEM', grid_x=10,
                                           grid_y=100, int_x=10, int_y=100)
    assert r['tiles']['INT_X0Y0']['type'] == 'INT'
    assert r['wires'][('CLEM_X0Y0', 'A1')] == {'12'}
    p = r['pips'][('CLEM_X0Y0', 'CLEM.A1->>AFF')]
    assert p['src'] == 'A1' and p['dst'] == 'AFF'
    assert p['is_dir'] == '1' and p['is_pseudo'] == '0'
    assert p['name_bidir'] is False
    assert p['full'] == 'CLEM_X0Y0/CLEM.A1->>AFF'
    # "-" src (the pip end without a wire) parses to None
    p = r['pips'][('CLEM_X0Y0', 'CLEM.AX->>AFF')]
    assert p['src'] is None and p['dst'] == 'AFF'
    b = r['pips'][('CLEM_X0Y0', 'CLEM.A1<<->>AX')]
    assert b['name_bidir'] is True
    assert r['sites']['SLICE_X3Y1'] == dict(tile='CLEM_X0Y0',
                                            type='SLICEM',
                                            alts=['SLICEL'])
    assert r['sitepins'][('SLICE_X2Y1', 'A')] == dict(dir='IN',
                                                      node='CLEM_X0Y0/A1')
    assert r['sitepins'][('SLICE_X2Y1', 'O')] == dict(dir='OUT',
                                                      node=None)
    assert ('SLICE_X2Y1', 'FDRE', 'D', 'A') in r['sitepips']
    assert r['nodes']['CLEM_X0Y0/A1'] == ['CLEM_X0Y0/A1']
    assert ('SLICE_X2Y1', 'A1') in r['pkgpins']


# ---------------------------------------------------------------------------
# 2. Reducer


def test_reduce_superset(dump):
    types, dis = conn.reduce_types(conn.parse(dump()))
    proto = types['CLEM']
    # The pip whose src_wire one instance lacks is filled from the other
    # (reduce_tile_types.py compare_and_update_pips).
    assert proto['pips']['CLEM.AX->>AFF']['src'] == 'AX'
    assert any('filled from another instance' in d
               for d in dis)
    # Wires union over instances; the flags survived.
    assert set(proto['wires']) == {'A1', 'AX', 'AFF', 'BYPTHRU'}
    assert proto['pips']['CLEM.A1->>AFF']['is_dir'] == '1'
    # Sites of both instances merged under their relative names.
    names = {(s['prefix'], s['name']) for s in proto['sites']}
    assert names == {('SLICE', 'X0Y0'), ('SLICE', 'X1Y0')}
    for s in proto['sites']:
        assert s['site_pins']['A']['wire'] == 'A1'
    # The INT instance keeps its "-" src pip unresolved.
    assert types['INT']['pips']['INT.H0->>H1']['src'] is None


def test_reduce_flag_conflict(dump, tmp_path):
    text = DUMP.replace(
        'pip\tCLEM_X10Y0\tCLEM.A1->>AFF\tA1\tAFF\t1\t0',
        'pip\tCLEM_X10Y0\tCLEM.A1->>AFF\tA1\tAFF\t0\t0')
    with pytest.raises(conn.ConflictError, match='is_dir'):
        conn.reduce_types(conn.parse(dump('bad.txt', text)))


def test_reduce_wire_conflict(dump):
    text = DUMP.replace(
        'pip\tCLEM_X10Y0\tCLEM.A1->>AFF\tA1\tAFF',
        'pip\tCLEM_X10Y0\tCLEM.A1->>AFF\tAX\tAFF')
    with pytest.raises(conn.ConflictError, match='src_wire'):
        conn.reduce_types(conn.parse(dump('bad.txt', text)))


def test_reduce_site_pin_fill(dump):
    # A site pin the first instance lacks is taken from another
    # (superset merge, deviation 5).
    text = DUMP.replace(
        _t('sitepin', 'SLICE_X2Y1', 'O', 'OUT', '-'), '')
    types, dis = conn.reduce_types(conn.parse(dump('fill.txt', text)))
    proto = types['CLEM']
    x0y0 = [s for s in proto['sites'] if s['name'] == 'X0Y0'][0]
    assert 'O' in x0y0['site_pins']


def test_reduce_site_dir_conflict(dump):
    text = DUMP.replace(
        _t('sitepin', 'SLICE_X42Y1', 'A', 'IN', 'CLEM_X10Y0/A1'),
        _t('sitepin', 'SLICE_X42Y1', 'A', 'OUT', 'CLEM_X10Y0/A1'))
    with pytest.raises(conn.ConflictError, match='direction'):
        conn.reduce_types(conn.parse(dump('dir.txt', text)))


def test_reduce_soft_flag_reported(dump):
    # Raw UG912 attributes (IS_BUFFERED_*, IS_FIXED_INVERSION) are not
    # exported: instance disagreements are reported, not fatal.
    old = _t('pip', 'CLEM_X10Y0', 'CLEM.A1->>AFF', 'A1', 'AFF',
             1, 0, 0, 0, 0, 0, 12, 'CLEM_X10Y0/CLEM.A1->>AFF')
    new = _t('pip', 'CLEM_X10Y0', 'CLEM.A1->>AFF', 'A1', 'AFF',
             1, 0, 0, 0, 1, 0, 12, 'CLEM_X10Y0/CLEM.A1->>AFF')
    text = DUMP.replace(old, new)
    assert text != DUMP
    types, dis = conn.reduce_types(conn.parse(dump('soft.txt', text)))
    assert any('buf20' in d for d in dis)
    assert types['CLEM']['pips']['CLEM.A1->>AFF']['buf20'] == '0'


def test_census_num_arcs_mismatch(dump):
    r = conn.parse(dump())
    txt = {'CLEM': (2, 4, 1, 4), 'INT': (1, 1, 0, 2)}
    assert not any(x['mismatch'] for x in exp.census(r, txt))
    rows = exp.census(r, {'CLEM': (2, 5, 1, 4), 'INT': (1, 1, 0, 2)})
    assert [x['type'] for x in rows if x['mismatch']] == ['CLEM']


def test_node_map(tmp_path):
    # S1 / pilot gate G1-6: the int_nodes_<arch>.txt cross-check.
    m = tmp_path / 'nodes.txt'
    m.write_text('# INT wire -> the wires of its node in other INT '
                 'tiles\n'
                 '\n'
                 'W1 0 1 W2\n'
                 'W2 0 -1 W1\n'          # the reversed delta also matches
                 'W3 -2 0 W4\n')
    nm = exp.parse_node_map(str(m))
    assert nm == [('W1', 0, 1, 'W2'), ('W2', 0, -1, 'W1'),
                  ('W3', -2, 0, 'W4')]
    tileconn = [
        {'grid_deltas': [0, 1], 'tile_types': ['INT', 'INT'],
         'wire_pairs': [['W2', 'W1']]},   # reversed pair still matches
        {'grid_deltas': [-2, 0], 'tile_types': ['INT', 'INT'],
         'wire_pairs': [['W4', 'W3']]},
        {'grid_deltas': [0, 3], 'tile_types': ['INT', 'INT'],
         'wire_pairs': [['X1', 'X2']]},   # unexpected (map subset only)
        {'grid_deltas': [0, 1], 'tile_types': ['CLEM', 'CLEM'],
         'wire_pairs': [['A', 'B']]},     # not INT-INT: ignored
    ]
    r = exp.node_map_diff(nm, tileconn)
    assert r['matched'] == 3
    assert r['missing_count'] == 0
    assert r['unexpected_count'] == 1
    assert r['int_int_pairs'] == 3
    # A perfect match reports zero diffs.
    r = exp.node_map_diff(nm, tileconn[:2])
    assert (r['matched'], r['missing_count'],
            r['unexpected_count']) == (3, 0, 0)
    # Drop the entry covering the first two lines: both of their map
    # lines (and the reversed one) are reported missing.
    r = exp.node_map_diff(nm, tileconn[1:3])
    assert r['missing_count'] == 2
    assert ('W1', 0, 1, 'W2') in r['missing_examples']
    assert ('W2', 0, -1, 'W1') in r['missing_examples']


# ---------------------------------------------------------------------------
# 3. tileconn builder

TILECON = {
    'C_A_X0Y0': dict(type='CLEM', grid_x=0, grid_y=0),
    'C_A_X0Y1': dict(type='CLEM', grid_x=0, grid_y=1),
    'C_A_X0Y3': dict(type='CLEM', grid_x=0, grid_y=3),
    'C_B_X1Y0': dict(type='BRAM', grid_x=1, grid_y=0),
}

NODES = {
    # (a) same-tile node: no entry
    'C_A_X0Y0/SHORT': ['C_A_X0Y0/w1', 'C_A_X0Y0/w2'],
    # (b) adjacent-tile node at delta (0, 1)
    'C_A_X0Y0/BYP': ['C_A_X0Y0/BYP', 'C_A_X0Y1/BYP'],
    # (c) long-hop node: kept (entry) and counted as emitted -- 441 of
    # the 748 prjxray-db artix7 tileconn entries are long-hop
    'C_A_X0Y0/HOP': ['C_A_X0Y0/HOP', 'C_A_X0Y3/HOP'],
    # (d) GND / VCC and weird nodes: skipped
    'C_A_X0Y0/GND_WIRE': ['C_A_X0Y0/GND_WIRE', 'C_A_X0Y1/GND_WIRE'],
    'C_A_X0Y0/CLK_HROUTE_X': ['C_A_X0Y0/CLK_HROUTE_X',
                              'C_A_X0Y3/CLK_HROUTE_X'],
    # cross-type adjacent tiles, and a wire in an undumped tile
    'C_A_X0Y0/IMUX': ['C_A_X0Y0/IMUX', 'C_B_X1Y0/IMUX'],
    'C_A_X0Y0/EDGE': ['C_A_X0Y0/EDGE', 'NOWHERE_X9Y9/EDGE'],
}


def test_tileconn():
    entries, stats = conn.nodes_to_tileconn(NODES, TILECON)
    assert stats['nodes weird/GND/VCC'] == 2
    assert stats['nodes with undumped tiles'] == 1
    assert stats['pairs long-hop emitted'] == 1
    assert stats['same-tile wire pairs'] == 1
    by_key = {(tuple(e['tile_types']), tuple(e['grid_deltas'])): e
              for e in entries}
    # (a) same-tile: no (0, 0) entry (prjxray tileconn.json has none)
    assert (('CLEM', 'CLEM'), (0, 0)) not in by_key
    # (b) the adjacent pair, delta from the tile coordinates
    e = by_key[(('CLEM', 'CLEM'), (0, 1))]
    assert e['wire_pairs'] == [['BYP', 'BYP']]
    # (c) the long-hop pair is kept (no adjacency filter)
    e = by_key[(('CLEM', 'CLEM'), (0, 3))]
    assert e['wire_pairs'] == [['HOP', 'HOP']]
    # cross-type entry, canonical order (BRAM sorts before CLEM)
    e = by_key[(('BRAM', 'CLEM'), (-1, 0))]
    assert e['wire_pairs'] == [['IMUX', 'IMUX']]
    assert len(entries) == 3


def test_tileconn_delta_from_coords():
    # The delta comes from the grid coordinates, not the iteration order:
    # the "upper" tile listed first still yields the canonical pair.
    tiles = dict(TILECON)
    tiles['C_A_X0Y1'], tiles['C_A_X0Y0'] = tiles['C_A_X0Y0'], \
        tiles['C_A_X0Y1']
    nodes = {'C_A_X0Y1/M': ['C_A_X0Y1/M', 'C_A_X0Y0/M']}
    entries, _ = conn.nodes_to_tileconn(nodes, tiles)
    assert entries[0]['grid_deltas'] == [0, 1]
    assert entries[0]['tile_types'] == ['CLEM', 'CLEM']


# ---------------------------------------------------------------------------
# 4. Schema contract (the exact reads of the nextpnr chipdb generators,
# nextpnr-gatecat / nextpnr-openxc7 xilinx_device.py get_tile_type_data)


@pytest.fixture
def minimal_tj(dump):
    types, _ = conn.reduce_types(conn.parse(dump()))
    tj, unres = conn.build_tiletype_json('CLEM', types['CLEM'])
    assert unres == []
    return tj


def test_schema_contract(minimal_tj):
    tj = minimal_tj
    assert tj['tile_type'] == 'CLEM'
    assert isinstance(tj['wires'], dict) and tj['wires']
    for wire, data in tj['wires'].items():
        assert data is None or (
            isinstance(data, dict) and 'res' in data and 'cap' in data)
    assert tj['pips']
    for name, p in tj['pips'].items():
        # xilinx_device.py:409-410: string flags, int() applied
        assert p['is_directional'] in ('0', '1')
        assert p['is_pseudo'] in ('0', '1')
        assert p['can_invert'] in ('0', '1')
        assert isinstance(int(p['is_directional']), int)
        # spec Q1: is_pass_transistor omitted until G2 resolves it
        assert 'is_pass_transistor' not in p
        # xilinx_device.py:409: src/dst looked up in the wire dict
        assert p['src_wire'] in tj['wires']
        assert p['dst_wire'] in tj['wires']
        # the name convention: <TT>.<src>->><dst> / <<->>
        src, dst, bidir = conn.pip_name_parts(name)
        assert (src, dst) == (p['src_wire'], p['dst_wire'])
        assert bidir == (p['is_directional'] == '0')
    for s in tj['sites']:
        assert re.match(r'^X\d+Y\d+$', s['name'])
        assert s['type']
        for pin, pindata in s['site_pins'].items():
            # xilinx_device.py:426-431: null pins OK, wires resolve
            if pindata is not None:
                assert pindata['wire'] in tj['wires']


# ---------------------------------------------------------------------------
# 5. segbits join (both orientations of a bidirectional pip)


def test_segbits_join(tmp_path):
    tj = {
        'tile_type': 'TEST',
        'wires': {w: None for w in ('A', 'B', 'C')},
        'pips': {
            # directional, feature present
            'TEST.A->>B': dict(src_wire='A', dst_wire='B',
                               is_directional='1', is_pseudo='0',
                               can_invert='0'),
            # bidirectional, feature in the laid-out orientation
            'TEST.B<<->>C': dict(src_wire='B', dst_wire='C',
                                 is_directional='0', is_pseudo='0',
                                 can_invert='0'),
            # bidirectional, feature named from the other driving side
            'TEST.C<<->>A': dict(src_wire='C', dst_wire='A',
                                 is_directional='0', is_pseudo='0',
                                 can_invert='0'),
            # no feature (the ppips / PIP_CFG_NO_BITS class)
            'TEST.A->>C': dict(src_wire='A', dst_wire='C',
                               is_directional='1', is_pseudo='0',
                               can_invert='0'),
            # pseudo pips are listed separately, never "missing"
            'TEST.A->>B2': dict(src_wire='A', dst_wire='B',
                                is_directional='1', is_pseudo='1',
                                can_invert='0'),
        },
        'sites': [],
    }
    dbdir = str(tmp_path)
    with open(os.path.join(dbdir, 'segbits_test.db'), 'w') as f:
        f.write('TEST.A->B 01_000\n')
        f.write('TEST.B<->C 01_001\n')
        f.write('TEST.A<->C 01_002\n')
    feats = conn.segbits_features(dbdir, 'TEST')
    assert feats == {'A->B', 'B<->C', 'A<->C'}
    r = conn.segbits_join('TEST', tj, feats)
    assert r['pips'] == 5
    assert r['pseudo'] == 1
    assert r['matched'] == 3
    assert r['missing'] == 1
    # the reverse-oriented bidirectional pip is the one that matched
    assert r['bidi_reversed'] == 1
    assert r['missing_examples'] == ['TEST.A->>C']


# ---------------------------------------------------------------------------
# 6. tilegrid adapter


def test_tilegrid_adapter(tmp_path):
    tsv = tmp_path / 'xctest.tsv'
    tsv.write_text(TILES_TSV)
    part, tiles = conn.parse_tiles_tsv(str(tsv))
    assert part == 'xc7k420t-fg676-1'
    assert tiles['NULL_X0Y0']['type'] == 'NULL'
    assert tiles['NULL_X0Y0']['sites'] == {}
    adapter = conn.tilegrid_adapter(tiles)
    assert adapter['CLBLL_L_X2Y5'] == dict(
        grid_x=2, grid_y=5, type='CLBLL_L',
        sites={'SLICE_X0Y5': 'SLICEL', 'SLICE_X1Y5': 'SLICEM'})
    out = tmp_path / 'tilegrid_nextpnr.json'
    conn.write_json(str(out), adapter, sort_keys=False)
    # Sites sorted by (prefix, x, y), not by name: X9 before X10 (the
    # openxc7 xilinx_device.py digit-boundary fix).
    text = out.read_text()
    assert text.index('SLICE_X10Y6') > text.index('SLICE_X9Y6')
    loaded = json.loads(text)
    assert list(loaded['CLBLL_L_X2Y6']['sites']) == ['SLICE_X9Y6',
                                                     'SLICE_X10Y6']


# ---------------------------------------------------------------------------
# 7. Round-trip smoke: re-implement the consumer import loops over the
# exported files (no nextpnr needed, but no KeyError / ValueError either)


def _parse_xy(name):
    m = re.match(r'^X(\d+)Y(\d+)$', name)
    assert m, name
    return int(m.group(1)), int(m.group(2))


def test_round_trip(dump, tmp_path):
    # The dump of the exporter run lives under its die's name.
    raw = dump('xctest.txt')
    r = conn.parse(raw)
    types, _ = conn.reduce_types(r)
    outdir = str(tmp_path / 'out')
    os.makedirs(outdir)
    tj_by_type = {}
    for tt, proto in types.items():
        tj, _ = conn.build_tiletype_json(tt, proto)
        path = os.path.join(outdir, f'tile_type_{tt}.json')
        conn.write_json(path, tj)
        # the consumer keys the tile type on the file name
        assert os.path.basename(path)[len('tile_type_'):-len('.json')] \
            == tj['tile_type']
        tj_by_type[tt] = json.load(open(path))

    # tilegrid + tileconn from the same records
    tiles = {t: dict(grid_x=v['grid_x'], grid_y=v['grid_y'],
                     type=v['type'])
             for t, v in r['tiles'].items()}
    tileconn, _ = conn.nodes_to_tileconn(r['nodes'], r['tiles'])
    tilegrid = {t: dict(grid_x=v['grid_x'], grid_y=v['grid_y'],
                        type=v['type'], sites={})
                for t, v in r['tiles'].items()}

    # The chipdb generator's per-tile-type import loop, condensed
    # (xilinx_device.py get_tile_type_data).
    wires_by_type = {}
    for tt, tj in tj_by_type.items():
        wires_by_name = {}
        for i, (wire, data) in enumerate(sorted(tj['wires'].items())):
            if data is not None:
                float(data['res'])
                float(data['cap'])
            wires_by_name[wire] = i
        wires_by_type[tt] = wires_by_name
        for pip, pd in sorted(tj['pips'].items()):
            assert pd['src_wire'] in wires_by_name
            assert pd['dst_wire'] in wires_by_name
            is_bidi = not bool(int(pd['is_directional']))
            is_route_thru = bool(int(pd['is_pseudo']))
            bool(int(pd['can_invert']))
            if 'is_pass_transistor' in pd:
                bool(int(pd['is_pass_transistor']))
            if 'src_to_dst' in pd:
                s2d = pd['src_to_dst']
                if 'delay' in s2d and s2d['delay'] is not None:
                    min(s2d['delay'][0], s2d['delay'][1])
        for sitedata in tj['sites']:
            _parse_xy(sitedata['name'])
            for pin, pindata in sorted(sitedata['site_pins'].items()):
                if pindata is None:
                    continue
                assert pindata['wire'] in wires_by_name

    # The tilegrid import loop (xilinx_device.py).
    tiles_by_xy = {}
    for tile, td in sorted(tilegrid.items()):
        x, y = int(td['grid_x']), int(td['grid_y'])
        tiles_by_xy[(x, y)] = tile
        for site, st in sorted(td['sites'].items(),
                               key=lambda kv: conn.site_xy(kv[0])):
            _parse_xy(site)
            assert st

    # apply_tileconn (nextpnr-gatecat tileconn.py), condensed.
    node_of = {}

    def find(w):
        node_of.setdefault(w, w)
        while node_of[w] != w:
            w = node_of[w]
        return w

    def union(a, b):
        node_of[find(a)] = find(b)

    for e in tileconn:
        tt0, tt1 = e['tile_types']
        dx, dy = e['grid_deltas']
        for tile, td in tiles_by_xy.items():
            if td['type'] != tt0:
                continue
            nxy = (td['grid_x'] + dx, td['grid_y'] + dy)
            if nxy not in tiles_by_xy:
                continue
            nt = tiles_by_xy[nxy]
            if tiles[nt]['type'] != tt1:
                continue
            for wa, wb in e['wire_pairs']:
                assert wa in wires_by_type[tt0]
                assert wb in wires_by_type[tt1]
                union((tile, wa), (nt, wb))

    # The full pipeline entry point, end to end on the synthetic dump.
    exp_main_args = [
        '--arch', 'TestArch', '--dies', 'xctest',
        '--out', os.path.join(outdir, 'export'),
        '--raw-dir', os.path.dirname(raw),
        '--tilegrid-adapter',
        '--report', os.path.join(outdir, 'report.md'),
    ]
    meta = os.path.join(outdir, 'export-meta')
    os.makedirs(os.path.join(meta, 'meta', 'tiles'))
    with open(os.path.join(meta, 'meta', 'tiles', 'xctest.tsv'),
              'w') as f:
        f.write(TILES_TSV)
    old = sys.argv
    old_build = exp.BUILD
    try:
        exp.BUILD = meta
        sys.argv = ['export_connectivity.py'] + exp_main_args
        exp.main()
        conn_dir = os.path.join(outdir, 'export')
        assert os.path.exists(os.path.join(conn_dir, 'tileconn.json'))
        assert os.path.exists(os.path.join(conn_dir, 'xctest',
                                            'tilegrid_nextpnr.json'))
        assert os.path.exists(os.path.join(outdir, 'report.md'))
        # A second run reuses the cache (.digests sidecar).
        sys.argv = ['export_connectivity.py'] + exp_main_args
        exp.main()
        assert os.path.exists(os.path.join(conn_dir, '.digests'))
    finally:
        sys.argv = old
        exp.BUILD = old_build