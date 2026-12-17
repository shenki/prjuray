#!/usr/bin/env python3
# Copyright 2020-2026 F4PGA Authors
# SPDX-License-Identifier: Apache-2.0
"""Tests for the FASM naming layer (generic/python/fasmnames.py).

Vivado-free: synthetic dirty names for the escape bijection and the
parser/emitter round-trips; the real prjuray-db-ultrascaleplus checkout
is exercised when present (the REAL_DB skip-if-absent pattern of
test_muxgroups.py) for the full-DB gates of spec 6-V3: escape
injectivity over every published feature name, 100% raw-dialect parse,
and the tile/site resolution against the real xcku3p tilegrid.  The
clean-subset chipsalliance/fasm compatibility gate skips without the
fasm submodule (not checked out by default, spec 1.4).
"""
import glob
import os
import re

import pytest

import fasmnames as fn
import check

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REAL_DB = os.path.join(REPO_ROOT, 'database', 'prjuray-db-ultrascaleplus')

# One name per dirty class of the measured split (spec 3.3), verbatim
# in shape from the published DB, plus the boundary cases of the
# parser's single value split (bracketed address + pure FASM value).
DIRTY = [
    # '=' inside names (61,549 lines): enumerated BEL configuration
    'CLEL_R_X17Y100.SLICE_X0Y0.BFF.FFORLATCH=LATCH',
    'HPIO_L_X0Y120.IOB_X0Y0.IBUFCTRL.IO_TYPE=INPUT',
    'X.SLICE_X0Y0.BANK.VCCO=3.3',          # value dot
    'X.BITSTREAM.DONE_LOOP=ON',            # opt file shape
    # '&' conjunction covers (4,493 lines): atomic compound features
    ('CLEL_R_X17Y100.SLICE_X0Y0.BFF.FFORLATCH=LATCH'
     '&SLICE_X0Y0.FFMUXB1.SP.XORIN.OUT1'),
    'X.IO_TYPE=INPUT&IOB_X0Y22.TYPE.HPIOB_S',
    # '@' conditioning (~27k lines)
    ('X.BITSLICE.RX_CLK_PHASE_N=SHIFT_90'
     '&X2.RXTX_BITSLICE.INIT[0]@RX_DATA_WIDTH=8'),
    # pips (9,647 lines), directional and bidirectional
    'INT_X0Y42.BOUNCE_E_BLN_13_FT1->INODE_E_5_FT1',
    'INT_X0Y42.A_NET<->B_NET',
    # Verilog values inside names (5,784 lines)
    "X.PCIe.BEL.WIDTH=2'h0",
    # digit-start tokens (120 lines): frequency values
    'X.BITSLICE.RX_REFCLK_FREQUENCY=934.358000',
    # bracketed-address shapes: the DB's zero-bit names and the FASM
    # vector sugar (both split, both round-trip)
    'X.SLICE_X0Y0.A5LUT.INIT[3]=0',
    "X.SLICE_X0Y0.A5LUT.INIT[63:32] = 32'h00000000",
    # clean names (the 63.4% subset) stay untouched by the map's
    # alphabet: no character of the map occurs in them
    'CLEL_R_X17Y100.SLICE_X0Y0.A5LUT.INIT[11]',
    'CLEL_R_X17Y100.SLICE_X0Y0.FFMUXB1.SP.D5.OUT1',
    'X.SLICE_X0Y0.TYPE.SLICEM',
]


def db_feature_names(root=REAL_DB):
    """Every feature name (first token) of the database's segbits
    files, including region files (segbits_<tt>.<k>.db) and the opt
    files."""
    names = []
    for path in sorted(glob.glob(os.path.join(root, 'segbits_*.db'))):
        with open(path) as f:
            for line in f:
                p = line.split(' ', 1)
                if p[0]:
                    names.append(p[0])
    return names


# ---------------------------------------------------------- escaping


def test_escape_token_map():
    assert fn.escape_name('A=B') == 'A_EQS_B'
    assert fn.escape_name('A&B') == 'A_AMP_B'
    assert fn.escape_name('A@B') == 'A_AT_B'
    assert fn.escape_name('A->B') == 'A_TOS_B'
    assert fn.escape_name('A<->B') == 'A_BTO_B'
    assert fn.escape_name("A'B") == 'A_QS_B'
    # structural dots stay; value dots (after the first '=') escape
    assert fn.escape_name('A.B.C') == 'A.B.C'
    assert fn.escape_name('VCCO=3.3') == 'VCCO_EQS_3_DOT_3'
    # a second '=' of a conditioned name maps too, all one token
    assert fn.escape_name('AREG=2@INMODE0=FABRIC') == \
        'AREG_EQS_2_AT_INMODE0_EQS_FABRIC'
    # clean names are fixed points
    for name in DIRTY:
        if not any(c in name for c in '=&@\'<') and '->' not in name:
            assert fn.escape_name(name) == name


def test_escape_unescape_round_trip():
    for name in DIRTY:
        assert fn.unescape_name(fn.escape_name(name)) == name


def test_escape_injective_synthetic():
    seen = {}
    for name in DIRTY:
        e = fn.escape_name(name)
        assert seen.setdefault(e, name) == name, f'collision on {e}'


@pytest.mark.skipif(not os.path.isdir(REAL_DB),
                    reason='prjuray-db-ultrascaleplus checkout not '
                           'present')
def test_real_db_escape_bijection():
    """Spec 6-V3 over the whole published DB: every feature name
    round-trips through escape -> unescape, and no two names share an
    escaped form (injectivity -- the gate every DB refresh re-runs)."""
    names = db_feature_names()
    assert len(names) > 200000  # the measured 206,527-line vocabulary
    seen = {}
    for name in names:
        e = fn.escape_name(name)
        prev = seen.get(e)
        assert prev is None or prev == name, \
            f'escape collision: {prev!r} vs {name!r} -> {e!r}'
        seen[e] = name
        assert fn.unescape_name(e) == name, name


@pytest.mark.skipif(not os.path.isdir(REAL_DB),
                    reason='prjuray-db-ultrascaleplus checkout not '
                           'present')
def test_real_db_raw_dialect_parses_everything():
    """Spec 6-V3's second gate: the permissive parser takes 100% of
    the DB's lines, and for DB-shaped names (bare or [i]/[i]=<value>
    tails) the emitter is the identity -- the raw dialect is exactly
    lossless over the published vocabulary."""
    n = 0
    for name in db_feature_names():
        line = fn.parse_line(name)
        assert line is not None and line.feature is not None, name
        assert fn.emit_line(line) == name, name
        n += 1
    assert n > 200000


# ------------------------------------------------- parser / emitter


def test_parse_annotated_line():
    line = fn.parse_line('T.FOO {unknown_bit="T.13_005"} # why')
    assert line.feature == 'T.FOO'
    assert line.annotations == (('unknown_bit', 'T.13_005'),)
    assert line.comment == 'why'
    assert fn.emit_line(line) == 'T.FOO {unknown_bit="T.13_005"} # why'


def test_parse_annotation_only_line():
    line = fn.parse_line('{unknown_bit="CLEL_L_X0Y0.13_005"}')
    assert line.feature is None
    assert line.annotations == (('unknown_bit', 'CLEL_L_X0Y0.13_005'),)
    assert fn.emit_line(line) == '{unknown_bit="CLEL_L_X0Y0.13_005"}'


def test_parse_empty_and_comment_only():
    assert fn.parse_line('') is None
    assert fn.parse_line('   ') is None
    line = fn.parse_line('# nothing enables here')
    assert line.feature is None and line.comment == 'nothing enables here'


def test_parse_value_sugar():
    # the FASM vector sugar: bracketed address + pure value splits,
    # the canonical form is the per-bit expansion the DB already uses
    line = fn.parse_line("T.INIT[63:32] = 32'h00000000")
    assert (line.feature, line.address, line.value) == \
        ('T.INIT', (63, 32), 0)
    assert fn.emit_line(line) == 'T.INIT[63:32]=0'
    line = fn.parse_line('T.BITS[3:0]=5')
    assert (line.feature, line.address, line.value) == \
        ('T.BITS', (3, 0), 5)


def test_parse_bare_address():
    """The address extraction of BARE [i] / [a:b] names (no value):
    the component 5B's parser consumer builds on.  A mutation that
    drops the extraction must fail HERE -- the feature would keep the
    brackets and the address stay None (the DB-wide emitter-identity
    gate cannot see it: re-assembling the name text is identical
    either way)."""
    line = fn.parse_line('T.SLICE_X0Y0.A5LUT.INIT[11]')
    assert (line.feature, line.address, line.value) == \
        ('T.SLICE_X0Y0.A5LUT.INIT', (11,), None)
    rng = fn.parse_line('T.BITS[63:32]')
    assert (rng.feature, rng.address, rng.value) == \
        ('T.BITS', (63, 32), None)
    assert fn.emit_line(line) == 'T.SLICE_X0Y0.A5LUT.INIT[11]'
    # the DB's zero-bit name splits to feature+address+value 0
    z = fn.parse_line('T.CFG[3]=0')
    assert (z.feature, z.address, z.value) == ('T.CFG', (3,), 0)
    # and a name whose bracket is NOT a trailing address keeps it all
    nb = fn.parse_line('X.INIT[0]@RX_DATA_WIDTH=8')
    assert (nb.feature, nb.address, nb.value) == \
        ('X.INIT[0]@RX_DATA_WIDTH=8', None, None)


def test_parse_never_splits_bare_equals():
    # spec 7-Q4: '=' sugar is only for bracketed-address cases; every
    # other '=' stays name text
    for name in ('X.A=B', 'X.CFG=934.358000',
                 'X.INIT[0]@RX_DATA_WIDTH=8'):
        line = fn.parse_line(name)
        assert line.feature == name, name
        assert line.address is None and line.value is None


def test_round_trip_idempotent():
    for text in DIRTY + ['{unknown_bit="T.01_165"}', '# c',
                         "T.INIT[63:32] = 32'h0", 'T.A.B[2]',
                         'T.FOO {a="1", .b="2"} # c']:
        line = fn.parse_line(text)
        if line is None:
            continue
        again = fn.parse_line(fn.emit_line(line))
        assert again == line, text
        assert fn.emit_line(again) == fn.emit_line(line), text


def test_split_feature():
    assert fn.split_feature('CLEL_R_X0Y0.SLICE_X0Y0.A5LUT.INIT[11]') \
        == ('CLEL_R_X0Y0', 'SLICE_X0Y0.A5LUT.INIT[11]')


def test_canonical_lines():
    lines = ['b', 'a', 'b', '{unknown_bit="T.01_000"}', 'a']
    # sorted(set(...)): feature lines first ('{' sorts after letters),
    # duplicates gone -- check.py's canonical --fasm form
    assert fn.canonical_lines(lines) == \
        ['a', 'b', '{unknown_bit="T.01_000"}']
    assert fn.canonical_lines(lines) == fn.canonical_lines(lines[::-1])


# ------------------------------------------------------- resolution


def test_tile_grid_synthetic(tmp_path):
    import json
    tiles = {
        'CLEL_L_X0Y0': {'type': 'CLEL_L', 'gx': 10, 'gy': 20,
                        'bits': [{'base': '0x00000000', 'frames': 4}]},
        'CLEL_L_X1Y0': {'type': 'CLEL_L', 'gx': 11, 'gy': 20,
                        'bits': [{'base': '0x00000100', 'frames': 4}]},
        'BRAM_X0Y0': {'type': 'BRAM', 'gx': 30, 'gy': 20, 'bits': []},
    }
    path = str(tmp_path / 'tilegrid.json')
    with open(path, 'w') as f:
        json.dump(tiles, f)
    grid = fn.TileGrid.load(path)
    assert grid.type_of('CLEL_L_X0Y0') == 'CLEL_L'
    assert grid.type_of('NOPE_X0Y0') is None
    assert grid.instances_of('CLEL_L') == ['CLEL_L_X0Y0', 'CLEL_L_X1Y0']
    assert grid.types() == ['BRAM', 'CLEL_L']
    # both coordinate systems (spec 7-Q6): the name's logical
    # coordinates AND the entry's frame geometry
    assert grid.coordinates('CLEL_L_X1Y0') == (1, 0)
    assert grid.coordinates('CLEL_L') is None
    assert grid.entry('CLEL_L_X0Y0')['gx'] == 10
    assert grid.entry('NOPE_X0Y0') is None


def test_site_key_inventory_synthetic(tmp_path):
    root = str(tmp_path / 'db')
    os.makedirs(root)
    with open(os.path.join(root, 'segbits_hpio_l.db'), 'w') as f:
        f.write('HPIO_L.IOB_X0Y0.IBUFCTRL.IO_TYPE=INPUT 02_153\n')
        f.write('HPIO_L.IOB_X0Y22.TYPE.HPIOB_S 03_001\n')
        f.write('HPIO_L.HPIO_IOBPAIR_0->X_PIN 04_002\n')
    with open(os.path.join(root, 'segbits_hpio_l.1.db'), 'w') as f:
        f.write('HPIO_L.IOB_X0Y1.PAD.PULLTYPE=UP 05_003\n')
    # the INT prefix must NOT pull in segbits_int_intf_l.db
    with open(os.path.join(root, 'segbits_int.db'), 'w') as f:
        f.write('INT.A->B 01_001\n')
    with open(os.path.join(root, 'segbits_int_intf_l.db'), 'w') as f:
        f.write('INT_INTF_L.X0Y0SITE.A->B 01_002\n')
    assert fn.site_key_inventory(root, 'HPIO_L') == \
        ['IOB_X0Y0', 'IOB_X0Y1', 'IOB_X0Y22']
    # tile-level features (no site token) contribute nothing
    assert fn.site_key_inventory(root, 'INT') == []
    # the optional sitetype dump merges in (spec 7-Q5)
    dump = str(tmp_path / 'sitetypes.txt')
    with open(dump, 'w') as f:
        f.write('sitetypeinst\tHPIOB_S\tIOB_X0Y3\n')
    assert fn.site_key_inventory(root, 'HPIO_L', sitetypes=dump) == \
        ['IOB_X0Y0', 'IOB_X0Y1', 'IOB_X0Y22', 'IOB_X0Y3']


def test_resolve_synthetic(tmp_path):
    import json
    root = str(tmp_path / 'db')
    os.makedirs(os.path.join(root, 'testdie'))
    with open(os.path.join(root, 'segbits_tst.db'), 'w') as f:
        f.write('TST.SLICE_X0Y0.FFMUXB1.SP.D5.OUT1 13_011\n')
    with open(os.path.join(root, 'segbits_opt_tst.db'), 'w') as f:
        f.write('TST.BITSTREAM.DONE_LOOP=ON 00_001\n')
    with open(os.path.join(root, 'testdie', 'tilegrid.json'), 'w') as f:
        json.dump({'TST_X0Y0': {'type': 'TST', 'gx': 0, 'gy': 0,
                                'bits': []}}, f)
    grid = fn.TileGrid.load(os.path.join(root, 'testdie', 'tilegrid.json'))
    db = check.Database(root)
    names = fn.feature_names(db, 'TST')
    assert 'TST.BITSTREAM.DONE_LOOP=ON' in names  # opt files included
    assert fn.resolve('TST_X0Y0', 'SLICE_X0Y0.FFMUXB1.SP.D5.OUT1',
                      grid, db) == ('TST', True)
    assert fn.resolve('TST_X0Y0', 'SLICE_X0Y0.FFMUXB1.SP.BYP.OUT1',
                      grid, db, names) == ('TST', False)
    assert fn.resolve('NOPE_X0Y0', 'SLICE_X0Y0.X', grid, db) == \
        (None, None)


@pytest.mark.skipif(not os.path.isdir(REAL_DB),
                    reason='prjuray-db-ultrascaleplus checkout not '
                           'present')
def test_real_db_xcku3p_resolution():
    """Tile/site resolution against the real xcku3p tilegrid (the spec
    3.1/3.2 census: 12,480 CLEL_R tiles, single SLICE_X0Y0 site key,
    name coordinates distinct from gx/gy)."""
    dbdir = REAL_DB
    grid = fn.TileGrid.load(
        os.path.join(dbdir, 'xcku3p', 'tilegrid.json'))
    assert grid.type_of('CLEL_R_X0Y0') == 'CLEL_R'
    assert len(grid.instances_of('CLEL_R')) == 12480
    entry = grid.entry('CLEL_R_X0Y0')
    assert (entry['gx'], entry['gy']) == (53, 247)  # != name coords
    assert grid.coordinates('CLEL_R_X0Y0') == (0, 0)
    keys = fn.site_key_inventory(dbdir, 'CLEL_R')
    assert keys == ['SLICE_X0Y0']  # the single-site CLE (DS890)
    db = check.Database(dbdir)
    tt, ok = fn.resolve('CLEL_R_X0Y0', 'SLICE_X0Y0.FFMUXB1.SP.D5.OUT1',
                        grid, db)
    assert (tt, ok) == ('CLEL_R', True)
    tt, ok = fn.resolve('CLEL_R_X0Y0', 'SLICE_X0Y0.NOPE', grid, db)
    assert (tt, ok) == ('CLEL_R', False)


# --------------------------------------------- fasm library gate


@pytest.mark.skipif(fn.standard_fasm() is None,
                    reason='chipsalliance/fasm not importable '
                           '(third_party/fasm submodule not checked '
                           'out, spec 1.4)')
@pytest.mark.skipif(not os.path.isdir(REAL_DB),
                    reason='prjuray-db-ultrascaleplus checkout not '
                           'present')
def test_real_db_clean_subset_standard_grammar():
    """Spec 6-V3's compatibility gate: the grammar-clean subset of the
    DB vocabulary parses under chipsalliance/fasm (the raw dialect of
    the dirty 36.6% is the documented dialect decision, spec 7-Q1).
    The subset test is conservative (real fasm.tx Identifier =
    [a-zA-Z][0-9a-zA-Z_]* per token, trailing [i]/[i:j] as FASM
    address syntax)."""
    ident = re.compile(r'^[A-Za-z][0-9A-Za-z_]*$')
    clean, dirty = [], []
    for name in db_feature_names():
        base = name.split('[', 1)[0]
        if all(ident.match(t) for t in base.split('.')) \
                and not any(c in name for c in '=&@\'') \
                and '->' not in name and '<-' not in name:
            clean.append(name)
        else:
            dirty.append(name)
    assert len(clean) > 100000  # the measured 63.4% subset
    assert len(dirty) > 50000
    errs = fn.check_standard(clean[:20000])
    assert errs == [], errs[:5]