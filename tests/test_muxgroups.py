#!/usr/bin/env python3
# Copyright 2020-2026 F4PGA Authors
# SPDX-License-Identifier: Apache-2.0
"""Tests for the mux-group derivation (generic/python/muxgroups.py,
generic/python/export_muxgroups.py, check.py --muxgroups).

Vivado-free: synthetic segbits fixtures (the spec 1.1 FFMUXB1
six-input group verbatim), a synthetic site-pip topology, synthetic
design corpora and a synthetic check.py database tree.  The real
prjuray-db-ultrascaleplus checkout is exercised when present (the
test_dbquery.py::test_real_db_if_present pattern), skipped otherwise.
"""
import json
import os
import re
import sys

import numpy as np
import pytest

import check
import export_muxgroups as expmg
import muxgroups as mg

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REAL_DB = os.path.join(REPO_ROOT, 'database', 'prjuray-db-ultrascaleplus')

BIT_RE = re.compile(r'^\d\d_\d\d\d$')

# The spec 1.1 FFMUXB1 example, verbatim from the published
# database/prjuray-db-ultrascaleplus/segbits_clel_r.db (verified).
FFMUXB1 = [
    ('SLICE_X0Y0.FFMUXB1.SP.BYP.OUT1', ['15_007'], []),
    ('SLICE_X0Y0.FFMUXB1.SP.CY.OUT1', ['14_008'], []),
    ('SLICE_X0Y0.FFMUXB1.SP.D5.OUT1', ['13_011'], []),
    ('SLICE_X0Y0.FFMUXB1.SP.D6.OUT1', ['14_011'], []),
    ('SLICE_X0Y0.FFMUXB1.SP.F7F8.OUT1', ['14_009'], []),
    ('SLICE_X0Y0.FFMUXB1.SP.XORIN.OUT1', ['13_010'], []),
]

# A synthetic CLEL_R segbits file: the six-input FFMUXB1 group, a
# second SLICE instance of the same mux (site-invariant reduction), a
# "!"-bit input, an OUTMUX four-input group, a single-input SP feature
# (no mux), the two '&' conditional orderings plus a non-SP '&'
# feature (out of the mux accounting) and non-SP features.
CLEL_R_DB = '\n'.join([
    'CLEL_R.SLICE_X0Y0.FFMUXB1.SP.BYP.OUT1 15_007',
    'CLEL_R.SLICE_X0Y0.FFMUXB1.SP.CY.OUT1 14_008',
    'CLEL_R.SLICE_X0Y0.FFMUXB1.SP.D5.OUT1 13_011',
    'CLEL_R.SLICE_X0Y0.FFMUXB1.SP.D6.OUT1 14_011',
    'CLEL_R.SLICE_X0Y0.FFMUXB1.SP.F7F8.OUT1 14_009',
    'CLEL_R.SLICE_X0Y0.FFMUXB1.SP.XORIN.OUT1 13_010',
    'CLEL_R.SLICE_X1Y0.FFMUXB1.SP.BYP.OUT1 16_007',
    'CLEL_R.SLICE_X1Y0.FFMUXB1.SP.D5.OUT1 16_011',
    'CLEL_R.SLICE_X0Y0.FFMUXB2.SP.D5.OUT2 !04_000 13_008',
    'CLEL_R.SLICE_X0Y0.FFMUXB2.SP.BYP.OUT2 14_010',
    'CLEL_R.SLICE_X0Y0.OUTMUXA.SP.CY.OUT 13_000',
    'CLEL_R.SLICE_X0Y0.OUTMUXA.SP.D5.OUT 12_000',
    'CLEL_R.SLICE_X0Y0.OUTMUXA.SP.D6.OUT 14_000',
    'CLEL_R.SLICE_X0Y0.OUTMUXA.SP.XORIN.OUT 15_000',
    'CLEL_R.SLICE_X0Y0.INPUTMUX.SP.IN1.OUT 02_001',
    # Conditional SP features, both '&' orderings of the published DB.
    'CLEL_R.SLICE_X0Y0.OUTMUXA.SP.CY.OUT&SLICE_X0Y0.AFF.FFORLATCH=LATCH '
    '08_019',
    'CLEL_R.SLICE_X0Y0.AFF.FFORLATCH=LATCH&SLICE_X0Y0.FFMUXB1.SP.CY.'
    'OUT1 08_019',
    # A '&' feature without SP: no mux candidate, stays out.
    'CLEL_R.SLICE_X0Y0.AFF.SR_VCC=FALSE&SLICE_X0Y0.BFF.SR_ACTIVE=FALSE '
    '08_020',
    # Non-SP features: not mux candidates at all.
    'CLEL_R.A_OUT->A_OUT 09_000',
    'CLEL_R.SLICE_X0Y0.A5LUT.INIT[11] 08_013',
    'CLEL_R.SLICE_X0Y0.TYPE.SLICEM 10_001',
]) + '\n'

# A synthetic INT segbits file: the parked INT mux features
# (features.py PARK.<input>-><node>).
INT_DB = '\n'.join([
    'INT.PARK.BOUNCE_E_BLS_5_FTN->INT_NODE_IMUX_18_INT_OUT 45_053',
    'INT.PARK.NN2_E_END5->INT_NODE_IMUX_18_INT_OUT 45_053 47_053',
]) + '\n'

# A synthetic dump_sitetypes.tcl dump: the site-pip inventory of one
# SLICEM instance (the complete mux topology: INPUTMUX has IN0 and
# IN1, only IN1 the corpus exercised).
SITETYPES_DUMP = '\n'.join([
    'sitetype\tSLICEM\t-\t1',
    'sitetypeinst\tSLICEM\tSLICE_X0Y0',
    'sitepip\tSLICEM\tSLICE_X0Y0\tINPUTMUX\tIN1\tOUT',
    'sitepip\tSLICEM\tSLICE_X0Y0\tINPUTMUX\tIN0\tOUT',
    'sitepip\tSLICEM\tSLICE_X0Y0\tA6LUT\tA1\tO6',
    'sitepip\tSLICEM\tSLICE_X0Y0\tFDRE\tD\tQ',
]) + '\n'


@pytest.fixture
def dbdir(tmp_path):
    """Synthetic database directory: CLEL_R + INT segbits (and an opt
    file that must not be picked up as a tile type)."""
    root = tmp_path / 'db'
    root.mkdir()
    (root / 'segbits_clel_r.db').write_text(CLEL_R_DB)
    (root / 'segbits_int.db').write_text(INT_DB)
    (root / 'segbits_opt_clel_r.db').write_text(
        'CLEL_R.BITSTREAM.DONE_LOOP=ON 00_001\n')
    return str(root)


@pytest.fixture
def sitetypes_dump(tmp_path):
    path = tmp_path / 'sitetypes.txt'
    path.write_text(SITETYPES_DUMP)
    return str(path)


def _group(dbdir, tt, topology=None):
    doc, stats = mg.group_type(tt, mg.load_type(dbdir, tt), topology)
    return doc, stats


def test_tile_types_discovery(dbdir):
    assert mg.tile_types(dbdir) == ['CLEL_R', 'INT']
    assert mg.segbits_files(dbdir, 'CLEL_R') == [
        os.path.join(dbdir, 'segbits_clel_r.db')]
    # Region files collapse into the type.
    with open(os.path.join(dbdir, 'segbits_clel_r.1.db'), 'w') as f:
        f.write('CLEL_R.SLICE_X0Y0.OUTMUXA.SP.BY2.OUT 01_001\n')
    assert mg.tile_types(dbdir) == ['CLEL_R', 'INT']
    assert len(mg.segbits_files(dbdir, 'CLEL_R')) == 2
    assert mg.tile_types(str(dbdir) + '-nope') == []


def test_load_type_segbits(dbdir):
    recs = dict((f, (s, c))
                for f, s, c in mg.load_type(dbdir, 'CLEL_R'))
    # set / clear verbatim, "!" bits -> clear (check.py semantics).
    assert recs['SLICE_X0Y0.FFMUXB2.SP.D5.OUT2'] == (['13_008'],
                                                      ['04_000'])
    assert recs['SLICE_X0Y0.FFMUXB1.SP.BYP.OUT1'] == (['15_007'], [])
    # The "<TT>." prefix is stripped.
    assert all(not f.startswith('CLEL_R.') for f in recs)


def test_load_type_corrupt_prefix(tmp_path):
    root = tmp_path / 'db'
    root.mkdir()
    (root / 'segbits_tst.db').write_text('BROKEN.FEAT 01_001\n')
    with pytest.raises(ValueError):
        mg.load_type(str(root), 'TST')


def test_ffmuxb1_six_inputs(dbdir):
    doc, stats = _group(dbdir, 'CLEL_R')
    g = doc['muxes']['SLICE.FFMUXB1.OUT1']
    assert g['bel'] == 'FFMUXB1'
    assert g['output'] == 'OUT1'
    assert g['parked'] is False
    assert g['encoding'] == 'unknown'  # never assumed without a corpus
    assert g['exercised_inputs'] == 6
    assert g['topology_inputs'] == 6  # == exercised without inventory
    assert sorted(g['inputs']) == ['BYP', 'CY', 'D5', 'D6', 'F7F8',
                                   'XORIN']
    # The spec 1.1 bits, verbatim, from the canonical (first sorted)
    # instance SLICE_X0Y0 -- the X1Y0 instance contributes structure
    # only, its bits belong to that instance (and to instance_bits).
    byp = g['inputs']['BYP']
    assert byp['feature'] == 'SLICE_X0Y0.FFMUXB1.SP.BYP.OUT1'
    assert byp['set'] == ['15_007']
    assert byp['clear'] == []
    assert byp['instance_bits'] == {
        'SLICE_X0Y0': {'feature': 'SLICE_X0Y0.FFMUXB1.SP.BYP.OUT1',
                       'set': ['15_007'], 'clear': []},
        'SLICE_X1Y0': {'feature': 'SLICE_X1Y0.FFMUXB1.SP.BYP.OUT1',
                       'set': ['16_007'], 'clear': []},
    }
    assert g['inputs']['CY']['set'] == ['14_008']
    assert g['inputs']['D5']['set'] == ['13_011']
    assert g['inputs']['D6']['set'] == ['14_011']
    assert g['inputs']['F7F8']['set'] == ['14_009']
    assert g['inputs']['XORIN']['set'] == ['13_010']
    # The "!"-bit input keeps its clear list (single instance here).
    b2 = doc['muxes']['SLICE.FFMUXB2.OUT2']
    d5 = b2['inputs']['D5']
    assert d5['feature'] == 'SLICE_X0Y0.FFMUXB2.SP.D5.OUT2'
    assert d5['set'] == ['13_008']
    assert d5['clear'] == ['04_000']
    assert d5['instance_bits'] == {
        'SLICE_X0Y0': {'feature': 'SLICE_X0Y0.FFMUXB2.SP.D5.OUT2',
                       'set': ['13_008'], 'clear': ['04_000']}}
    # G3-5 accounting: every SP record is a group input, a folded
    # merge record, conditional or ungrouped (PARK and non-SP
    # features are not SP).  The two SLICE_X1Y0 FFMUXB1 records fold
    # into the canonical X0Y0 inputs (site-invariant reduction).
    assert stats['sp'] == 15
    assert stats['folded'] == 2
    assert stats['sp'] == sum(len(g['inputs'])
                              for g in doc['muxes'].values()
                              if not g['parked']) \
        + stats['ungrouped'] + stats['folded']
    assert doc['muxes']['SLICE.OUTMUXA.OUT']['exercised_inputs'] == 4


def test_conditional_features(dbdir):
    doc, stats = _group(dbdir, 'CLEL_R')
    # Both '&' orderings of an SP feature are reported, never grouped.
    assert doc['conditional_features'] == [
        'SLICE_X0Y0.AFF.FFORLATCH=LATCH&SLICE_X0Y0.FFMUXB1.SP.CY.OUT1',
        'SLICE_X0Y0.OUTMUXA.SP.CY.OUT&SLICE_X0Y0.AFF.FFORLATCH=LATCH',
    ]
    # The non-SP '&' feature is no mux candidate and stays out.
    assert not any('SR_VCC' in c for c in doc['conditional_features'])
    assert stats['conditional'] == 2
    # The plain CY input of the conditional'd muxes still groups.
    assert 'CY' in doc['muxes']['SLICE.FFMUXB1.OUT1']['inputs']
    assert 'CY' in doc['muxes']['SLICE.OUTMUXA.OUT']['inputs']


def test_parked_groups(dbdir):
    doc, stats = _group(dbdir, 'INT')
    key = 'PARK.INT_NODE_IMUX_18_INT_OUT'
    assert key in doc['muxes']
    g = doc['muxes'][key]
    assert g['bel'] == 'PARK'
    assert g['output'] == 'INT_NODE_IMUX_18_INT_OUT'
    assert g['parked'] is True
    assert sorted(g['inputs']) == ['BOUNCE_E_BLS_5_FTN', 'NN2_E_END5']
    assert g['inputs']['NN2_E_END5']['set'] == ['45_053', '47_053']
    assert stats['parked'] == 1
    assert stats['sp'] == 0  # PARK features are not SP features


def test_single_input_ungrouped(dbdir):
    doc, stats = _group(dbdir, 'CLEL_R')
    # One exercised input, no inventory evidence: not a mux.
    assert 'SLICE.INPUTMUX.OUT' not in doc['muxes']
    assert doc['ungrouped'] == ['SLICE_X0Y0.INPUTMUX.SP.IN1.OUT']
    assert stats['ungrouped'] == 1
    # Non-SP features appear nowhere.
    for lst in (doc['conditional_features'], doc['ungrouped']):
        assert not any('INIT' in x or 'TYPE.' in x or '->' in x
                       for x in lst)


def test_unparseable_sp_feature_ungrouped(tmp_path):
    # An SP feature whose name fits no mux grammar (4 tokens here) is
    # still accounted (G3-5) -- as ungrouped, never dropped silently.
    root = tmp_path / 'db'
    root.mkdir()
    (root / 'segbits_tst.db').write_text('\n'.join([
        'TST.WEIRD.SP.A.B 01_001',
        'TST.NORMAL_X0Y0.MUX.SP.A.O 01_002',
        'TST.NORMAL_X0Y0.MUX.SP.B.O 01_003',
    ]) + '\n')
    doc, stats = _group(str(root), 'TST')
    assert doc['ungrouped'] == ['WEIRD.SP.A.B']
    assert doc['muxes']['NORMAL.MUX.O']['exercised_inputs'] == 2
    assert stats['sp'] == 3
    assert stats['sp'] == sum(len(g['inputs'])
                              for g in doc['muxes'].values()) \
        + stats['ungrouped'] + stats['folded']


def test_topology_from_sitetypes(sitetypes_dump):
    topo = mg.topology_from_sitetypes([sitetypes_dump])
    assert topo == {('SLICE', 'INPUTMUX', 'OUT'): {'IN0', 'IN1'},
                    ('SLICE', 'A6LUT', 'O6'): {'A1'},
                    ('SLICE', 'FDRE', 'Q'): {'D'}}


def test_topology_promotes_single_input(dbdir, sitetypes_dump):
    topo = mg.topology_from_sitetypes([sitetypes_dump])
    doc, stats = _group(dbdir, 'CLEL_R', topo)
    g = doc['muxes']['SLICE.INPUTMUX.OUT']
    # The inventory's second input promotes the bucket to a mux.
    assert g['exercised_inputs'] == 1
    assert g['topology_inputs'] == 2
    assert stats['topology_gaps'] == [('SLICE.INPUTMUX.OUT', 1, 2,
                                       ['IN0'])]
    assert doc['ungrouped'] == []


def test_multi_site_tile(tmp_path):
    root = tmp_path / 'db'
    root.mkdir()
    (root / 'segbits_bram.db').write_text('\n'.join([
        'BRAM.RAMB18_X0Y0.MUXA.SP.A.O 05_001',
        'BRAM.RAMB18_X0Y0.MUXA.SP.B.O 05_002',
        'BRAM.RAMB18_X0Y1.MUXA.SP.A.O 05_101',
        'BRAM.RAMB18_X0Y1.MUXA.SP.B.O 05_102',
        'BRAM.RAMB36_X0Y0.MUXA.SP.A.O 05_201',
        'BRAM.RAMB36_X0Y0.MUXA.SP.B.O 05_202',
    ]) + '\n')
    doc, stats = _group(str(root), 'BRAM')
    # Different site prefixes are different groups; the two RAMB18
    # instances reduce to one group with the canonical X0Y0 bits, and
    # instance_bits carries BOTH instances' bits.
    assert sorted(doc['muxes']) == ['RAMB18.MUXA.O', 'RAMB36.MUXA.O']
    a = doc['muxes']['RAMB18.MUXA.O']['inputs']['A']
    assert a['feature'] == 'RAMB18_X0Y0.MUXA.SP.A.O'
    assert a['set'] == ['05_001']
    assert a['instance_bits'] == {
        'RAMB18_X0Y0': {'feature': 'RAMB18_X0Y0.MUXA.SP.A.O',
                        'set': ['05_001'], 'clear': []},
        'RAMB18_X0Y1': {'feature': 'RAMB18_X0Y1.MUXA.SP.A.O',
                        'set': ['05_101'], 'clear': []},
    }
    assert doc['muxes']['RAMB36.MUXA.O']['inputs']['B']['set'] == \
        ['05_202']
    assert stats['sp'] == 6


def test_merge_input_same_instance():
    # Two records of one input from the SAME site instance (a
    # multi-bit select) merge into the union; another instance's
    # record does not contribute canonical bits -- but instance_bits
    # carries every contributing instance.
    feat, s, c, inst = mg._merge_input([
        ('F2', ['01_002'], ['01_003'], 'TST_X0Y0'),
        ('F1', ['01_001'], [], 'TST_X0Y0'),
        ('F3', ['02_001'], [], 'TST_X1Y0'),
    ])
    assert (feat, s, c) == ('F1, F2', ['01_001', '01_002'], ['01_003'])
    assert inst == {
        'TST_X0Y0': {'feature': 'F1, F2', 'set': ['01_001', '01_002'],
                     'clear': ['01_003']},
        'TST_X1Y0': {'feature': 'F3', 'set': ['02_001'], 'clear': []},
    }


def test_feature_group():
    assert mg.feature_group(
        'SLICE_X0Y0.FFMUXB1.SP.BYP.OUT1') == (
        'sp', 'SLICE.FFMUXB1.OUT1', 'BYP', 'SLICE_X0Y0')
    # A site key without coordinates (the SiteKeys fallback).
    assert mg.feature_group('PS8.OPTINV.SP.CLK.CLKOUT') == (
        'sp', 'PS8.OPTINV.CLKOUT', 'CLK', 'PS8')
    # PARK features carry no site token: the instance dimension is
    # the tile alone ('').
    assert mg.feature_group('PARK.W->N') == ('park', 'PARK.N', 'W', '')
    assert mg.feature_group('OUTMUXB.SP.CY.OUT&X.FFORLATCH=LATCH') \
        is None
    assert mg.feature_group('A->B') is None
    assert mg.feature_group('SLICE_X0Y0.A5LUT.INIT[11]') is None


def test_validate_corpus_clean(dbdir):
    doc, _ = _group(dbdir, 'CLEL_R')
    designs = [
        ('d1', {'CLEL_R_X0Y0': {'SLICE_X0Y0.FFMUXB1.SP.D5.OUT1'},
                'CLEL_R_X1Y0': {'SLICE_X1Y0.FFMUXB1.SP.BYP.OUT1'}}),
        ('d2', {'CLEL_R_X2Y0': {'SLICE_X0Y0.FFMUXB1.SP.CY.OUT1',
                                'SLICE_X0Y0.OUTMUXA.SP.D5.OUT'}}),
    ]
    violations, stats = mg.validate({'CLEL_R': doc}, designs)
    assert violations == []
    g = doc['muxes']['SLICE.FFMUXB1.OUT1']
    assert g['encoding'] == 'one_hot'
    st = stats[('CLEL_R', 'SLICE.FFMUXB1.OUT1')]
    assert st['designs_active'] == 2 and st['max_coactive'] == 1
    # The never-exercised group keeps "unknown" (never assumed).
    assert doc['muxes']['SLICE.FFMUXB2.OUT2']['encoding'] == 'unknown'


def test_validate_corpus_violation(dbdir):
    doc, _ = _group(dbdir, 'CLEL_R')
    designs = [('bad', {'CLEL_R_X0Y0': {
        'SLICE_X0Y0.FFMUXB1.SP.D5.OUT1',
        'SLICE_X0Y0.FFMUXB1.SP.BYP.OUT1'}})]
    violations, stats = mg.validate({'CLEL_R': doc}, designs)
    assert len(violations) == 1
    v = violations[0]
    assert v['design'] == 'bad'
    assert v['tile'] == 'CLEL_R_X0Y0'
    assert v['site'] == 'SLICE_X0Y0'
    assert v['tile_type'] == 'CLEL_R'
    assert v['group'] == 'SLICE.FFMUXB1.OUT1'
    assert v['inputs'] == ['BYP', 'D5']
    assert v['bits'] == ['13_011', '15_007']
    assert v['features'] == ['SLICE_X0Y0.FFMUXB1.SP.BYP.OUT1',
                             'SLICE_X0Y0.FFMUXB1.SP.D5.OUT1']
    # One consistent co-active pattern -> encoded (G3-6 wording).
    assert doc['muxes']['SLICE.FFMUXB1.OUT1']['encoding'] == 'encoded'


# The reviewer's real-data reproduction of the blocker: an HPIO_L tile
# holds 26 IOB sites; two INDEPENDENT IOBs selecting their own inputs
# is perfectly legal.  Real feature names from segbits_hpio_l.db
# (IOB_X0Y0's IN1, IOB_X0Y8's IN2 -- the published DB's only IN2).
HPIO_DB = '\n'.join([
    'HPIO_L.IOB_X0Y0.INPUTMUX.SP.IN1.OUT 02_153',
    'HPIO_L.IOB_X0Y8.INPUTMUX.SP.IN2.OUT 02_555 03_648',
]) + '\n'


@pytest.fixture
def hpio_dir(tmp_path):
    root = tmp_path / 'db'
    root.mkdir()
    (root / 'segbits_hpio_l.db').write_text(HPIO_DB)
    return str(root)


def test_validate_same_tile_different_sites_clean(hpio_dir):
    # BLOCKER regression: co-activity buckets by (tile, site INSTANCE)
    # -- two IOBs of one tile selecting their own inputs is clean,
    # and the derived encoding must not be corrupted by the
    # cross-site "co-activity".
    doc, _ = _group(hpio_dir, 'HPIO_L')
    designs = [
        ('d1', {'HPIO_L_X5Y10': {
            'IOB_X0Y0.INPUTMUX.SP.IN1.OUT',
            'IOB_X0Y8.INPUTMUX.SP.IN2.OUT'}}),
        ('d2', {'HPIO_L_X5Y10': {'IOB_X0Y1.INPUTMUX.SP.IN1.OUT'},
                'HPIO_L_X5Y11': {'IOB_X0Y2.INPUTMUX.SP.IN1.OUT'}}),
    ]
    violations, stats = mg.validate({'HPIO_L': doc}, designs)
    assert violations == []
    g = doc['muxes']['IOB.INPUTMUX.OUT']
    assert g['encoding'] == 'one_hot'
    assert stats[('HPIO_L', 'IOB.INPUTMUX.OUT')]['max_coactive'] == 1


def test_validate_same_site_two_inputs_violates(hpio_dir):
    doc, _ = _group(hpio_dir, 'HPIO_L')
    designs = [('bad', {'HPIO_L_X5Y10': {
        'IOB_X0Y0.INPUTMUX.SP.IN1.OUT',
        'IOB_X0Y0.INPUTMUX.SP.IN2.OUT'}})]
    violations, _ = mg.validate({'HPIO_L': doc}, designs)
    assert len(violations) == 1
    v = violations[0]
    assert v['tile'] == 'HPIO_L_X5Y10'
    assert v['site'] == 'IOB_X0Y0'
    assert v['inputs'] == ['IN1', 'IN2']
    # The bits resolve for the violating instance: IN1's own bits from
    # IOB_X0Y0; IN2 has no IOB_X0Y0 record, so the canonical fallback.
    assert v['bits'] == ['02_153', '02_555', '03_648']


def test_validate_corpus_mixed(dbdir):
    doc, _ = _group(dbdir, 'CLEL_R')
    designs = [
        ('d1', {'CLEL_R_X0Y0': {'SLICE_X0Y0.FFMUXB1.SP.D5.OUT1',
                                'SLICE_X0Y0.FFMUXB1.SP.BYP.OUT1'}}),
        ('d2', {'CLEL_R_X0Y0': {'SLICE_X0Y0.FFMUXB1.SP.CY.OUT1',
                                'SLICE_X0Y0.FFMUXB1.SP.D6.OUT1'}}),
    ]
    violations, stats = mg.validate({'CLEL_R': doc}, designs)
    assert len(violations) == 2
    # Two different co-active patterns -> mixed.
    assert doc['muxes']['SLICE.FFMUXB1.OUT1']['encoding'] == 'mixed'


def test_validate_parked_and_unknown_tiles(dbdir):
    doc, _ = _group(dbdir, 'INT')
    key = 'PARK.INT_NODE_IMUX_18_INT_OUT'
    # Zero active inputs is the legal parked default -- and no corpus
    # evidence leaves the encoding unknown.
    violations, stats = mg.validate({'INT': doc},
                                    [('d1', {'INT_X0Y0': set()})])
    assert violations == []
    assert doc['muxes'][key]['encoding'] == 'unknown'
    # Two parked inputs of one node in one tile violate.
    violations, _ = mg.validate({'INT': doc}, [('bad', {'INT_X0Y0': {
        'PARK.BOUNCE_E_BLS_5_FTN->INT_NODE_IMUX_18_INT_OUT',
        'PARK.NN2_E_END5->INT_NODE_IMUX_18_INT_OUT'}})])
    assert len(violations) == 1
    assert violations[0]['group'] == key
    # A tile type without groups is skipped, unknown features ignored.
    violations, _ = mg.validate({'INT': doc}, [('d', {
        'NOPE_X0Y0': {'PARK.BOUNCE_E_BLS_5_FTN'
                      '->INT_NODE_IMUX_18_INT_OUT'},
        'INT_X1Y1': {'A->B', 'SLICE_X0Y0.A5LUT.INIT[1]'}})])
    assert violations == []


def test_json_schema_contract(dbdir, tmp_path):
    doc, _ = _group(dbdir, 'CLEL_R')
    path = os.path.join(str(tmp_path), 'muxgroup_CLEL_R.json')
    mg.write_json(path, doc)
    with open(path) as f:
        r = json.load(f)
    assert set(r) == {'tile_type', 'muxes', 'conditional_features',
                      'ungrouped'}
    assert r['tile_type'] == 'CLEL_R'
    for key, g in r['muxes'].items():
        assert set(g) == {'bel', 'output', 'encoding', 'inputs',
                          'exercised_inputs', 'topology_inputs',
                          'parked'}
        assert g['encoding'] in mg.ENCODINGS
        assert isinstance(g['parked'], bool)
        assert isinstance(g['exercised_inputs'], int)
        assert isinstance(g['topology_inputs'], int)
        assert g['exercised_inputs'] == len(g['inputs'])
        for inp, info in g['inputs'].items():
            if g['parked']:
                # No site dimension to map: no instance_bits.
                assert set(info) == {'feature', 'set', 'clear'}
            else:
                # The additive per-instance map (3A convention:
                # consumers ignore unknown fields).
                assert set(info) == {'feature', 'set', 'clear',
                                     'instance_bits'}
                assert info['instance_bits'], key
                for site, sub in info['instance_bits'].items():
                    assert set(sub) == {'feature', 'set', 'clear'}
                    assert mg.XY_RE.search(site) or site == ''
                    for lst in (sub['set'], sub['clear']):
                        assert all(BIT_RE.match(b) for b in lst)
                    # The canonical record IS one instance's record
                    # (the first by site key).
                    first = sorted(info['instance_bits'])[0]
                    assert info['instance_bits'][first]['feature'] \
                        == info['feature']
            assert isinstance(info['feature'], str)
            for lst in (info['set'], info['clear']):
                assert isinstance(lst, list)
                assert all(BIT_RE.match(b) for b in lst)
    assert all(BIT_RE.match(b)
               for g in r['muxes'].values()
               for i in g['inputs'].values()
               for b in i['set'] + i['clear'])


def test_instance_bits_multi_site(hpio_dir):
    """MAJOR regression pin: the canonical per-input reduction MIXES
    site instances within one group (IN1's bits from IOB_X0Y0, IN2's
    from IOB_X0Y8 in the published HPIO_L data) -- the additive
    instance_bits map must carry every contributing instance's own
    bits, so the mixing is visible and per-instance resolvable."""
    doc, _ = _group(hpio_dir, 'HPIO_L')
    g = doc['muxes']['IOB.INPUTMUX.OUT']
    in1 = g['inputs']['IN1']
    in2 = g['inputs']['IN2']
    assert in1['feature'] == 'IOB_X0Y0.INPUTMUX.SP.IN1.OUT'
    assert in1['instance_bits'] == {
        'IOB_X0Y0': {'feature': 'IOB_X0Y0.INPUTMUX.SP.IN1.OUT',
                     'set': ['02_153'], 'clear': []}}
    # IN2's only record is IOB_X0Y8's -- a DIFFERENT instance than
    # IN1's canonical one (the mixing the review flagged).
    assert in2['feature'] == 'IOB_X0Y8.INPUTMUX.SP.IN2.OUT'
    assert in2['instance_bits'] == {
        'IOB_X0Y8': {'feature': 'IOB_X0Y8.INPUTMUX.SP.IN2.OUT',
                     'set': ['02_555', '03_648'], 'clear': []}}
    assert in1['instance_bits'].keys().isdisjoint(
        in2['instance_bits'].keys())


def test_key_matches_group_fields(dbdir):
    doc, _ = _group(dbdir, 'CLEL_R')
    for key, g in doc['muxes'].items():
        if g['parked']:
            assert key == f"PARK.{g['output']}"
        else:
            site, bel, output = key.split('.', 2)
            assert (bel, output) == (g['bel'], g['output'])
            assert not mg.XY_RE.search(site)


def test_load_index(dbdir, tmp_path):
    out = tmp_path / 'out'
    out.mkdir()
    for tt in ('CLEL_R', 'INT'):
        doc, _ = _group(dbdir, tt)
        mg.write_json(str(out / f'muxgroup_{tt}.json'), doc)
    (out / 'unrelated.json').write_text('{}')
    index = mg.load_index(str(out))
    assert sorted(index) == ['CLEL_R', 'INT']
    assert 'SLICE.FFMUXB1.OUT1' in index['CLEL_R']
    assert 'PARK.INT_NODE_IMUX_18_INT_OUT' in index['INT']


def test_check_fasm_clean_and_violation(dbdir):
    doc, _ = _group(dbdir, 'CLEL_R')
    idoc, _ = _group(dbdir, 'INT')
    index = {'CLEL_R': doc['muxes'], 'INT': idoc['muxes']}
    one = 'CLEL_R_X0Y0.SLICE_X0Y0.FFMUXB1.SP.D5.OUT1'
    # One input: clean.
    assert mg.check_fasm([one], index) == []
    # Two inputs of one group in one SITE INSTANCE: the violation,
    # with the exact group / inputs / bits and the instance.
    two = 'CLEL_R_X0Y0.SLICE_X0Y0.FFMUXB1.SP.BYP.OUT1'
    v = mg.check_fasm([one, two], index)
    assert len(v) == 1
    assert 'CLEL_R_X0Y0 SLICE_X0Y0' in v[0]
    assert 'SLICE.FFMUXB1.OUT1' in v[0]
    assert 'BYP' in v[0] and 'D5' in v[0]
    assert '13_011' in v[0] and '15_007' in v[0]
    # The same inputs in two different tiles are two clean instances.
    assert mg.check_fasm(
        [one, 'CLEL_R_X1Y0.SLICE_X0Y0.FFMUXB1.SP.BYP.OUT1'],
        index) == []
    # Conditional, unknown and non-SP features are ignored.
    assert mg.check_fasm([
        'CLEL_R_X0Y0.SLICE_X0Y0.OUTMUXA.SP.CY.OUT&X.AFF.F=Y',
        'CLEL_R_X0Y0.SLICE_X0Y0.A5LUT.INIT[11]',
        'CLEL_R_X0Y0.A_OUT->A_OUT',
    ], index) == []
    # Parked: one input clean, two violate (PARK features carry no
    # site token -- they bucket per tile).
    p1 = 'INT_X0Y0.PARK.BOUNCE_E_BLS_5_FTN->INT_NODE_IMUX_18_INT_OUT'
    p2 = 'INT_X0Y0.PARK.NN2_E_END5->INT_NODE_IMUX_18_INT_OUT'
    assert mg.check_fasm([p1], index) == []
    assert len(mg.check_fasm([p1, p2], index)) == 1


def test_check_fasm_same_tile_different_sites_clean(hpio_dir):
    """BLOCKER regression with the reviewer's real feature names: two
    independent IOBs of one HPIO_L tile (26 IOB sites per tile) each
    selecting their own input is CLEAN -- the old (tile, group key)
    bucketing reported it as "inputs IN1, IN2 selected at once"."""
    doc, _ = _group(hpio_dir, 'HPIO_L')
    index = {'HPIO_L': doc['muxes']}
    in1 = 'HPIO_L_X5Y10.IOB_X0Y0.INPUTMUX.SP.IN1.OUT'
    in2 = 'HPIO_L_X5Y10.IOB_X0Y1.INPUTMUX.SP.IN2.OUT'
    assert mg.check_fasm([in1, in2], index) == []
    # The same two inputs of ONE instance violate, with the instance
    # and per-instance bits in the report.
    same = 'HPIO_L_X5Y10.IOB_X0Y0.INPUTMUX.SP.IN2.OUT'
    v = mg.check_fasm([in1, same], index)
    assert len(v) == 1
    assert 'HPIO_L_X5Y10 IOB_X0Y0' in v[0]
    assert 'IN1' in v[0] and 'IN2' in v[0]
    # IN2 at IOB_X0Y0 has no own record -> canonical fallback bits.
    assert '02_153' in v[0] and '02_555' in v[0]


def _run_main(argv, monkeypatch):
    monkeypatch.setattr(sys, 'argv', ['check.py'] + argv)
    return check.main()


@pytest.fixture
def check_tree(tmp_path, monkeypatch):
    """A synthetic check.py tree: one die, one CLEL_L tile whose
    region covers 20 frames, a two-feature FFMUXB1 segbits pair and a
    design whose bits set BOTH input bits (a mux violation once the
    features decode)."""
    import bitstream
    import dies as dieslib
    from conftest import build_bit_file

    build = tmp_path / 'build'
    meta = build / 'meta'
    (meta / 'tiles').mkdir(parents=True)
    (meta / 'base' / 'testdie').mkdir(parents=True)
    (meta / 'die_groups.json').write_text(json.dumps([{
        'arch': 'kintexuplus',
        'devices': [{'device': 'testdie',
                     'part': 'xcku3p-sfvc784-1-e'}]}]))
    (meta / 'parts.txt').write_text('')
    (meta / 'tiles' / 'testdie.tsv').write_text(
        'tile CLEL_L_X0Y0 CLEL_L 10 20 CR0 -\n')
    base = meta / 'base' / 'testdie' / 'baseline_crc.bit'
    build_bit_file(str(base), nframes=20)
    _idcode, _frames, order = bitstream.frames_explicit(
        str(base), 'UltraScalePlus')
    dbdir = build / 'db' / 'UltraScalePlus'
    (dbdir / 'testdie').mkdir(parents=True)
    tg = {'CLEL_L_X0Y0': {'type': 'CLEL_L', 'gx': 10, 'gy': 20,
                          'bits': [{'base': f'{order[0]:08X}',
                                    'block': 0, 'col': 100,
                                    'frames': 20, 'half': 0, 'row': 0,
                                    'offset': 0, 'nbits': 20 * 48}]}}
    (dbdir / 'testdie' / 'tilegrid.json').write_text(json.dumps(tg))
    (dbdir / 'segbits_clel_l.db').write_text(
        'CLEL_L.SLICE_X0Y0.FFMUXB1.SP.BYP.OUT1 13_011\n'
        'CLEL_L.SLICE_X0Y0.FFMUXB1.SP.D5.OUT1 14_011\n')
    designs = tmp_path / 'designs'
    (designs / 's1').mkdir(parents=True)
    np.savez(str(designs / 's1' / 'bits.npz'),
             far=np.array([order[13], order[14]], dtype=np.uint32),
             word=np.array([0, 0], dtype=np.uint32),
             bit=np.array([11, 11], dtype=np.uint32))
    muxdir = tmp_path / 'muxg'
    muxdir.mkdir()
    doc, _stats = mg.group_type('CLEL_L',
                                mg.load_type(str(dbdir), 'CLEL_L'))
    mg.write_json(str(muxdir / 'muxgroup_CLEL_L.json'), doc)
    monkeypatch.setattr(dieslib, 'META', str(meta))
    monkeypatch.setattr(dieslib, 'DB', str(build / 'db'))
    return dict(dbdir=str(dbdir), designs=str(designs),
                muxdir=str(muxdir))


def test_check_py_default_output_unchanged(check_tree, monkeypatch,
                                           capsys):
    """Without --muxgroups the mux machinery never runs: load_index is
    booby-trapped and the check passes as before (the design's bits
    are fully documented), so the default path is untouched."""
    def boom(*a, **k):
        raise AssertionError('the default path must not load muxgroups')

    monkeypatch.setattr(mg, 'load_index', boom)
    rc = _run_main(['--die', 'testdie', '--designs',
                    check_tree['designs']], monkeypatch)
    out = capsys.readouterr().out
    assert rc == 0
    assert 'mux' not in out
    assert 'undocumented 0' in out


def test_check_py_muxgroups_violation(check_tree, monkeypatch, capsys):
    rc = _run_main(['--die', 'testdie', '--designs',
                    check_tree['designs'], '--muxgroups',
                    check_tree['muxdir']], monkeypatch)
    out = capsys.readouterr().out
    # The design sets both input bits: both features decode and the
    # mux group sees two simultaneously selected inputs.
    assert rc == 1
    assert '== mux group violations' in out
    assert 's1: 1' in out
    # The violation names the tile AND the site instance.
    assert 'CLEL_L_X0Y0 SLICE_X0Y0' in out
    assert 'SLICE.FFMUXB1.OUT1' in out
    assert 'BYP' in out and 'D5' in out
    assert '13_011' in out and '14_011' in out
    assert 'mux violations total 1' in out


def test_export_cli(tmp_path, monkeypatch, capsys):
    root = tmp_path / 'db'
    root.mkdir()
    (root / 'segbits_tst.db').write_text(CLEL_R_DB.replace(
        'CLEL_R.', 'TST.'))
    out = tmp_path / 'out'
    report = tmp_path / 'logs' / 'r.md'
    argv = ['export_muxgroups.py', '--arch', 'TSTARCH',
            '--db-dir', str(root), '--out', str(out),
            '--report', str(report)]
    monkeypatch.setattr(sys, 'argv', argv)
    expmg.main()
    doc = json.load(open(str(out / 'muxgroup_TST.json')))
    assert 'SLICE.FFMUXB1.OUT1' in doc['muxes']
    text = report.read_text()
    # The graceful degradation notes (no topology, no corpus).
    assert 'mux topology: **unavailable**' in text
    assert 'corpus validation: **not run** -- no --corpus given' in text
    assert '## Corpus validation (G3-6)' in text
    # Rerun: the digest cache rewrites nothing.
    monkeypatch.setattr(sys, 'argv', argv)
    expmg.main()
    assert 'files written: 0 of 1 (cached: 1)' in report.read_text()


def test_export_cli_corpus_needs_die(tmp_path, monkeypatch):
    root = tmp_path / 'db'
    root.mkdir()
    (root / 'segbits_tst.db').write_text(CLEL_R_DB.replace(
        'CLEL_R.', 'TST.'))
    monkeypatch.setattr(sys, 'argv', [
        'export_muxgroups.py', '--arch', 'TSTARCH',
        '--db-dir', str(root), '--out', str(tmp_path / 'out'),
        '--corpus', str(tmp_path / 'designs')])
    with pytest.raises(SystemExit):
        expmg.main()


def test_load_corpus_degrades(tmp_path, monkeypatch, capsys):
    """The graceful-degradation branches of load_corpus: no --corpus,
    a die outside the registry, an empty corpus root -- and an
    UNEXPECTED error, which degrades too but says so (traceback on
    stderr), so a registry/SiteKeys regression never reads as "no
    designs"."""
    import designdata as DD
    import dies as dieslib

    class FakeDie:
        tiles_tsv = str(tmp_path / 'testdie.tsv')
        arch = 'UltraScalePlus'

    (tmp_path / 'testdie.tsv').write_text(
        'tile CLEL_R_X0Y0 CLEL_R 10 20 CR0 SLICE_X0Y0:SLICEM\n')
    # No --corpus: silent skip (the report says "no --corpus given").
    assert expmg.load_corpus(None, 'testdie') == ([], None)
    # Die not in the registry.
    monkeypatch.setattr(dieslib, 'load', lambda: {})
    designs, note = expmg.load_corpus(str(tmp_path), 'nodie')
    assert designs == []
    assert 'not in' in note and 'die registry' in note
    # Registry has the die, the corpus root has no designs.
    monkeypatch.setattr(dieslib, 'load',
                        lambda: {'testdie': FakeDie()})
    designs, note = expmg.load_corpus(str(tmp_path / 'empty'),
                                      'testdie')
    assert designs == []
    assert 'no designs with feature dumps' in note
    # An unexpected error type: degraded, but flagged as unexpected
    # with its text in the note and a traceback on stderr.
    def boom(_root):
        raise RuntimeError('boom')

    monkeypatch.setattr(DD, 'design_dirs', boom)
    designs, note = expmg.load_corpus(str(tmp_path), 'testdie')
    assert designs == []
    assert 'unexpected error' in note and 'RuntimeError: boom' in note
    assert 'Traceback' in capsys.readouterr().err


def _write_design(root, name, features):
    """A design directory as run_designs.py leaves it (the fields the
    corpus path reads: bits.npz for design_dirs, the dump_features-
    format design.features.gz for load_features)."""
    import gzip
    d = root / name
    d.mkdir(parents=True)
    np.savez(str(d / 'bits.npz'), far=np.zeros(0, dtype=np.uint32))
    with gzip.open(str(d / 'design.features.gz'), 'wt') as f:
        f.write('site SLICE_X0Y0 SLICEM CLEL_R_X0Y0\n')
        for feat in features:
            site, bel, _sp, frm, to = feat.split('.')
            f.write(f'sp {site} {bel} {frm} {to}\n')
    return str(d)


def test_export_cli_corpus_violation(tmp_path, monkeypatch, capsys):
    """The --corpus CLI path end-to-end: a synthetic design whose two
    FFMUXB1 input features sit in one site instance is a violation --
    the report shows it, the sidecar carries the full list, the group's
    encoding derives from the corpus (one consistent co-active
    pattern -> encoded)."""
    import dies as dieslib
    root = tmp_path / 'db'
    root.mkdir()
    (root / 'segbits_clel_r.db').write_text('\n'.join([
        'CLEL_R.SLICE_X0Y0.FFMUXB1.SP.BYP.OUT1 15_007',
        'CLEL_R.SLICE_X0Y0.FFMUXB1.SP.D5.OUT1 13_011',
    ]) + '\n')

    class FakeDie:
        tiles_tsv = str(tmp_path / 'testdie.tsv')
        arch = 'UltraScalePlus'

    (tmp_path / 'testdie.tsv').write_text(
        'tile CLEL_R_X0Y0 CLEL_R 10 20 CR0 SLICE_X0Y0:SLICEM\n')
    monkeypatch.setattr(dieslib, 'load',
                        lambda: {'testdie': FakeDie()})
    monkeypatch.setenv('URAY_FEATURE_CACHE', '0')
    corpus = tmp_path / 'designs'
    _write_design(corpus, 's1', [
        'SLICE_X0Y0.FFMUXB1.SP.BYP.OUT1',
        'SLICE_X0Y0.FFMUXB1.SP.D5.OUT1'])   # the violation
    _write_design(corpus, 's2', [
        'SLICE_X0Y0.FFMUXB1.SP.BYP.OUT1'])  # clean
    out = tmp_path / 'out'
    report = tmp_path / 'logs' / 'r.md'
    monkeypatch.setattr(sys, 'argv', [
        'export_muxgroups.py', '--arch', 'UltraScalePlus',
        '--db-dir', str(root), '--out', str(out),
        '--report', str(report), '--dies', 'testdie',
        '--corpus', str(corpus)])
    expmg.main()
    doc = json.load(open(str(out / 'muxgroup_CLEL_R.json')))
    g = doc['muxes']['SLICE.FFMUXB1.OUT1']
    assert g['encoding'] == 'encoded'
    text = report.read_text()
    assert 'corpus validation: 2 design(s)' in text
    assert '1 mutual-exclusion violation(s)' in text
    assert 'Showing 1 of 1' in text
    vpath = os.path.splitext(str(report))[0] + '.violations.txt'
    assert os.path.exists(vpath)
    lines = open(vpath).read().strip().split('\n')
    assert len(lines) == 1
    assert lines[0].startswith('s1 CLEL_R_X0Y0 SLICE_X0Y0')
    assert 'SLICE_X0Y0' in lines[0]
    assert 'BYP' in lines[0] and 'D5' in lines[0]
    assert '13_011' in lines[0] and '15_007' in lines[0]
    assert '1 mux violations' in capsys.readouterr().err


@pytest.mark.skipif(not os.path.isdir(REAL_DB),
                    reason='prjuray-db-ultrascaleplus checkout not '
                           'present')
def test_real_db_clel_r():
    """Grouping over the REAL local xcku3p checkout (read-only): the
    spec 1.1 FFMUXB1 group verbatim, sane counts (the spec appendix:
    122 SP-feature lines in segbits_clel_r.db, mux BELs FFMUX{A1..H2}
    and OUTMUX{A..H})."""
    recs = mg.load_type(REAL_DB, 'CLEL_R')
    doc, stats = mg.group_type('CLEL_R', recs)
    g = doc['muxes']['SLICE.FFMUXB1.OUT1']
    assert g['exercised_inputs'] == 6
    expect = {'BYP': ['15_007'], 'CY': ['14_008'], 'D5': ['13_011'],
              'D6': ['14_011'], 'F7F8': ['14_009'],
              'XORIN': ['13_010']}
    assert sorted(g['inputs']) == sorted(expect)
    for inp, bits in expect.items():
        info = g['inputs'][inp]
        assert info['set'] == bits
        assert info['clear'] == []
        assert info['feature'].startswith('SLICE_X0Y0.FFMUXB1.SP.')
    # Counts are sane: the 122 ".SP." lines of the file split into
    # grouped inputs, folded merge records, ungrouped and the '&'
    # conditionals (the spec appendix census), and every SP record is
    # accounted (G3-5).
    n_sp_lines = sum(1 for f, _s, _c in recs if '.SP.' in f)
    assert n_sp_lines == 122
    assert stats['sp'] + stats['conditional'] == n_sp_lines
    assert stats['sp'] == sum(len(gg['inputs'])
                              for gg in doc['muxes'].values()) \
        + stats['ungrouped'] + stats['folded']
    bels = {gg['bel'] for gg in doc['muxes'].values()}
    assert len(doc['muxes']) == 24  # FFMUX A1..H2 (16) + OUTMUX A..H
    for i in 'ABCDEFGH':
        assert f'FFMUX{i}1' in bels and f'OUTMUX{i}' in bels
    assert all(gg['exercised_inputs'] >= 2
               for gg in doc['muxes'].values())
    assert all(gg['encoding'] == 'unknown'
               for gg in doc['muxes'].values())  # no corpus here


@pytest.mark.skipif(not os.path.isdir(REAL_DB),
                    reason='prjuray-db-ultrascaleplus checkout not '
                           'present')
def test_real_db_bram_single_inputs():
    """The BRAM tile's SP features are single-input OPTINV selects:
    no mux group, all four listed as ungrouped (the spec 1.5
    "SP of non-mux BELs" case on real data)."""
    recs = mg.load_type(REAL_DB, 'BRAM')
    doc, stats = mg.group_type('BRAM', recs)
    assert doc['muxes'] == {}
    assert len(doc['ungrouped']) == 4
    assert stats['sp'] == 4


@pytest.mark.skipif(not os.path.isdir(REAL_DB),
                    reason='prjuray-db-ultrascaleplus checkout not '
                           'present')
def test_real_db_hpio_multisite_iob():
    """The multi-site IOB tile that the blocker lived in: an HPIO_L
    tile holds 26 IOB sites, so IOB.INPUTMUX.OUT is one group whose
    inputs come from MANY site instances.  Two independent IOBs each
    selecting their own input must be CLEAN (co-activity buckets by
    the raw site token), and the canonical per-input bits must not be
    mistaken for a single instance's (instance_bits carries each)."""
    recs = mg.load_type(REAL_DB, 'HPIO_L')
    doc, stats = mg.group_type('HPIO_L', recs)
    g = doc['muxes']['IOB.INPUTMUX.OUT']
    assert sorted(g['inputs']) == ['IN1', 'IN2']
    # The canonical-instance MIXING the review flagged, pinned: IN1's
    # bits come from IOB_X0Y0 (one record per each of the 26 IOB
    # sites), IN2's from IOB_X0Y8 (its only record) -- instance_bits
    # carries every contributing instance.
    assert len(g['inputs']['IN1']['instance_bits']) == 26
    assert g['inputs']['IN1']['instance_bits']['IOB_X0Y0']['set'] \
        == ['02_153']
    assert g['inputs']['IN2']['instance_bits']['IOB_X0Y8']['set'] \
        == ['02_555', '03_648']
    assert stats['folded'] >= 2  # the 26 IOBs fold into 2 inputs
    # Two independent IOBs of one tile, each on its own input: CLEAN
    # (the reviewer's reproduction, real feature names).
    designs = [('d', {'HPIO_L_X5Y10': {
        'IOB_X0Y0.INPUTMUX.SP.IN1.OUT',
        'IOB_X0Y1.INPUTMUX.SP.IN2.OUT'}})]
    violations, _ = mg.validate({'HPIO_L': doc}, designs)
    assert violations == []
    # The same TWO inputs in ONE instance violate (instance-dimension).
    designs = [('bad', {'HPIO_L_X5Y10': {
        'IOB_X0Y0.INPUTMUX.SP.IN1.OUT',
        'IOB_X0Y0.INPUTMUX.SP.IN2.OUT'}})]
    violations, _ = mg.validate({'HPIO_L': doc}, designs)
    assert len(violations) == 1
    assert violations[0]['site'] == 'IOB_X0Y0'
    assert violations[0]['inputs'] == ['IN1', 'IN2']