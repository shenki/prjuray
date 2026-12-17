#!/usr/bin/env python3
# Copyright 2020-2026 F4PGA Authors
# SPDX-License-Identifier: Apache-2.0
"""Tests for the site-type export (generic/python/sitetypes.py,
generic/python/export_sitetypes.py, xcheck_prjxray.py --site-types).

Everything runs on synthetic raw dumps and synthetic JSON trees -- no
Vivado, no build tree: the dump fixtures stand in for what
generic/tcl/dump_sitetypes.tcl writes (same philosophy as
tests/test_connectivity.py).
"""
import json
import os
import sys

import pytest

import export_sitetypes as exp
import sitetypes as stl
import xcheck_prjxray as xc

# A minimal dump: two SLICEM instances (one with the SLICEL alternate)
# and one SLICEL instance dumped through the MANUAL_ROUTING switch.
# Field order per dump_sitetypes.tcl's header.  The first instance's
# CLK direction query failed ("-": the reducer fills it from the second
# instance) and WDATA exists only on the second instance -- the two
# genuine fill cases (the first instance seeds silently).  Site pips mix
# a BEL-pin pair (A6LUT A1 -> O6) and a site-pin end (CLKINV:CLK where
# CLK is a site pin, deliberately NOT in the CLKINV BEL-pin list -- the
# prjxray-db mix, spec 4.2).


def _t(*fields):
    return '\t'.join(str(f) for f in fields)


DUMP = '\n'.join([
    _t('sitetype', 'SLICEM', 'SLICEL', 2),
    _t('sitetypeinst', 'SLICEM', 'SLICE_X0Y0'),
    _t('sitetypeinst', 'SLICEM', 'SLICE_X1Y0'),
    _t('sitepin', 'SLICEM', 'SLICE_X0Y0', 'A', 'IN'),
    _t('sitepin', 'SLICEM', 'SLICE_X0Y0', 'O', 'OUT'),
    _t('sitepin', 'SLICEM', 'SLICE_X0Y0', 'CLK', '-'),
    _t('sitepin', 'SLICEM', 'SLICE_X1Y0', 'A', 'IN'),
    _t('sitepin', 'SLICEM', 'SLICE_X1Y0', 'O', 'OUT'),
    _t('sitepin', 'SLICEM', 'SLICE_X1Y0', 'CLK', 'IN'),
    # A pin the first instance lacks: a fill note from the second.
    _t('sitepin', 'SLICEM', 'SLICE_X1Y0', 'WDATA', 'IN'),
    _t('sitepip', 'SLICEM', 'SLICE_X0Y0', 'A6LUT', 'A1', 'O6'),
    _t('sitepip', 'SLICEM', 'SLICE_X0Y0', 'CLKINV', 'CLK', 'CLK_B'),
    _t('bel', 'SLICEM', 'SLICE_X0Y0', 'FDRE', 'FDRE', '0'),
    _t('bel', 'SLICEM', 'SLICE_X0Y0', 'A6LUT', 'LUT_OR_MEM6', '0'),
    _t('bel', 'SLICEM', 'SLICE_X0Y0', 'CLKINV', 'CLK_INV', '1'),
    _t('bel', 'SLICEM', 'SLICE_X1Y0', 'FDRE', 'FDRE', '0'),
    _t('bel', 'SLICEM', 'SLICE_X1Y0', 'A6LUT', 'LUT_OR_MEM6', '0'),
    _t('bel', 'SLICEM', 'SLICE_X1Y0', 'CLKINV', 'CLK_INV', '1'),
    # BEL pins (get_bel_pins): CLK is deliberately not a CLKINV pin,
    # so the CLKINV:CLK endpoint classifies as a site pin.
    _t('belpin', 'SLICEM', 'SLICE_X0Y0', 'A6LUT', 'A1'),
    _t('belpin', 'SLICEM', 'SLICE_X0Y0', 'A6LUT', 'O6'),
    _t('belpin', 'SLICEM', 'SLICE_X0Y0', 'CLKINV', 'CLK_B'),
    _t('belpin', 'SLICEM', 'SLICE_X0Y0', 'FDRE', 'D'),
    _t('belpin', 'SLICEM', 'SLICE_X0Y0', 'FDRE', 'C'),
    _t('belcfg', 'SLICEM', 'SLICE_X0Y0', 'FDRE', 'IS_C_INVERTED', '0',
       '0,1'),
    _t('belcfg', 'SLICEM', 'SLICE_X0Y0', 'FDRE', 'SRX_PROHIBIT', '0',
       '-'),
    _t('belcfg', 'SLICEM', 'SLICE_X1Y0', 'FDRE', 'IS_C_INVERTED', '0',
       '0,1'),
    # The alternate type, dumped through the MANUAL_ROUTING switch.
    _t('sitetype', 'SLICEL', '-', 2),
    _t('sitetypeinst', 'SLICEL', 'SLICE_X0Y0'),
    _t('sitepin', 'SLICEL', 'SLICE_X0Y0', 'A', 'IN'),
    _t('sitepin', 'SLICEL', 'SLICE_X0Y0', 'O', 'OUT'),
    _t('bel', 'SLICEL', 'SLICE_X0Y0', 'FDRE', 'FDRE', '0'),
    _t('belpin', 'SLICEL', 'SLICE_X0Y0', 'FDRE', 'D'),
]) + '\n'

# A second fixture exercising every "-"-fill branch of the reducer at
# once (the "-" on the FIRST instance, so the fill direction fires) plus
# a single-instance type whose "-" endpoint / direction must surface as
# validation problems.
DUMP2 = '\n'.join([
    _t('sitetype', 'TST', '-', 2),
    _t('sitetypeinst', 'TST', 'TA'),
    _t('sitetypeinst', 'TST', 'TB'),
    _t('sitepin', 'TST', 'TA', 'A', 'IN'),
    _t('sitepin', 'TST', 'TB', 'A', 'IN'),
    # pip to_pin "-" filled from the second instance
    _t('sitepip', 'TST', 'TA', 'CLKINV', 'CLK', '-'),
    _t('sitepip', 'TST', 'TB', 'CLKINV', 'CLK', 'CLK_B'),
    # BEL type "-" filled from the second instance
    _t('bel', 'TST', 'TA', 'CLKINV', '-', '1'),
    _t('bel', 'TST', 'TB', 'CLKINV', 'CLK_INV', '1'),
    # cfg default + VALUES "-" filled from the second instance ...
    _t('belcfg', 'TST', 'TA', 'FDRE', 'IS_C', '-', '-'),
    _t('belcfg', 'TST', 'TB', 'FDRE', 'IS_C', '0', '0,1'),
    # ... while a differing VALUES list is reported, not filled
    _t('belcfg', 'TST', 'TA', 'FDRE', 'OTHER', '0', '1,2'),
    _t('belcfg', 'TST', 'TB', 'FDRE', 'OTHER', '0', '2,1'),
    # Single-instance type: "-" endpoint and "-" direction are
    # validation problems (never exported silently).
    _t('sitetype', 'SGL', '-', 1),
    _t('sitetypeinst', 'SGL', 'SA'),
    _t('sitepin', 'SGL', 'SA', 'B', '-'),
    _t('sitepip', 'SGL', 'SA', 'FDRE', 'D', '-'),
    _t('bel', 'SGL', 'SA', 'FDRE', 'FDRE', '0'),
]) + '\n'

# dump_types.tcl sitetype records: <type> <example> <nbels> <nsitepips>
TYPES_TXT = '\n'.join([
    'tiletype CLEM 4 CLBLL_L_X2Y5 100 2 50',
    'sitetype SLICEM SLICE_X0Y0 3 2',
    'sitetype SLICEL SLICE_X0Y0 1 0',
]) + '\n'


@pytest.fixture
def dump(tmp_path):
    def _dump(name='st.txt', text=DUMP):
        p = tmp_path / name
        p.write_text(text)
        return str(p)
    return _dump


@pytest.fixture
def protos(dump):
    records = stl.parse(dump())
    types, dis = stl.reduce_types(records)
    return types, dis


# ---------------------------------------------------------------------------
# 1. Parser


def test_parse(dump):
    r = stl.parse(dump())
    assert r['parse_problems'] == []
    assert r['sitetypes']['SLICEM'] == dict(alts=['SLICEL'], count=2,
                                            failed=False,
                                            failed_instances=0)
    assert r['sitetypes']['SLICEL'] == dict(alts=[], count=2,
                                            failed=False,
                                            failed_instances=0)
    assert list(r['instances']['SLICEM']) == ['SLICE_X0Y0',
                                              'SLICE_X1Y0']
    assert r['sitepins'][('SLICEM', 'SLICE_X0Y0', 'A')] == 'IN'
    assert ('SLICEM', 'SLICE_X0Y0', 'A6LUT', 'A1', 'O6') in r['sitepips']
    assert r['bels'][('SLICEM', 'SLICE_X0Y0', 'CLKINV')] == dict(
        type='CLK_INV', is_routing='1')
    assert ('SLICEM', 'SLICE_X0Y0', 'A6LUT', 'A1') in r['belpins']
    assert ('SLICEM', 'SLICE_X0Y0', 'FDRE', 'IS_C_INVERTED', '0',
            '0,1') in r['belcfg']


def test_parse_partial_switch_failures(dump):
    # The 4-field sitetype record carries the partial-failure count.
    text = DUMP.replace(_t('sitetype', 'SLICEL', '-', 2),
                        _t('sitetype', 'SLICEL', '-', 2, 1))
    r = stl.parse(dump('partial.txt', text))
    assert r['sitetypes']['SLICEL']['failed_instances'] == 1
    assert r['sitetypes']['SLICEL']['failed'] is False


def test_parse_failed_alternate(dump):
    text = DUMP.replace(_t('sitetype', 'SLICEL', '-', 2),
                        _t('sitetype', 'SLICEL', '-', -1))
    r = stl.parse(dump('fail.txt', text))
    assert r['sitetypes']['SLICEL']['failed'] is True
    types, _ = stl.reduce_types(r)
    # A failed alternate type stays out of the prototypes (Q13: it is
    # reported from the records, never silently exported).
    assert 'SLICEL' not in types


def test_parse_bounds(dump):
    # N-7: a truncated / malformed line is collected as a problem and
    # skipped -- never an IndexError, never a silent misparse; the good
    # records around it still parse.
    text = (DUMP
            + 'sitetype\tTRUNC\t-\n'               # 3 fields
            + 'weird\tkind\tfields\n'              # unknown kind
            + 'sitepin\tSLICEM\tS\tA\tIN\textra\n'  # 6 fields
            + 'sitetype\tOK4\t-\t2\t1\n')          # 5 fields: fine
    r = stl.parse(dump('bad.txt', text))
    assert len(r['parse_problems']) == 3
    assert any('sitetype record with 3 fields' in p
               for p in r['parse_problems'])
    assert any('unknown record kind' in p
               for p in r['parse_problems'])
    assert any('sitepin record with 6 fields' in p
               for p in r['parse_problems'])
    assert r['sitetypes']['SLICEM']['count'] == 2
    assert r['sitetypes']['OK4']['failed_instances'] == 1


# ---------------------------------------------------------------------------
# 2. Reducer


def test_reduce_union_and_fill(protos):
    types, dis = protos
    proto = types['SLICEM']
    # The genuine fills: CLK's "-" direction and the WDATA pin the
    # first instance lacks.
    assert proto['pins'] == {'A': 'IN', 'O': 'OUT', 'CLK': 'IN',
                             'WDATA': 'IN'}
    assert any('site pin WDATA filled from another instance' in d
               for d in dis)
    assert any('site pin CLK: direction filled from another instance'
               in d for d in dis)
    # The first instance seeds silently: no note for its own pins
    # (the G3-1 evidence stays discriminative).
    assert not any('site pin A' in d or 'site pin O' in d
                   for d in dis)
    # Bels / pips / cfgs unioned, instance count tracked.
    assert proto['instances'] == 2
    assert set(proto['bels']) == {'FDRE', 'A6LUT', 'CLKINV'}
    assert proto['belpins']['A6LUT'] == {'A1', 'O6'}
    assert proto['pips'][('CLKINV', 'CLK')] == 'CLK_B'
    assert proto['alts'] == ['SLICEL']


def test_reduce_dash_fills(dump):
    # Every "-"-fill branch of the reducer, with the "-" on the FIRST
    # instance so the fill direction fires.
    types, dis = stl.reduce_types(stl.parse(dump('dash.txt', DUMP2)))
    tst = types['TST']
    assert tst['pips'][('CLKINV', 'CLK')] == 'CLK_B'    # to_pin fill
    assert tst['bels']['CLKINV']['type'] == 'CLK_INV'   # BEL type fill
    cfg = tst['cfgs'][('FDRE', 'IS_C')]
    assert cfg == dict(default='0', values='0,1')       # default+VALUES
    assert any('VALUES 1,2 != 2,1 (first kept)' in d for d in dis)
    # The single-instance type's "-" endpoint / direction are
    # validation problems, not silent exports.
    problems, _ = stl.validate_type('SGL', types['SGL'])
    assert any("site pip FDRE:D: missing to_pin" in p
               for p in problems)
    assert any("direction '-' is not IN/OUT/INOUT" in p
               for p in problems)


def test_reduce_direction_conflict(dump):
    text = DUMP.replace(
        _t('sitepin', 'SLICEM', 'SLICE_X1Y0', 'O', 'OUT'),
        _t('sitepin', 'SLICEM', 'SLICE_X1Y0', 'O', 'IN'))
    with pytest.raises(stl.ConflictError, match='direction'):
        stl.reduce_types(stl.parse(dump('bad.txt', text)))


def test_reduce_pip_to_conflict(dump):
    text = DUMP + '\n'.join([
        _t('sitetypeinst', 'SLICEM', 'SLICE_X0Y0'),
        _t('sitepip', 'SLICEM', 'SLICE_X0Y0', 'A6LUT', 'A1', 'O5'),
    ]) + '\n'
    with pytest.raises(stl.ConflictError, match='to_pin'):
        stl.reduce_types(stl.parse(dump('bad.txt', text)))


def test_reduce_beltype_conflict(dump):
    text = DUMP.replace(
        _t('bel', 'SLICEM', 'SLICE_X1Y0', 'A6LUT', 'LUT_OR_MEM6', '0'),
        _t('bel', 'SLICEM', 'SLICE_X1Y0', 'A6LUT', 'LUT6', '0'))
    with pytest.raises(stl.ConflictError, match='type'):
        stl.reduce_types(stl.parse(dump('bad.txt', text)))


def test_reduce_cfg_default_conflict(dump):
    text = DUMP.replace(
        _t('belcfg', 'SLICEM', 'SLICE_X1Y0', 'FDRE', 'IS_C_INVERTED',
           '0', '0,1'),
        _t('belcfg', 'SLICEM', 'SLICE_X1Y0', 'FDRE', 'IS_C_INVERTED',
           '1', '0,1'))
    with pytest.raises(stl.ConflictError, match='default'):
        stl.reduce_types(stl.parse(dump('bad.txt', text)))


def test_reduce_instances_without_sitetetypeinst(dump):
    # NIT 13: an instance that dumped records without a sitetypeinst
    # line is still reduced (the fallback must not drop it silently).
    text = DUMP.replace(
        _t('sitetypeinst', 'SLICEM', 'SLICE_X1Y0'), '')
    types, _ = stl.reduce_types(stl.parse(dump('noinst.txt', text)))
    proto = types['SLICEM']
    assert proto['instances'] == 2
    assert proto['pins']['WDATA'] == 'IN'


def test_merge_records(dump, tmp_path):
    # Two dies with identical structure: instances deduped by name, no
    # conflicts.
    r1 = stl.parse(dump('d1.txt'))
    p2 = tmp_path / 'd2.txt'
    p2.write_text(DUMP)
    r2 = stl.parse(str(p2))
    out = stl.merge_records(stl.empty_records(), r1)
    conflicts = []
    stl.merge_records(out, r2, conflicts)
    assert list(out['instances']['SLICEM']) == ['SLICE_X0Y0',
                                                'SLICE_X1Y0']
    assert conflicts == []
    # A failed record only replaces when nothing better exists.
    r3 = dict(r1)
    r3['sitetypes'] = dict(r1['sitetypes'])
    r3['sitetypes']['SLICEL'] = dict(alts=[], count=None, failed=True,
                                     failed_instances=2)
    out2 = stl.merge_records(stl.empty_records(), r3)
    stl.merge_records(out2, r1)
    assert out2['sitetypes']['SLICEL']['failed'] is False


def test_merge_records_keeps_belpins(dump):
    # N-1 regression at the unit level: the merge carries the belpin
    # records (a dropped carry made the CLI validation permanently
    # fall back to site-pin-only).
    r1 = stl.parse(dump('d1.txt'))
    out = stl.merge_records(stl.empty_records(), r1)
    assert len(out['belpins']) == len(r1['belpins'])
    # Cross-die union: the second die's extra pin merges in, an exact
    # duplicate is deduped.
    text2 = DUMP + _t('belpin', 'SLICEM', 'SLICE_X1Y0', 'A6LUT', 'A2') \
        + '\n'
    p2 = dump('d2.txt', text2)
    r2 = stl.parse(p2)
    out2 = stl.merge_records(out, r2)
    assert ('SLICEM', 'SLICE_X1Y0', 'A6LUT', 'A2') in out2['belpins']
    before = len(out2['belpins'])
    stl.merge_records(out2, r1)          # exact duplicates: no growth
    assert len(out2['belpins']) == before


def test_merge_cross_die_conflicts(dump, tmp_path):
    # Site names collide across dies (SLICE_X0Y0 exists in every die):
    # a dict-record disagreement is detected and reported (first die
    # kept), a site-PIP disagreement reaches the reducer as two
    # instances and raises ConflictError.
    text_dir = DUMP.replace(
        _t('sitepin', 'SLICEM', 'SLICE_X0Y0', 'O', 'OUT'),
        _t('sitepin', 'SLICEM', 'SLICE_X0Y0', 'O', 'IN'))
    p_dir = tmp_path / 'dir.txt'
    p_dir.write_text(text_dir)
    r1 = stl.parse(dump('a.txt'))
    r2 = stl.parse(str(p_dir))
    out = stl.merge_records(stl.empty_records(), r1)
    conflicts = []
    stl.merge_records(out, r2, conflicts)
    assert len(conflicts) == 1
    assert 'direction OUT != IN (cross-die disagreement' in \
        conflicts[0]
    assert out['sitepins'][('SLICEM', 'SLICE_X0Y0', 'O')] == 'OUT'
    # Order independence of the *reported* outcome: the conflict names
    # both values either way.
    out_b = stl.merge_records(stl.empty_records(), r2)
    conflicts_b = []
    stl.merge_records(out_b, r1, conflicts_b)
    assert len(conflicts_b) == 1
    # A cross-die to_pin disagreement is not collapsed: both tuples
    # survive into the reducer, which raises.
    text_pip = DUMP.replace(
        _t('sitepip', 'SLICEM', 'SLICE_X0Y0', 'A6LUT', 'A1', 'O6'),
        _t('sitepip', 'SLICEM', 'SLICE_X0Y0', 'A6LUT', 'A1', 'O5'))
    p_pip = tmp_path / 'pip.txt'
    p_pip.write_text(text_pip)
    out3 = stl.merge_records(stl.empty_records(), r1)
    stl.merge_records(out3, stl.parse(str(p_pip)))
    with pytest.raises(stl.ConflictError, match='to_pin'):
        stl.reduce_types(out3)


# ---------------------------------------------------------------------------
# 3. Schema contract (the reads of prjxray/site_type.py:25-39 and of the
# old prjuray-db consumers: site_pins direction-only, site_pips keyed
# "<BEL>:<from_pin>", type; the additive fields must be ignorable)


def test_schema_contract(protos):
    types, _ = protos
    sj = stl.build_sitetypes_json('SLICEM', types['SLICEM'])
    # prjxray/site_type.py: the type field and the site_pins direction
    # enum (IN / OUT / INOUT).
    assert sj['type'] == 'SLICEM'
    for pin, data in sj['site_pins'].items():
        assert list(data) == ['direction']
        assert data['direction'] in ('IN', 'OUT', 'INOUT')
    # site_pips: "<BEL>:<from_pin>" keys, from_pin / to_pin fields.
    for key, data in sj['site_pips'].items():
        bel, _, fp = key.partition(':')
        assert bel and fp
        assert data['from_pin'] == fp
        assert data['to_pin']
    # The prjxray-db mix: CLKINV:CLK names a site pin, A6LUT:A1 a BEL
    # pin (spec 2.1).
    assert 'CLKINV:CLK' in sj['site_pips']
    assert 'A6LUT:A1' in sj['site_pips']
    # Additive fields: string flags (the tile_type convention), a bel
    # type and the alternate list.
    assert sj['bels']['CLKINV'] == dict(type='CLK_INV', is_routing='1')
    for b in sj['bels'].values():
        assert b['is_routing'] in ('0', '1')
        int(b['is_routing'])
    assert sj['alternate_types'] == ['SLICEL']
    # A consumer that reads only the prjxray schema keys (the exact
    # reads of prjxray/site_type.py) never touches the additions.
    site_type = sj['type']
    directions = [d['direction'] for d in sj['site_pins'].values()]
    assert site_type == 'SLICEM' and 'IN' in directions


def test_alternate_types_deduped():
    proto = dict(type='X', pins={}, pips={}, bels={}, belpins={},
                 cfgs={}, instances=1,
                 alts=['SLICEL', 'SLICEL', 'SLICEM', 'SLICEM'])
    sj = stl.build_sitetypes_json('X', proto)
    assert sj['alternate_types'] == ['SLICEL', 'SLICEM']


def test_round_trip(protos, tmp_path):
    types, _ = protos
    outdir = str(tmp_path / 'out')
    os.makedirs(outdir)
    for st, proto in types.items():
        sj = stl.build_sitetypes_json(st, proto)
        path = os.path.join(outdir, f'site_type_{st}.json')
        stl.write_json(path, sj)
        # The consumer keys the site type on the file name (the prjxray
        # db.py filename scan).
        assert os.path.basename(path)[len('site_type_'):-len('.json')] \
            == sj['type']
        loaded = json.load(open(path))
        assert loaded['site_pins'] == sj['site_pins']


# ---------------------------------------------------------------------------
# 4. Validation rules (spec 4.2)


def test_validate_endpoints(protos):
    types, _ = protos
    problems, stats = stl.validate_type('SLICEM', types['SLICEM'])
    assert problems == []
    # A6LUT:A1 -> O6 are BEL pins (the belpin inventory); CLKINV:CLK
    # starts on the site pin CLK (deliberately not a CLKINV BEL pin),
    # CLK_B is a BEL pin.
    assert stats == {'pips': 2, 'bel_pin_ends': 3, 'site_pin_ends': 1,
                     'unresolved_ends': 0}


def test_validate_unresolved_endpoint(dump):
    text = DUMP + '\n'.join([
        _t('sitepip', 'SLICEM', 'SLICE_X0Y0', 'FDRE', 'Q', 'CE'),
    ]) + '\n'
    types, _ = stl.reduce_types(stl.parse(dump('bad.txt', text)))
    problems, stats = stl.validate_type('SLICEM', types['SLICEM'])
    # Q and CE are neither pins of FDRE (D, C) nor site pins.
    assert stats['unresolved_ends'] == 2
    assert any("from_pin 'Q' is neither a pin of BEL FDRE nor a site "
               'pin' in p for p in problems)


def test_validate_no_belpin_inventory_falls_back(dump):
    # An older raw dump without belpin records: the endpoint is
    # classified from the site-pin set alone (no unresolved problem).
    text = '\n'.join(l for l in DUMP.splitlines()
                     if not l.startswith('belpin\t')) + '\n'
    types, _ = stl.reduce_types(stl.parse(dump('nobel.txt', text)))
    problems, stats = stl.validate_type('SLICEM', types['SLICEM'])
    assert problems == []
    assert stats['unresolved_ends'] == 0
    assert stats['bel_pin_ends'] == 3 and stats['site_pin_ends'] == 1


def test_validate_direction_vocabulary(protos):
    types, _ = protos
    proto = dict(types['SLICEM'])
    proto['pins'] = dict(proto['pins'])
    proto['pins']['A'] = '-'   # a "-" leaked from a failed query
    problems, _ = stl.validate_type('SLICEM', proto)
    assert any("site pin A: direction '-' is not IN/OUT/INOUT" in p
               for p in problems)


def test_validate_unknown_bel(dump):
    text = DUMP.replace(
        _t('bel', 'SLICEM', 'SLICE_X0Y0', 'CLKINV', 'CLK_INV', '1'),
        '').replace(
        _t('bel', 'SLICEM', 'SLICE_X1Y0', 'CLKINV', 'CLK_INV', '1'), '')
    r = stl.parse(dump('bad.txt', text))
    types, _ = stl.reduce_types(r)
    problems, _ = stl.validate_type('SLICEM', types['SLICEM'])
    assert any('CLKINV:CLK names BEL CLKINV' in p for p in problems)


def test_validate_cfg_default_not_in_values(dump):
    text = DUMP.replace(
        _t('belcfg', 'SLICEM', 'SLICE_X0Y0', 'FDRE', 'IS_C_INVERTED',
           '0', '0,1'),
        _t('belcfg', 'SLICEM', 'SLICE_X0Y0', 'FDRE', 'IS_C_INVERTED',
           '2', '0,1')).replace(
        _t('belcfg', 'SLICEM', 'SLICE_X1Y0', 'FDRE', 'IS_C_INVERTED',
           '0', '0,1'),
        _t('belcfg', 'SLICEM', 'SLICE_X1Y0', 'FDRE', 'IS_C_INVERTED',
           '2', '0,1'))
    r = stl.parse(dump('bad.txt', text))
    types, _ = stl.reduce_types(r)
    problems, _ = stl.validate_type('SLICEM', types['SLICEM'])
    assert any("default '2' not in VALUES" in p for p in problems)
    # An unenumerated property (VALUES "-") is skipped.
    assert not any('SRX_PROHIBIT' in p for p in problems)


# ---------------------------------------------------------------------------
# 5. wire_intents scaffold (spec 2.2.2-2.2.3)


def test_wire_intents_scaffold():
    doc, sugg = stl.wire_intents_scaffold(
        ['GND_WIRE', 'VCC_WIRE', 'HCLK_LEAF', 'BOUNCE_0', 'A1',
         'GND_WIRE'])
    # The full intents table (constids; 18 and 27 absent), empty tiles.
    assert doc['intents']['0'] == 'GENERIC'
    assert doc['intents']['31'] == 'REFCLK'
    assert '18' not in doc['intents']
    assert doc['tiles'] == {}
    # The suggestions: one class per wire, first matching pattern wins
    # (BOUNCE / LEAF before CLK, so a "..._LEAF" name is pinfeed even
    # when it also contains CLK).
    assert dict(sugg) == {'GND_WIRE': 'GND', 'VCC_WIRE': 'VCC',
                          'HCLK_LEAF': 'PINFEED', 'BOUNCE_0': 'BOUNCEIN'}
    doc2, sugg2 = stl.wire_intents_scaffold(['CLK_HROUTE_X0'])
    assert sugg2 == [('CLK_HROUTE_X0', 'CLKPIN')]


# ---------------------------------------------------------------------------
# 6. Census (G3-2) and the exporter CLI


def test_read_sitetypes_txt(tmp_path):
    p = tmp_path / 'types.txt'
    p.write_text(TYPES_TXT)
    out = exp.read_sitetypes_txt(str(p))
    assert out['SLICEM'] == ('SLICE_X0Y0', '3', '2')
    assert out['SLICEL'] == ('SLICE_X0Y0', '1', '0')
    # A failed dump_types record (sitetype <st> <s> -1 -1 alt) and a
    # truncated one (no nsitepips field).
    p.write_text(TYPES_TXT + 'sitetype FOO X -1 -1 alt\n'
               'sitetype BAR Y 3\n')
    out = exp.read_sitetypes_txt(str(p))
    assert out['FOO'] == ('X', '-1', '-1')
    assert out['BAR'] == ('Y', '3', '-')
    assert exp.read_sitetypes_txt(str(tmp_path / 'nope.txt')) == {}


def test_census_match_mismatch(dump, tmp_path):
    p = tmp_path / 'types.txt'
    p.write_text(TYPES_TXT)
    r = stl.parse(dump())
    rows = {x['type']: x for x in exp.census(r, exp.read_sitetypes_txt(
        str(p)))}
    # SLICEM: 3 BELs per dumped instance == the types.txt nbels, but
    # its second instance dumps no site PIPs (fixture shortcut), so the
    # counts vary and the census flags the nsitepips mismatch.
    assert rows['SLICEM']['bels_uniform'] is True
    assert rows['SLICEM']['sitepips_uniform'] is False
    # N-2: the site-pin column is the G3-1 count-level evidence -- the
    # first instance has 3 pins, the second a 4th (WDATA), so the pin
    # counts vary.
    assert rows['SLICEM']['pins'] == 3
    assert rows['SLICEM']['pins_uniform'] is False
    assert rows['SLICEM']['exp_bels'] == 3
    assert rows['SLICEM']['exp_sitepips'] == 2
    assert rows['SLICEM']['mismatch'] is True
    assert not rows['SLICEL']['mismatch']


def test_census_malformed_types_txt(dump, tmp_path):
    # A truncated / junk record degrades to "no expectation" instead of
    # crashing the export with a ValueError.
    p = tmp_path / 'types.txt'
    p.write_text('sitetype SLICEM X 3\nsitetype SLICEL X -\n')
    r = stl.parse(dump())
    rows = {x['type']: x for x in exp.census(r, exp.read_sitetypes_txt(
        str(p)))}
    assert rows['SLICEM']['exp_bels'] == 3
    assert rows['SLICEM']['exp_sitepips'] is None
    assert rows['SLICEM']['mismatch'] is False
    assert rows['SLICEL']['exp_bels'] is None


def _run_export(monkeypatch, tmp_path, args_extra=(), raw='xctest.txt',
                text=DUMP, conn_sites=None):
    meta = tmp_path / 'build'
    os.makedirs(meta / 'meta' / 'types', exist_ok=True)
    os.makedirs(meta / 'meta' / 'tiles', exist_ok=True)
    raw_path = tmp_path / raw
    raw_path.write_text(text)
    (meta / 'meta' / 'types' / 'xctest.txt').write_text(TYPES_TXT)
    (meta / 'meta' / 'tiles' / 'xctest.tsv').write_text(
        'part xcku3p-sfvc784-1-e ultrascaleplus XCKU3P\n')
    if conn_sites is not None:
        conn = meta / 'db' / 'TestArch' / 'connectivity'
        os.makedirs(conn, exist_ok=True)
        (conn / 'tile_type_CLEM.json').write_text(json.dumps(
            {'tile_type': 'CLEM', 'wires': {'GND_WIRE': None},
             'sites': conn_sites}))
    outdir = str(meta / 'db' / 'TestArch' / 'sitetypes')
    args = ['--arch', 'TestArch', '--dies', 'xctest', '--out', outdir,
            '--raw-dir', str(tmp_path), '--wire-intents',
            '--report', str(meta / 'logs' / 'sitetypes_TestArch.md')]
    args += list(args_extra)
    monkeypatch.setattr(exp, 'BUILD', str(meta))
    sys.argv = ['export_sitetypes.py'] + args
    exp.main()
    return meta, outdir


def test_export_cli(dump, tmp_path, monkeypatch):
    # End to end over the exporter CLI (monkeypatched build tree).
    meta, outdir = _run_export(monkeypatch, tmp_path)
    assert os.path.exists(os.path.join(outdir, 'site_type_SLICEM.json'))
    assert os.path.exists(os.path.join(outdir, 'site_type_SLICEL.json'))
    assert os.path.exists(os.path.join(outdir, 'wire_intents.json'))
    assert os.path.exists(os.path.join(outdir, '.digests'))
    wi = json.load(open(os.path.join(outdir, 'wire_intents.json')))
    assert wi['tiles'] == {} and wi['intents']['31'] == 'REFCLK'
    report = open(meta / 'logs' / 'sitetypes_TestArch.md').read()
    # The G3-2 census section, the collision warning and the census
    # mismatch of the fixture.
    assert '## Die xctest' in report
    assert 'not** the nextpnr' in report
    assert 'do not match nbels' in report
    # A second run reuses the cache (.digests sidecar).
    sys.argv = ['export_sitetypes.py', '--arch', 'TestArch',
                '--dies', 'xctest', '--out', outdir,
                '--raw-dir', str(tmp_path), '--wire-intents',
                '--report',
                str(meta / 'logs' / 'sitetypes_TestArch.md')]
    exp.main()
    d = json.load(open(os.path.join(outdir, '.digests')))
    assert 'site_type_SLICEM.json' in d['files']


def test_export_missing_dump(tmp_path, monkeypatch):
    monkeypatch.setattr(exp, 'BUILD', str(tmp_path / 'build'))
    sys.argv = ['export_sitetypes.py', '--arch', 'A', '--dies',
                'nodie', '--out', str(tmp_path / 'o'),
                '--raw-dir', str(tmp_path)]
    with pytest.raises(SystemExit, match='no site-type dump'):
        exp.main()


def test_export_types_filter(tmp_path, monkeypatch):
    _, outdir = _run_export(monkeypatch, tmp_path,
                            args_extra=('--types', '^SLICEM$'))
    names = [f for f in os.listdir(outdir)
             if f.startswith('site_type_')]
    assert names == ['site_type_SLICEM.json']


def test_export_cli_belpin_validation(tmp_path, monkeypatch):
    # N-1 regression at the CLI level -- the only layer where
    # merge_records, reduce_types and validate_type are connected.  The
    # fixture adds an FDRE pip whose Q / CE endpoints are in neither
    # class; if the merge ever drops the belpins again, the inventory
    # is empty, the fallback hides the endpoints and this test fails
    # (the report would print "No validation problems" while claiming
    # the inventory was checked).
    text = DUMP + _t('sitepip', 'SLICEM', 'SLICE_X0Y0', 'FDRE',
                     'Q', 'CE') + '\n'
    meta, _ = _run_export(monkeypatch, tmp_path, text=text)
    report = open(meta / 'logs' / 'sitetypes_TestArch.md').read()
    assert 'validation problem' in report
    assert ("from_pin 'Q' is neither a pin of BEL FDRE nor a site pin"
            in report)
    assert "to_pin 'CE' is neither a pin of BEL FDRE nor a site pin" \
        in report
    assert '2 unresolved' in report
    # N-3: the inventory presence self-reports (4 BELs, 4 inventories:
    # SLICEM's FDRE/A6LUT/CLKINV + SLICEL's FDRE).
    assert 'BEL-pin inventory: 4 of 4 BELs' in report
    assert 'endpoint validation active' in report


def test_export_degraded_inventory_line(tmp_path, monkeypatch):
    # N-3: a dump without belpin records self-reports the degradation.
    text = '\n'.join(l for l in DUMP.splitlines()
                     if not l.startswith('belpin\t')) + '\n'
    meta, _ = _run_export(monkeypatch, tmp_path, text=text)
    report = open(meta / 'logs' / 'sitetypes_TestArch.md').read()
    assert 'BEL-pin inventory: 0 of 4 BELs' in report
    assert 'DEGRADED to site-pin-only' in report


def test_export_parse_problems_banner(tmp_path, monkeypatch):
    # N-7 at the CLI level: a malformed dump line reaches the report.
    text = DUMP + 'sitetype\tTRUNC\t-\n'
    meta, _ = _run_export(monkeypatch, tmp_path, text=text)
    report = open(meta / 'logs' / 'sitetypes_TestArch.md').read()
    assert 'malformed dump line' in report
    assert 'sitetype record with 3 fields' in report


def test_export_report_sections(tmp_path, monkeypatch):
    # The G3-1 / Q13 evidence paths: a failed alternate, a partially
    # failed one, validation problems and the cross-die conflict
    # report all reach the markdown report.
    text = (DUMP.replace(_t('sitetype', 'SLICEL', '-', 2),
                         _t('sitetype', 'SLICEL', '-', 2, 1))
            + _t('sitetype', 'FAILALT', '-', -1) + '\n')
    text = text.replace(
        _t('belcfg', 'SLICEM', 'SLICE_X0Y0', 'FDRE', 'IS_C_INVERTED',
           '0', '0,1'),
        _t('belcfg', 'SLICEM', 'SLICE_X0Y0', 'FDRE', 'IS_C_INVERTED',
           '2', '0,1')).replace(
        _t('belcfg', 'SLICEM', 'SLICE_X1Y0', 'FDRE', 'IS_C_INVERTED',
           '0', '0,1'),
        _t('belcfg', 'SLICEM', 'SLICE_X1Y0', 'FDRE', 'IS_C_INVERTED',
           '2', '0,1'))
    meta, _ = _run_export(monkeypatch, tmp_path, text=text)
    report = open(meta / 'logs' / 'sitetypes_TestArch.md').read()
    assert 'FAILALT' in report and 'failed on every sampled instance' \
        in report
    assert 'partially failed' in report and 'SLICEL (1)' in report
    assert 'validation problem' in report
    assert "default '2' not in VALUES" in report


def test_export_g37_join_clean(tmp_path, monkeypatch):
    good = [{'name': 'X0Y0', 'prefix': 'SLICE', 'type': 'SLICEM',
             'site_pins': {'A': {'wire': 'W1', 'direction': 'IN'},
                           'O': None}}]
    meta, _ = _run_export(monkeypatch, tmp_path, conn_sites=good)
    report = open(meta / 'logs' / 'sitetypes_TestArch.md').read()
    assert '## Site-type join (G3-7)' in report
    assert 'Every site pin referenced by the Stage 2' in report


def test_export_g37_join_problems(tmp_path, monkeypatch):
    bad = [{'name': 'X0Y0', 'prefix': 'SLICE', 'type': 'SLICEM',
            'site_pins': {'A': {'wire': 'W1', 'direction': 'IN'},
                          'Z9': {'wire': 'W2', 'direction': 'IN'},
                          'O': {'wire': 'W3', 'direction': 'OUT'}}}]
    # O is OUT in the site type; Z9 does not exist there.
    bad[0]['site_pins']['O'] = {'wire': 'W3', 'direction': 'IN'}
    meta, _ = _run_export(monkeypatch, tmp_path, conn_sites=bad)
    report = open(meta / 'logs' / 'sitetypes_TestArch.md').read()
    assert 'site pin Z9 of site type SLICEM is not in the site type' \
        in report
    assert "site pin O of site type SLICEM: direction IN != OUT" \
        in report


# ---------------------------------------------------------------------------
# 7. xcheck --site-types (G3-3 tooling, synthetic trees)


def _write_sitetypes(d, name, obj):
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, name), 'w') as f:
        json.dump(obj, f)


def test_xcheck_site_types(tmp_path):
    pxdb = tmp_path / 'pxdb'
    ours = tmp_path / 'ours'
    # The flat prjxray-db layout, the old prjuray-db site_types/
    # subdirectory layout, and a thin family (tilegrid but no site
    # types).
    _write_sitetypes(str(pxdb / 'artix7'), 'site_type_SLICEL.json', {
        'type': 'SLICEL',
        'site_pins': {'A': {'direction': 'IN'},
                      'O': {'direction': 'OUT'}},
        'site_pips': {'A6LUT:A1': {'from_pin': 'A1', 'to_pin': 'O6'}},
    })
    _write_sitetypes(str(pxdb / 'kintex7' / 'site_types'),
                     'site_type_RAMB18E1.json', {
                         'type': 'RAMB18E1',
                         'site_pins': {'A': {'direction': 'IN'}},
                         'site_pips': {},
                     })
    os.makedirs(str(pxdb / 'spartan7' / 'xc7s15'))
    _write_sitetypes(str(ours), 'site_type_SLICEL.json', {
        'type': 'SLICEL',
        'site_pins': {'A': {'direction': 'IN'},
                      'O': {'direction': 'IN'},   # direction mismatch
                      'CE': {'direction': 'IN'}},  # extra pin
        'site_pips': {'A6LUT:A1': {'from_pin': 'A1', 'to_pin': 'O6'},
                      'FDRE:D': {'from_pin': 'D', 'to_pin': 'Q'}},
        'bels': {'A6LUT': {'type': 'LUT', 'is_routing': '0'}},
        'alternate_types': ['SLICEM'],
    })
    _write_sitetypes(str(ours), 'site_type_DSP48E2.json', {
        'type': 'DSP48E2', 'site_pins': {}, 'site_pips': {},
    })
    devices = [('artix7', 'xa7s15', 'xa7s15', None),
               ('kintex7', 'xc7k160t', 'xc7k160t', None),
               ('spartan7', 'xc7s15', 'xc7s15', None)]
    out = xc.report_site_types(str(ours), str(pxdb), devices)
    text = '\n'.join(out)
    # Shared type: pin set diffs, direction mismatch, pip diffs, and the
    # additive fields ignored (no crash on bels).
    assert '## Site types' in text
    assert '### artix7' in text and '### kintex7' in text
    assert '| SLICEL | 1 | 1 / 0 | 1 (`O`' in text
    assert 'site PIPs only in ours: `FDRE:D`' in text
    # The old prjuray-db layout is found in site_types/ too.
    assert 'RAMB18E1' in text          # prjxray-only (kintex7 family)
    # A thin checkout family is called out, not read as an absence.
    assert 'thin checkout' in text and 'spartan7' in text
    # US+ types have no prjxray-db counterpart: ours-only.
    assert 'DSP48E2' in text and 'only in our export' in text


def test_xcheck_site_types_empty(tmp_path):
    out = xc.report_site_types(str(tmp_path / 'nope'), str(tmp_path),
                               [])
    assert any('No site_type_*.json' in line for line in out)


def test_xcheck_default_output_unchanged(tmp_path, monkeypatch):
    # main() without --site-types produces the same bytes as before the
    # extension: no "## Site types" section, deterministic across runs.
    build = tmp_path / 'build'
    pxdb = tmp_path / 'pxdb'
    _write_sitetypes(str(pxdb / 'artix7'), 'site_type_SLICEL.json',
                     {'type': 'SLICEL', 'site_pins': {},
                      'site_pips': {}})
    os.makedirs(str(pxdb / 'artix7' / 'xa7s15'))
    with open(str(pxdb / 'artix7' / 'xa7s15' / 'tilegrid.json'), 'w') \
            as f:
        json.dump({}, f)
    # A minimal build tree for dies.load().
    os.makedirs(str(build / 'meta'))
    with open(str(build / 'meta' / 'die_groups.json'), 'w') as f:
        json.dump([{'arch': 'artix7',
                    'devices': [{'device': 'xa7s15',
                                 'part': 'xa7s15-cpg236-1'}]}], f)
    (build / 'meta' / 'parts.txt').write_text(
        'xa7s15-cpg236-1 15 7 7 xa7s15\n')
    out = tmp_path / 'xcheck.md'
    base = ['xcheck_prjxray.py', '--prjxray-db', str(pxdb),
            '--out', str(out), '--build', str(build),
            '--tilegrid-only']
    monkeypatch.setenv('URAY_BUILD', str(build))
    # dies must re-read URAY_BUILD at import: drop a stale module.
    monkeypatch.delitem(sys.modules, 'dies', raising=False)
    try:
        sys.argv = base
        xc.main()
        first = out.read_bytes()
        assert b'## Site types' not in first
        sys.argv = base
        xc.main()
        assert out.read_bytes() == first
        # With the flag, the section appears (site types only, no
        # export directory -> the stderr note path, no crash).
        sys.argv = base + ['--site-types', str(tmp_path / 'none')]
        xc.main()
        assert b'## Site types' not in out.read_bytes()
    finally:
        sys.modules.pop('dies', None)


# ---------------------------------------------------------------------------
# 8. The bare-key convention: the real dump_sitetypes.tcl writes the
#    hierarchical <instance>/<pin> NAME of the site pins (build/meta/
#    sitetypes/xa7s15.txt: `sitepin BSCAN BSCAN_X0Y0 BSCAN_X0Y0/TDO`),
#    while the published prjxray-db schema keys site_pins per TYPE with
#    bare names (the 275-file verification corpus -- SCHEMA_DECISION.md).
#    The export strips each record's own instance prefix before
#    reducing; the fixtures below stand in for the real dump's form.


def _prefixed(text):
    """Rewrite the sitepin records' pin names to the hierarchical
    <instance>/<pin> form of the real dump."""
    out = []
    for line in text.splitlines():
        p = line.split('\t')
        if p and p[0] == 'sitepin':
            p[3] = p[2] + '/' + p[3]
        out.append('\t'.join(p))
    return '\n'.join(out) + '\n'


def test_strip_instance_prefixes(dump):
    r = stl.parse(dump('pref.txt', _prefixed(DUMP)))
    # The parse sees the hierarchical names verbatim ...
    assert r['sitepins'][('SLICEM', 'SLICE_X0Y0',
                          'SLICE_X0Y0/A')] == 'IN'
    # ... the strip is exact per record (9 sitepin records, all with
    # their own instance prefix) ...
    assert exp.strip_instance_prefixes(r) == (9, 0, 0)
    assert r['sitepins'][('SLICEM', 'SLICE_X0Y0', 'A')] == 'IN'
    # ... and the stripped keys merge across the instances of a type
    # into the same prototype as the bare dump, fills included.
    types, dis = stl.reduce_types(r)
    proto = types['SLICEM']
    assert proto['pins'] == {'A': 'IN', 'O': 'OUT', 'CLK': 'IN',
                             'WDATA': 'IN'}
    assert any('site pin WDATA filled from another instance' in d
               for d in dis)
    # The cross-instance direction assertion fires on the merged keys
    # (the legacy per-instance keys hid it: distinct dict entries).
    text = _prefixed(DUMP.replace(
        _t('sitepin', 'SLICEM', 'SLICE_X1Y0', 'O', 'OUT'),
        _t('sitepin', 'SLICEM', 'SLICE_X1Y0', 'O', 'IN')))
    r2 = stl.parse(dump('bad.txt', text))
    exp.strip_instance_prefixes(r2)
    with pytest.raises(stl.ConflictError, match='direction'):
        stl.reduce_types(r2)


def test_strip_instance_prefixes_mixed():
    # A pin that does not start with its OWN instance name is left
    # untouched (the strip never guesses); two records collapsing onto
    # one bare pin are a dump anomaly, counted not silently merged.
    r = stl.empty_records()
    r['sitepins'] = {
        ('T', 'S_X0Y0', 'S_X0Y0/A'): 'IN',    # own prefix -> stripped
        ('T', 'S_X0Y0', 'A'): 'IN',           # collapses onto the above
        ('T', 'S_X0Y0', 'S_X0Y0/B'): 'OUT',   # own prefix -> stripped
        ('T', 'S_X0Y0', 'BSCAN_X0Y0/GHOST'): 'IN',   # wrong prefix
    }
    assert exp.strip_instance_prefixes(r) == (2, 2, 1)
    assert ('T', 'S_X0Y0', 'A') in r['sitepins']
    assert ('T', 'S_X0Y0', 'B') in r['sitepins']
    assert ('T', 'S_X0Y0', 'BSCAN_X0Y0/GHOST') in r['sitepins']


def test_export_cli_prefixed_bare_keys(tmp_path, monkeypatch):
    # End to end over the real dump's name form: the exported
    # site_pins are bare-keyed per type, the report carries the strip
    # census, and the G3-2 census counts are unchanged by the strip.
    meta, outdir = _run_export(monkeypatch, tmp_path,
                               text=_prefixed(DUMP))
    sj = json.load(open(os.path.join(outdir, 'site_type_SLICEM.json')))
    assert sorted(sj['site_pins']) == ['A', 'CLK', 'O', 'WDATA']
    assert sj['site_pins']['WDATA'] == {'direction': 'IN'}
    report = open(meta / 'logs' / 'sitetypes_TestArch.md').read()
    assert '9 record(s) stripped' in report
    assert '0 already bare' in report
    assert '## Die xctest' in report


def test_export_g37_join_prefixed(tmp_path, monkeypatch):
    # The Stage 2 side keys the pins by the hierarchical NAME (its own
    # export convention, not an owned file): the join strips the
    # prefix before the lookup -- clean on agreement, bare-named
    # problems on disagreement.
    good = [{'name': 'X0Y0', 'prefix': 'SLICE', 'type': 'SLICEM',
             'site_pins': {
                 'SLICE_X0Y0/A': {'wire': 'W1', 'direction': 'IN'},
                 'SLICE_X0Y0/CLK': {'wire': 'W2', 'direction': 'IN'}}}]
    meta, _ = _run_export(monkeypatch, tmp_path, conn_sites=good)
    report = open(meta / 'logs' / 'sitetypes_TestArch.md').read()
    assert 'Every site pin referenced by the Stage 2' in report
    bad = [{'name': 'X0Y0', 'prefix': 'SLICE', 'type': 'SLICEM',
            'site_pins': {'SLICE_X0Y0/O': {'wire': 'W3',
                                           'direction': 'IN'}}}]
    meta, _ = _run_export(monkeypatch, tmp_path / 'b', conn_sites=bad)
    report = open(meta / 'logs' / 'sitetypes_TestArch.md').read()
    assert 'site pin O of site type SLICEM: direction IN != OUT' \
        in report


def test_xcheck_norm_site_pins():
    # The legacy per-instance keys collapse onto the bare convention;
    # a bare key is untouched (idempotent on published files); an
    # instance disagreement is a conflict, never a silent dedup.
    view, conf = xc.norm_site_pins({
        'BSCAN_X0Y0/CAPTURE': {'direction': 'OUT'},
        'BSCAN_X0Y2/CAPTURE': {'direction': 'OUT'},
        'TDO': {'direction': 'IN'},
    })
    assert view == {'CAPTURE': 'OUT', 'TDO': 'IN'}
    assert conf == []
    view, conf = xc.norm_site_pins({
        'SLICE_X0Y0/A': {'direction': 'IN'},
        'SLICE_X1Y0/A': {'direction': 'OUT'},
    })
    assert view == {'A': 'IN'}
    assert conf == [('A', 'IN', 'OUT')]
    # A bare pin that merely contains "_X" is no site prefix (the
    # pattern needs the _X<col>Y<row>/ structure -- the old DB's
    # TSTRINGEN_X stays).
    assert xc.norm_site_pins(
        {'TSTRINGEN_X': {'direction': 'IN'}})[0] == {'TSTRINGEN_X':
                                                     'IN'}


def test_xcheck_site_types_legacy_prefixed(tmp_path):
    # The gate against a legacy (prefixed) export of ours and a
    # published (bare) prjxray-db: the normalised comparison passes.
    pxdb = tmp_path / 'pxdb'
    ours = tmp_path / 'ours'
    _write_sitetypes(str(pxdb / 'spartan7'), 'site_type_BSCAN.json', {
        'type': 'BSCAN',
        'site_pins': {'CAPTURE': {'direction': 'OUT'},
                      'TDO': {'direction': 'IN'}},
        'site_pips': {},
    })
    os.makedirs(str(pxdb / 'spartan7' / 'xc7s15'))
    _write_sitetypes(str(ours), 'site_type_BSCAN.json', {
        'type': 'BSCAN',
        'site_pins': {
            'BSCAN_X0Y0/CAPTURE': {'direction': 'OUT'},
            'BSCAN_X0Y2/CAPTURE': {'direction': 'OUT'},
            'BSCAN_X0Y0/TDO': {'direction': 'IN'},
            'BSCAN_X0Y2/TDO': {'direction': 'IN'}},
        'site_pips': {},
    })
    out = xc.report_site_types(str(ours), str(pxdb),
                               [('spartan7', 'xc7s15', 'xa7s15',
                                 None)])
    text = '\n'.join(out)
    assert '| BSCAN | 2 | 0 / 0 | 0' in text
    assert 'All shared site types match' in text


def test_xcheck_site_types_pin_conflict(tmp_path):
    # The disagreement the legacy per-instance keys hid: two instances
    # of one type with different directions on the same bare pin is a
    # reported conflict (bad > 0), never a silent dedup.
    pxdb = tmp_path / 'pxdb'
    ours = tmp_path / 'ours'
    _write_sitetypes(str(pxdb / 'spartan7'), 'site_type_BSCAN.json', {
        'type': 'BSCAN',
        'site_pins': {'CAPTURE': {'direction': 'OUT'}},
        'site_pips': {},
    })
    os.makedirs(str(pxdb / 'spartan7' / 'xc7s15'))
    _write_sitetypes(str(ours), 'site_type_BSCAN.json', {
        'type': 'BSCAN',
        'site_pins': {
            'BSCAN_X0Y0/CAPTURE': {'direction': 'OUT'},
            'BSCAN_X0Y2/CAPTURE': {'direction': 'IN'}},
        'site_pips': {},
    })
    out = xc.report_site_types(str(ours), str(pxdb),
                               [('spartan7', 'xc7s15', 'xa7s15',
                                 None)])
    text = '\n'.join(out)
    assert 'ours: site pin CAPTURE instances disagree' in text
    assert 'All shared site types match' not in text


def test_xcheck_device_alias_maps_die(tmp_path, monkeypatch):
    # The vendor-prefix device name of the same silicon resolves to
    # our die through the registry alias (xc7s15 -> xa7s15, same arch
    # only): the tile grid summary names the die instead of "not a
    # WebPACK die" (the plan's cosmetic blocker, same root cause as
    # the package-pin mapping).
    build = tmp_path / 'build'
    pxdb = tmp_path / 'pxdb'
    os.makedirs(str(pxdb / 'spartan7' / 'xc7s15'))
    with open(str(pxdb / 'spartan7' / 'xc7s15' / 'tilegrid.json'), 'w') \
            as f:
        json.dump({}, f)
    os.makedirs(str(build / 'meta'))
    with open(str(build / 'meta' / 'die_groups.json'), 'w') as f:
        json.dump([{'arch': 'spartan7',
                    'devices': [{'device': 'xa7s15',
                                 'part': 'xa7s15cpga196-1I'}]}], f)
    (build / 'meta' / 'parts.txt').write_text(
        'xa7s15cpga196-1I spartan7 spartan7 xa7s15 cpga196 -1I '
        'Webpack\n')
    out = tmp_path / 'xcheck.md'
    monkeypatch.setenv('URAY_BUILD', str(build))
    monkeypatch.delitem(sys.modules, 'dies', raising=False)
    try:
        sys.argv = ['xcheck_prjxray.py', '--prjxray-db', str(pxdb),
                    '--out', str(out), '--build', str(build),
                    '--devices', 'xc7s15', '--tilegrid-only']
        xc.main()
        text = out.read_text()
        assert '| spartan7 | xc7s15 | xa7s15 |' in text
        assert 'not a WebPACK die' not in text
        # No tilegrid export of ours at <db>/xa7s15: said, not guessed.
        assert 'no tilegrid for our die' in text
    finally:
        sys.modules.pop('dies', None)