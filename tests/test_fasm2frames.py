#!/usr/bin/env python3
# Copyright 2020-2026 F4PGA Authors
# SPDX-License-Identifier: Apache-2.0
"""Tests for fasm2frames / fasmasm (the assembly direction of the FASM
naming layer, spec 5B) and the required_features export.

Vivado-free: synthetic UltraScale+ trees in the test_bit2fasm.py
fixture pattern (the die registry monkeypatched onto a tmp build
tree), synthetic .bit files in the conftest builder's packet format,
and the published-DB checkout shape.  Covered: the round-trip
identity frames -> FASM -> frames (spec 6-V1, the second half --
test_disassembly_identity in test_bit2fasm.py is the first), its
combined multi-mechanism form (shared regions + [i]=0 + a
multi-region type in one identity), the documented-lossy
unknown-bit case, the unknown-feature/tile batch error, the
mux-group rejection gate, the [i]=0 feature-key resolution, the FASM
no-op, address-range expansion, the --standard input path, the
defaults-aware conflict rule (spec 7-Q9), the defaults
materialization census + per-region evidence table + the every-owner
rule and its partial-defaults watch item for shared regions (G5-4 /
G5-2 support), the baseline coverage accounting (G5-3 support), the
required_features export + raw-bits sidecar honesty (including the
out-of-coverage sidecar reporting), required injection /
--no-required, the .frm/.npz output formats, sparse vs dense, the
line filters, the Q5 site-inventory warning, clean missing-input
errors, published-DB mode, and the real
prjuray-db-ultrascaleplus checkout (skip-if-absent).
"""
import json
import os
import re
import sys

import numpy as np
import pytest

import bit2fasm
import bitstream
import check
import dies as dieslib
import export_required_features
import fasm2frames
import fasmasm
import fasmnames
import muxgroups as mg
from conftest import build_bit_file
from test_bit2fasm import frames_from_sets, write_frames_bit

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REAL_DB = os.path.join(REPO_ROOT, 'database',
                       'prjuray-db-ultrascaleplus')

ARCH = 'UltraScalePlus'
WPF = bitstream.ARCHES[ARCH]['words']
PART = 'xcku3p-sfvc784-1-e'

# The synthetic CLEL_L segbits: the dirty classes of the measured
# vocabulary split ('=' / '->'), a mux pair, the DB's [i]=0 zero-bit
# name shape, a per-bit INIT pair for the range expansion, a feature
# that clears the default bit (the issue #24 rule) and a feature
# whose !-bit conflicts with the BYP mux input's bit.
CLEL_L_DB = '\n'.join([
    'CLEL_L.SLICE_X0Y0.FFMUXB1.SP.BYP.OUT1 13_011',
    'CLEL_L.SLICE_X0Y0.FFMUXB1.SP.D5.OUT1 14_011',
    'CLEL_L.SLICE_X0Y0.BANK.VCCO=3.3 09_005',
    'CLEL_L.SLICE_X0Y0.BANK.VCCO=2.5 09_006 !13_000',
    'CLEL_L.SLICE_X0Y0.TYPE.SLICEM 10_001',
    'CLEL_L.A_OUT->A_OUT 06_001',
    'CLEL_L.SLICE_X0Y0.CFG.REG[3]=0 07_002',
    'CLEL_L.SLICE_X0Y0.INIT.X[12] 06_002',
    'CLEL_L.SLICE_X0Y0.INIT.X[13] 06_003',
    'CLEL_L.SLICE_X0Y0.BFF.FFORLATCH=LATCH2 08_020 !13_011',
]) + '\n'
DEFAULTS_DB = '13_000\n'


@pytest.fixture
def tree(tmp_path, monkeypatch):
    """The test_bit2fasm tree pattern: die 'testdie' (kintexuplus ->
    UltraScalePlus), two CLEL_L tiles (X0Y0 / X1Y0) each owning 20
    frames x 48 bits, the segbits above, one default bit, a 40-frame
    baseline."""
    build = tmp_path / 'build'
    meta = build / 'meta'
    (meta / 'tiles').mkdir(parents=True)
    (meta / 'base' / 'testdie').mkdir(parents=True)
    (meta / 'die_groups.json').write_text(json.dumps([{
        'arch': 'kintexuplus',
        'devices': [{'device': 'testdie', 'part': PART}]}]))
    (meta / 'parts.txt').write_text('')
    (meta / 'tiles' / 'testdie.tsv').write_text(
        'tile CLEL_L_X0Y0 CLEL_L 10 20 CR0 -\n'
        'tile CLEL_L_X1Y0 CLEL_L 11 20 CR0 -\n')
    baseline = str(meta / 'base' / 'testdie' / 'baseline_crc.bit')
    build_bit_file(baseline, nframes=40)
    _idcode, _frames, order = bitstream.frames_explicit(baseline, ARCH)
    dbdir = build / 'db' / 'UltraScalePlus'
    (dbdir / 'testdie').mkdir(parents=True)

    def tile(base):
        return {'type': 'CLEL_L', 'gx': 10, 'gy': 20,
                'bits': [{'base': f'{base:08X}', 'block': 0,
                          'col': 100, 'frames': 20, 'half': 0,
                          'row': 0, 'offset': 0, 'nbits': 48}]}

    (dbdir / 'testdie' / 'tilegrid.json').write_text(json.dumps(
        {'CLEL_L_X0Y0': tile(order[0]),
         'CLEL_L_X1Y0': tile(order[20])}))
    (dbdir / 'segbits_clel_l.db').write_text(CLEL_L_DB)
    (dbdir / 'defaults_clel_l.db').write_text(DEFAULTS_DB)
    monkeypatch.setattr(dieslib, 'META', str(meta))
    monkeypatch.setattr(dieslib, 'DB', str(build / 'db'))
    return dict(dbdir=str(dbdir), order=order,
                baseline=baseline, tmp=tmp_path)


def run_f2f(argv, monkeypatch):
    monkeypatch.setattr(sys, 'argv', ['fasm2frames.py'] + argv)
    return fasm2frames.main()


def run_b2f(argv, monkeypatch):
    monkeypatch.setattr(sys, 'argv', ['bit2fasm.py'] + argv)
    return bit2fasm.main()


def write_fasm(tmp_path, lines, name='in.fasm'):
    p = str(tmp_path / name)
    with open(p, 'w') as f:
        f.write('\n'.join(lines) + ('\n' if lines else ''))
    return p


def npz_bits(path):
    """{(far, word, bit)} of a fasm2frames .npz output."""
    z = np.load(path)
    return set(zip(z['far'].tolist(), z['word'].tolist(),
                   z['bit'].tolist()))


def design_bits(path):
    """{(far, word, bit)} of a .bit's frames (the set_bits reading,
    ECC-masked as everywhere in the flow)."""
    _id, frames, _order = bitstream.frames_explicit(path, ARCH)
    far, word, bit = bitstream.set_bits(frames, ARCH)
    return set(zip(far.tolist(), word.tolist(), bit.tolist()))


# ------------------------------------------------------- assembly core


def test_assembly_exact_bits(tree, tmp_path, monkeypatch, capsys):
    """The core assembly: feature bits + die-wide defaults materialize
    at the positions the segbits/defaults name (the per-bit rule:
    defaults survive where no feature assigns them)."""
    fasm = write_fasm(tmp_path, [
        'CLEL_L_X0Y0.SLICE_X0Y0.FFMUXB1.SP.BYP.OUT1',
        'CLEL_L_X0Y0.SLICE_X0Y0.BANK.VCCO=3.3',
        'CLEL_L_X1Y0.SLICE_X0Y0.FFMUXB1.SP.D5.OUT1'])
    npz = str(tmp_path / 'out.npz')
    rc = run_f2f(['--die', 'testdie', fasm, '--npz', npz,
                  '--sparse'], monkeypatch)
    assert rc == 0
    order = tree['order']
    assert npz_bits(npz) == {
        (order[13], 0, 11),   # BYP 13_011, tile0
        (order[9], 0, 5),     # VCCO 09_005, tile0
        (order[13], 0, 0),    # default 13_000, tile0 (untouched bit)
        (order[34], 0, 11),   # D5 14_011, tile1
        (order[33], 0, 0),    # default 13_000, tile1 (unused tile)
    }
    # no shared regions here: the every-owner watch item stays quiet
    assert 'default for some owners only' not in \
        capsys.readouterr().out


def test_stdout_is_frm_only(tree, tmp_path, monkeypatch, capsys):
    """Without --frm/--npz stdout carries the .frm text alone (a
    redirect is a readable .frm file); the summary goes to stderr."""
    fasm = write_fasm(tmp_path, [
        'CLEL_L_X0Y0.SLICE_X0Y0.FFMUXB1.SP.BYP.OUT1'])
    rc = run_f2f(['--die', 'testdie', fasm, '--sparse'], monkeypatch)
    assert rc == 0
    cap = capsys.readouterr()
    assert cap.out
    for line in cap.out.splitlines():
        addr, _, words = line.partition(' ')
        int(addr, 16)
        assert all(int(w, 16) >= 0 for w in words.split(','))
    assert 'testdie: frames' in cap.err


def test_round_trip_identity(tree, tmp_path, monkeypatch):
    """Spec 6-V1, the frames half: frames -> FASM (bit2fasm) -> frames
    (fasm2frames) is bit-exact on the synthetic tree.  The design
    carries the defaults the way a US+ stream does (defaults in every
    tile, features on top), so the re-assembly reproduces every bit."""
    order = tree['order']
    sets = {6: [(0, 1)], 9: [(0, 5)], 10: [(0, 1)],
            13: [(0, 0), (0, 11)], 33: [(0, 0)], 34: [(0, 11)]}
    design = str(tmp_path / 'design.bit')
    write_frames_bit(design, frames_from_sets(order, sets))
    fasm = str(tmp_path / 'rt.fasm')
    rc = run_b2f(['--die', 'testdie', '--bit', design,
                  '--fasm', fasm], monkeypatch)
    assert rc == 0
    assert open(fasm).read().splitlines() == [
        'CLEL_L_X0Y0.A_OUT->A_OUT',
        'CLEL_L_X0Y0.SLICE_X0Y0.BANK.VCCO=3.3',
        'CLEL_L_X0Y0.SLICE_X0Y0.FFMUXB1.SP.BYP.OUT1',
        'CLEL_L_X0Y0.SLICE_X0Y0.TYPE.SLICEM',
        'CLEL_L_X1Y0.SLICE_X0Y0.FFMUXB1.SP.D5.OUT1',
    ]
    npz = str(tmp_path / 'rt.npz')
    rc = run_f2f(['--die', 'testdie', fasm, '--npz', npz,
                  '--sparse'], monkeypatch)
    assert rc == 0
    assert npz_bits(npz) == design_bits(design)


def test_round_trip_unknown_bit(tree, tmp_path, monkeypatch):
    """An undocumented design bit decodes to an unknown_bit annotation
    and a bit outside every tile region to an unowned_bit annotation;
    the re-assembly sets both again, so the round trip is exact even
    where the database has gaps."""
    order = tree['order']
    sets = {6: [(0, 1), (90, 3)], 13: [(0, 0), (0, 5), (0, 11)],
            33: [(0, 0)]}
    design = str(tmp_path / 'design.bit')
    write_frames_bit(design, frames_from_sets(order, sets))
    fasm = str(tmp_path / 'rt.fasm')
    run_b2f(['--die', 'testdie', '--bit', design, '--fasm', fasm],
            monkeypatch)
    lines = open(fasm).read().splitlines()
    assert '{unknown_bit="CLEL_L_X0Y0.13_005"}' in lines
    assert '{unowned_bit="0x%08x 90 3"}' % order[6] in lines
    npz = str(tmp_path / 'rt.npz')
    run_f2f(['--die', 'testdie', fasm, '--npz', npz, '--sparse'],
            monkeypatch)
    assert npz_bits(npz) == design_bits(design)


def test_round_trip_exact_clears_absent_default(tree, tmp_path,
                                                monkeypatch):
    """bit2fasm --exact: a default bit the design does not carry (and
    no feature clears) becomes a clear_bit annotation, so the
    re-assembly does not materialize it.  Without --exact the
    re-assembly sets the default (13_000 of the second tile here)."""
    order = tree['order']
    sets = {6: [(0, 1)], 13: [(0, 0), (0, 11)]}   # no 33: (0, 0)
    design = str(tmp_path / 'design.bit')
    write_frames_bit(design, frames_from_sets(order, sets))
    fasm = str(tmp_path / 'rt.fasm')
    run_b2f(['--die', 'testdie', '--bit', design, '--fasm', fasm,
             '--exact'], monkeypatch)
    lines = open(fasm).read().splitlines()
    assert '{clear_bit="0x%08x 0 0"}' % order[33] in lines
    npz = str(tmp_path / 'rt.npz')
    run_f2f(['--die', 'testdie', fasm, '--npz', npz, '--sparse'],
            monkeypatch)
    assert npz_bits(npz) == design_bits(design)
    plain = str(tmp_path / 'plain.fasm')
    run_b2f(['--die', 'testdie', '--bit', design, '--fasm', plain],
            monkeypatch)
    run_f2f(['--die', 'testdie', plain, '--npz', npz, '--sparse'],
            monkeypatch)
    assert npz_bits(npz) == design_bits(design) | {(order[33], 0, 0)}


def test_unknown_bit_annotation_errors(tree, tmp_path, monkeypatch):
    """An unknown_bit annotation naming no tile region is reported
    with the unknown tiles; a malformed unowned_bit is an error."""
    fasm = write_fasm(tmp_path, ['{unknown_bit="NOPE_X9Y9.13_005"}'])
    with pytest.raises(SystemExit):
        run_f2f(['--die', 'testdie', fasm, '--sparse'], monkeypatch)
    fasm = write_fasm(tmp_path, [
        '{unknown_bit="CLEL_L_X0Y0.13_005", region="7"}'])
    with pytest.raises(SystemExit):
        run_f2f(['--die', 'testdie', fasm, '--sparse'], monkeypatch)
    fasm = write_fasm(tmp_path, ['{unowned_bit="zz 1"}'])
    with pytest.raises(SystemExit):
        run_f2f(['--die', 'testdie', fasm, '--sparse'], monkeypatch)


def test_unknown_batch_error(tree, tmp_path, monkeypatch):
    """prjxray's missing_features pattern: EVERY unknown tile and
    feature is collected and reported together, then the run fails."""
    fasm = write_fasm(tmp_path, [
        'NOPE_X9Y9.SLICE_X0Y0.FFMUXB1.SP.BYP.OUT1',
        'CLEL_L_X0Y0.SLICE_X0Y0.NOPE.ONE',
        'CLEL_L_X0Y0.SLICE_X0Y0.NOPE.TWO'])
    with pytest.raises(SystemExit) as ei:
        run_f2f(['--die', 'testdie', fasm], monkeypatch)
    msg = str(ei.value)
    assert '1 unknown tile instance(s)' in msg
    assert '2 unknown feature line(s)' in msg
    assert 'NOPE_X9Y9' in msg and 'NOPE.ONE' in msg and 'NOPE.TWO' \
        in msg


def test_mux_rejection(tree, tmp_path, monkeypatch, capsys):
    """The Stage 3B semantic validator gate: two inputs of one mux
    group on one site instance abort the assembly (exit 1, no frames
    written); one input per instance is clean."""
    muxdir = tmp_path / 'muxg'
    muxdir.mkdir()
    doc, _ = mg.group_type('CLEL_L',
                           mg.load_type(tree['dbdir'], 'CLEL_L'))
    assert 'SLICE.FFMUXB1.OUT1' in doc['muxes']
    mg.write_json(str(muxdir / 'muxgroup_CLEL_L.json'), doc)
    bad = write_fasm(tmp_path, [
        'CLEL_L_X0Y0.SLICE_X0Y0.FFMUXB1.SP.BYP.OUT1',
        'CLEL_L_X0Y0.SLICE_X0Y0.FFMUXB1.SP.D5.OUT1'], 'bad.fasm')
    frm = str(tmp_path / 'bad.frm')
    rep = str(tmp_path / 'bad.txt')
    rc = run_f2f(['--die', 'testdie', bad, '--muxgroups', str(muxdir),
                  '--frm', frm, '--report', rep], monkeypatch)
    assert rc == 1
    out = capsys.readouterr().out
    assert '1 mux group violation(s)' in out
    assert 'selected at once' in out
    assert not os.path.exists(frm)  # violations abort BEFORE writing
    text = open(rep).read()
    assert 'mux group violations: 1' in text
    assert 'selected at once' in text
    # clean: one input per site instance
    good = write_fasm(tmp_path, [
        'CLEL_L_X0Y0.SLICE_X0Y0.FFMUXB1.SP.BYP.OUT1',
        'CLEL_L_X1Y0.SLICE_X0Y0.FFMUXB1.SP.D5.OUT1'], 'good.fasm')
    rc = run_f2f(['--die', 'testdie', good, '--muxgroups',
                  str(muxdir), '--sparse'], monkeypatch)
    assert rc == 0


def test_i_zero_key_resolution(tree, tmp_path, monkeypatch):
    """The [i]=0 caveat: the DB's zero-bit names are feature KEYS --
    'CFG.REG[3]=0' resolves as the key (setting its bit), while
    'INIT.X[12]=0' (no such DB name) is the FASM no-op: counted, not
    an error, and the bit stays clear."""
    order = tree['order']
    fasm = write_fasm(tmp_path, [
        'CLEL_L_X0Y0.SLICE_X0Y0.CFG.REG[3]=0'])
    npz = str(tmp_path / 'out.npz')
    run_f2f(['--die', 'testdie', fasm, '--npz', npz, '--sparse'],
            monkeypatch)
    assert (order[7], 0, 2) in npz_bits(npz)  # 07_002 of tile0
    # the no-op: INIT.X[12] exists, INIT.X[12]=0 does not
    fasm2 = write_fasm(tmp_path, [
        'CLEL_L_X0Y0.SLICE_X0Y0.INIT.X[12]=0'], 'noop.fasm')
    rep = str(tmp_path / 'noop.txt')
    npz2 = str(tmp_path / 'noop.npz')
    rc = run_f2f(['--die', 'testdie', fasm2, '--npz', npz2,
                  '--sparse', '--report', rep], monkeypatch)
    assert rc == 0
    assert npz_bits(npz2) == {(order[13], 0, 0), (order[33], 0, 0)}
    assert 'noops 1' in open(rep).read()


def test_ranged_value_applies_zero_bit_features(tree, tmp_path,
                                                monkeypatch):
    """A 0 bit of a ranged value applies the database's '[i]=0'
    feature when there is one: 'CFG.REG[3:2]=2'b00' sets the bit of
    'CFG.REG[3]=0' (bit 2 has no such name and stays a no-op)."""
    order = tree['order']
    fasm = write_fasm(tmp_path, [
        "CLEL_L_X0Y0.SLICE_X0Y0.CFG.REG[3:2]=2'b00"])
    npz = str(tmp_path / 'out.npz')
    rc = run_f2f(['--die', 'testdie', fasm, '--npz', npz, '--sparse'],
                 monkeypatch)
    assert rc == 0
    assert (order[7], 0, 2) in npz_bits(npz)  # 07_002 of tile0
    # mixed value: the 1 bit resolves, the 0 bit has no '[12]=0' name
    fasm2 = write_fasm(tmp_path, [
        "CLEL_L_X0Y0.SLICE_X0Y0.INIT.X[13:12]=2'b10"], 'mixed.fasm')
    npz2 = str(tmp_path / 'mixed.npz')
    rc = run_f2f(['--die', 'testdie', fasm2, '--npz', npz2, '--sparse'],
                 monkeypatch)
    assert rc == 0
    bits = npz_bits(npz2)
    assert (order[6], 0, 3) in bits and (order[6], 0, 2) not in bits


def test_range_expansion(tree, tmp_path, monkeypatch):
    """Address-range expansion: value bit k <-> address lo+k
    (chipsalliance/fasm canonical_features' rule); a value-less range
    enables only its lowest address; a missing member is an unknown
    naming the missing key; an over-wide value is an error."""
    order = tree['order']

    def bits_of(lines, name='r.fasm'):
        fasm = write_fasm(tmp_path, lines, name)
        npz = str(tmp_path / (name + '.npz'))
        run_f2f(['--die', 'testdie', fasm, '--npz', npz,
                 '--sparse'], monkeypatch)
        return npz_bits(npz)

    # 2'b01: bit 0 -> address 12 (X[12] = 06_002), X[13] stays clear
    b = bits_of(["CLEL_L_X0Y0.SLICE_X0Y0.INIT.X[13:12] = 2'b01"],
                'r1.fasm')
    assert {(order[6], 0, 2), (order[13], 0, 0),
            (order[33], 0, 0)} == b
    # 2'b11: both bits
    b = bits_of(["CLEL_L_X0Y0.SLICE_X0Y0.INIT.X[13:12] = 2'b11"],
                'r2.fasm')
    assert {(order[6], 0, 2), (order[6], 0, 3), (order[13], 0, 0),
            (order[33], 0, 0)} == b
    # bare range: the library's value-1 rule -- the lowest address
    b = bits_of(['CLEL_L_X0Y0.SLICE_X0Y0.INIT.X[13:12]'], 'r3.fasm')
    assert {(order[6], 0, 2), (order[13], 0, 0),
            (order[33], 0, 0)} == b
    # a missing member: unknown, naming the missing per-bit key
    with pytest.raises(SystemExit, match='missing SLICE_X0Y0.INIT.X'
                     r'\[14\]'):
        bits_of(["CLEL_L_X0Y0.SLICE_X0Y0.INIT.X[14:13] = 2'b10"],
                'r4.fasm')
    # an over-wide value is an error (the library asserts the same)
    with pytest.raises(SystemExit, match='wider'):
        bits_of(['CLEL_L_X0Y0.SLICE_X0Y0.INIT.X[12]=5'], 'r5.fasm')


def test_standard_input(tree, tmp_path, monkeypatch):
    """--standard: the escaped view unescapes before resolution."""
    order = tree['order']
    fasm = write_fasm(tmp_path, [
        'CLEL_L_X0Y0.A_OUT_TOS_A_OUT',
        'CLEL_L_X0Y0.SLICE_X0Y0.BANK.VCCO_EQS_3_DOT_3'])
    npz = str(tmp_path / 'std.npz')
    rc = run_f2f(['--die', 'testdie', fasm, '--npz', npz,
                  '--sparse', '--standard'], monkeypatch)
    assert rc == 0
    assert {(order[6], 0, 1), (order[9], 0, 5), (order[13], 0, 0),
            (order[33], 0, 0)} == npz_bits(npz)
    # without --standard the escaped names are unknown features
    with pytest.raises(SystemExit, match='unknown feature'):
        run_f2f(['--die', 'testdie', fasm, '--sparse'], monkeypatch)


def test_conflict_detection(tree, tmp_path, monkeypatch):
    """Spec 7-Q9: a conflict is two FEATURES disagreeing on a bit
    (BYP sets 13_011, FFORLATCH2 clears it) -- batched and fatal;
    a feature clearing a DEFAULT bit is not (the issue #24 rule)."""
    fasm = write_fasm(tmp_path, [
        'CLEL_L_X0Y0.SLICE_X0Y0.FFMUXB1.SP.BYP.OUT1',
        'CLEL_L_X0Y0.SLICE_X0Y0.BFF.FFORLATCH=LATCH2'])
    with pytest.raises(SystemExit) as ei:
        run_f2f(['--die', 'testdie', fasm], monkeypatch)
    msg = str(ei.value)
    assert 'conflicting feature assignment' in msg
    assert 'FFORLATCH=LATCH2' in msg and 'BYP.OUT1' in msg
    # VCCO=2.5 clears the default 13_000: no conflict, tile0 loses
    # the default, tile1 keeps it (per-bit materialization)
    order = tree['order']
    fasm2 = write_fasm(tmp_path, [
        'CLEL_L_X0Y0.SLICE_X0Y0.BANK.VCCO=2.5'], 'clr.fasm')
    npz = str(tmp_path / 'clr.npz')
    run_f2f(['--die', 'testdie', fasm2, '--npz', npz, '--sparse'],
            monkeypatch)
    assert npz_bits(npz) == {(order[9], 0, 6), (order[33], 0, 0)}


def test_defaults_census_g54(tree, tmp_path, monkeypatch, capsys):
    """G5-4 support: the defaults materialization census -- exact
    per-region set equality (totals 0/0), every unused tile region
    carries its defaults, no extra bits."""
    fasm = write_fasm(tmp_path, [
        'CLEL_L_X0Y0.SLICE_X0Y0.FFMUXB1.SP.BYP.OUT1'])
    rep = str(tmp_path / 'census.txt')
    npz = str(tmp_path / 'census.npz')
    rc = run_f2f(['--die', 'testdie', fasm, '--npz', npz,
                  '--sparse', '--census', '--report', rep], monkeypatch)
    assert rc == 0
    text = open(rep).read()
    assert 'census: missing 0 extra 0 (pass: 0/0)' in text
    # the G5-4 evidence table: every region, machine-readable
    assert ('# region instance type k expected present '
            'missing extra pass') in text
    assert '0 CLEL_L_X0Y0 CLEL_L 0 2 2 0 0 1' in text
    assert '1 CLEL_L_X1Y0 CLEL_L 0 1 1 0 0 1' in text
    order = tree['order']
    bits = npz_bits(npz)
    # tile1 is unused: its default bit is there; tile0: default + the
    # feature bit, nothing else
    assert bits == {(order[13], 0, 0), (order[13], 0, 11),
                    (order[33], 0, 0)}
    # and the library-level census agrees, per region
    tiles = json.load(open(os.path.join(tree['dbdir'], 'testdie',
                                        'tilegrid.json')))
    grid = fasmnames.TileGrid(tiles)
    db = check.Database(tree['dbdir'])
    import designdata as DD
    die = dieslib.load()['testdie']
    fmap = fasmasm.FrameMap(tiles, ARCH, DD.DieFrames(die).frames)
    asm = fasmasm.Assembler(fmap, db, grid)
    asm.run(fasmasm.read_fasm_file(fasm))
    frames, _rep = asm.frames(sparse=True)
    _rows, totals = asm.census(frames)
    assert totals == (0, 0)


@pytest.fixture
def shared_db(tmp_path, monkeypatch):
    """A published-DB shape with two tile types slicing one frame
    column (TA offsets 0..95, TB offsets 48..95 at the same base) and
    CROSSED defaults: physical offset 48 of frame 1 defaults for TA
    only, offset 90 for TB only -- the every-owner loss class, twice
    (the G5-2 watch item)."""
    root = tmp_path / 'pubdb'
    (root / 'testdie').mkdir(parents=True)
    (root / 'segbits_ta.db').write_text('TA.SIT_X0Y0.F0 01_048\n')
    (root / 'segbits_tb.db').write_text('TB.SIT_X0Y0.G0 01_042\n')
    (root / 'defaults_ta.db').write_text('01_048\n')
    (root / 'defaults_tb.db').write_text('01_042\n')
    (root / 'testdie' / 'tilegrid.json').write_text(json.dumps({
        'TWO_X0Y0': {'type': 'TA', 'gx': 0, 'gy': 0,
                     'bits': [{'base': '00000100', 'block': 0,
                               'col': 0, 'frames': 4, 'half': 0,
                               'row': 0, 'offset': 0, 'nbits': 96}]},
        'TWO_X1Y0': {'type': 'TB', 'gx': 1, 'gy': 0,
                     'bits': [{'base': '00000100', 'block': 0,
                               'col': 0, 'frames': 4, 'half': 0,
                               'row': 0, 'offset': 48, 'nbits': 48}]}}))
    monkeypatch.setattr(dieslib, 'META', str(tmp_path / 'no-meta'))
    return str(root)


def test_every_owner_rule_shared_regions(shared_db, tmp_path,
                                         monkeypatch):
    """The every-owner rule for shared regions (bit2fasm
    --skip-defaults' accounting): two tile types slicing one frame
    column -- a default bit materializes only when EVERY owning
    region's type lists it; a feature sets its bit regardless."""

    def run(lines, name='e.fasm'):
        fasm = write_fasm(tmp_path, lines, name)
        npz = str(tmp_path / (name + '.npz'))
        rc = run_f2f(['--db', shared_db, '--die', 'testdie',
                      '--arch', ARCH, fasm, '--npz', npz,
                      '--sparse'], monkeypatch)
        assert rc == 0
        return npz_bits(npz)

    # the shared physical bits (offsets 48 and 90 of frame 1): TA
    # defaults 48 but TB does not, TB defaults 90 but TA does not --
    # every-owner leaves both alone
    assert run([], 'e0.fasm') == set()
    # a feature sets its bit regardless of the other owner
    assert {(0x101, 1, 16)} == run(['TWO_X0Y0.SIT_X0Y0.F0'],
                                   'e1.fasm')
    assert {(0x101, 2, 26)} == run(['TWO_X1Y0.SIT_X0Y0.G0'],
                                   'e2.fasm')


def test_defaults_partial_watch(shared_db, tmp_path, monkeypatch,
                                capsys):
    """The G5-2 watch item is counted, never silent: the crossed
    defaults make two shared bits default for some owners only --
    every-owner blocks them while disassembly (any-owner) would
    document them without a feature line."""
    empty = write_fasm(tmp_path, ['# nothing'], 'p.fasm')
    rep = str(tmp_path / 'p.txt')
    rc = run_f2f(['--db', shared_db, '--die', 'testdie',
                  '--arch', ARCH, empty, '--sparse',
                  '--report', rep], monkeypatch)
    assert rc == 0
    line = ('2 shared bit(s) default for some owners only'
            ' -- every-owner blocks them')
    # no --frm/--npz: the frames own stdout, the summary is on stderr
    assert line in capsys.readouterr().err
    assert line in open(rep).read()
    # a feature that re-materializes the bit takes it out of the
    # loss class (F0 sets physical 48: partial drops to 1)
    fasm = write_fasm(tmp_path, ['TWO_X0Y0.SIT_X0Y0.F0'], 'p2.fasm')
    run_f2f(['--db', shared_db, '--die', 'testdie', '--arch', ARCH,
             fasm, '--sparse'], monkeypatch)
    assert '1 shared bit(s) default for some owners only' in \
        capsys.readouterr().err


# ------------------------------------------------- required/sidecar


def test_required_injection(tree, tmp_path, monkeypatch):
    """required_features injection: the per-die export file is
    auto-discovered in the die directory, --required overrides,
    --no-required disables."""
    die_dir = os.path.join(tree['dbdir'], 'testdie')
    req = os.path.join(die_dir, 'required_features.fasm')
    with open(req, 'w') as f:
        f.write('CLEL_L_X1Y0.SLICE_X0Y0.TYPE.SLICEM\n')
    empty = write_fasm(tmp_path, ['# zero design features'], 'e.fasm')
    order = tree['order']
    npz = str(tmp_path / 'req.npz')
    run_f2f(['--die', 'testdie', empty, '--npz', npz, '--sparse'],
            monkeypatch)
    assert npz_bits(npz) == {(order[30], 0, 1), (order[13], 0, 0),
                             (order[33], 0, 0)}
    npz2 = str(tmp_path / 'noreq.npz')
    run_f2f(['--die', 'testdie', empty, '--npz', npz2, '--sparse',
             '--no-required'], monkeypatch)
    assert npz_bits(npz2) == {(order[13], 0, 0), (order[33], 0, 0)}
    npz3 = str(tmp_path / 'exp.npz')
    other = str(tmp_path / 'other.fasm')
    with open(other, 'w') as f:
        f.write('CLEL_L_X0Y0.SLICE_X0Y0.TYPE.SLICEM\n')
    run_f2f(['--die', 'testdie', empty, '--required', other,
             '--npz', npz3, '--sparse'], monkeypatch)
    assert (order[10], 0, 1) in npz_bits(npz3)


def test_raw_bits_sidecar(tree, tmp_path, monkeypatch):
    """The raw-bits sidecar: a defaults-like layer below features --
    auto-discovered, applied, and a feature assignment beats it."""
    die_dir = os.path.join(tree['dbdir'], 'testdie')
    order = tree['order']
    side = os.path.join(die_dir, 'required_bits_testdie.txt')
    with open(side, 'w') as f:
        f.write('# unexplained baseline bits\n')
        f.write(f'0x{order[5]:08X} 0 1\n')     # an arbitrary bit
        f.write(f'0x{order[13]:08X} 0 11\n')   # 13_011: BYP's bit
    empty = write_fasm(tmp_path, ['# nothing'], 'e.fasm')
    npz = str(tmp_path / 'raw.npz')
    run_f2f(['--die', 'testdie', empty, '--npz', npz, '--sparse'],
            monkeypatch)
    bits = npz_bits(npz)
    assert (order[5], 0, 1) in bits          # the raw layer applies
    assert (order[13], 0, 11) in bits        # ... even on 13_011's spot
    # the feature that clears 13_011 beats the raw layer
    fasm = write_fasm(tmp_path, [
        'CLEL_L_X0Y0.SLICE_X0Y0.BFF.FFORLATCH=LATCH2'], 'f.fasm')
    npz2 = str(tmp_path / 'raw2.npz')
    run_f2f(['--die', 'testdie', fasm, '--npz', npz2, '--sparse'],
            monkeypatch)
    bits = npz_bits(npz2)
    assert (order[13], 0, 11) not in bits   # the feature's !-bit wins
    assert (order[8], 0, 20) in bits        # FFORLATCH2's own bit
    assert (order[5], 0, 1) in bits         # the raw layer survives


def full_frames(order, sets):
    """Every frame of the frame order (a full stream, as the die
    baseline must be for mkdb.Collector), the sets' bits placed."""
    frames = {f: [0] * WPF for f in order}
    for idx, ws in sets.items():
        fr = frames[order[idx]]
        for w, b in ws:
            fr[w] |= 1 << b
    return frames


def test_export_required_features(tree, tmp_path, monkeypatch,
                                  capsys):
    """The required_features export from the per-die baseline: the
    bits features explain become FASM lines, the bits no feature
    explains go to the raw-bits sidecar (honesty), and the G5-3
    accounting (required ∪ defaults ∪ sidecar vs the baseline) closes
    with residual 0."""
    order = tree['order']
    sets = {6: [(0, 1)], 13: [(0, 0), (0, 5), (0, 11)], 33: [(0, 0)]}
    baseline = tree['baseline']
    write_frames_bit(baseline, full_frames(order, sets))
    monkeypatch.setattr(sys, 'argv', ['export_required_features.py',
                                      '--die', 'testdie'])
    assert export_required_features.main() == 0
    out = capsys.readouterr().out
    assert 'baseline bits 5' in out
    assert 'sidecar 1' in out
    assert 'required_features.fasm lines 2' in out
    die_dir = os.path.join(tree['dbdir'], 'testdie')
    req = open(os.path.join(die_dir, 'required_features.fasm')).read()
    assert req.splitlines() == [
        'CLEL_L_X0Y0.A_OUT->A_OUT',
        'CLEL_L_X0Y0.SLICE_X0Y0.FFMUXB1.SP.BYP.OUT1']
    side = open(os.path.join(die_dir,
                             'required_bits_testdie.txt')).read()
    assert f'0x{order[13]:08X} 0 5' in side  # the unexplained bit
    # G5-3: assemble required + defaults + sidecar with ZERO design
    # features; the baseline is fully covered, residual 0
    empty = write_fasm(tmp_path, ['# zero features'], 'g3.fasm')
    rep = str(tmp_path / 'g3.txt')
    rc = run_f2f(['--die', 'testdie', empty, '--sparse',
                  '--baseline', baseline, '--report', rep],
                 monkeypatch)
    assert rc == 0
    text = open(rep).read()
    assert 'residual 0' in text
    assert 'covered 5' in text
    # and the residual accounting is honest when the sidecar is
    # withheld (the unexplained bit becomes residual)
    rep2 = str(tmp_path / 'g3b.txt')
    f2f_args = ['--die', 'testdie', empty, '--sparse',
                '--baseline', baseline, '--report', rep2,
                '--raw-bits', os.path.devnull]
    run_f2f(f2f_args, monkeypatch)
    assert 'residual 1' in open(rep2).read()


def test_baseline_check_library(tree, tmp_path, monkeypatch):
    """check_baseline directly: covered/residual on a frames dict."""
    order = tree['order']
    tiles = json.load(open(os.path.join(tree['dbdir'], 'testdie',
                                        'tilegrid.json')))
    grid = fasmnames.TileGrid(tiles)
    db = check.Database(tree['dbdir'])
    import designdata as DD
    die = dieslib.load()['testdie']
    fmap = fasmasm.FrameMap(tiles, ARCH, DD.DieFrames(die).frames)
    asm = fasmasm.Assembler(fmap, db, grid)
    frames, _rep = asm.frames(sparse=True)  # defaults only
    sets = {6: [(0, 1)], 13: [(0, 0), (0, 11)]}
    baseline = str(tmp_path / 'b.bit')
    write_frames_bit(baseline, frames_from_sets(order, sets))
    res = fasmasm.check_baseline(fmap, baseline, ARCH, frames)
    # covered: the defaults (13_000 x2); residual: 06_001 and 13_011
    assert res['n_base'] == 3
    assert res['n_residual'] == 2
    assert (order[6], 0, 1) in res['residual']
    assert (order[13], 0, 11) in res['residual']


# ----------------------------------------------------- output shapes


def test_frm_and_dense_sparse(tree, tmp_path, monkeypatch):
    """The .frm convention (0x<addr> + 93 comma-separated hex words,
    address order) and the dense/sparse pair."""
    fasm = write_fasm(tmp_path, [
        'CLEL_L_X0Y0.SLICE_X0Y0.FFMUXB1.SP.BYP.OUT1'])
    frm = str(tmp_path / 'out.frm')
    run_f2f(['--die', 'testdie', fasm, '--frm', frm], monkeypatch)
    lines = open(frm).read().splitlines()
    order = tree['order']
    assert len(lines) == 40  # dense: every frame of the frame order
    for line in lines:
        addr, _, words = line.partition(' ')
        assert re.match(r'^0x[0-9A-F]{8}$', addr)
        ws = words.split(',')
        assert len(ws) == WPF
        assert all(re.match(r'^0x[0-9A-F]{8}$', w) for w in ws)
    addrs = [int(l.partition(' ')[0], 16) for l in lines]
    assert addrs == sorted(addrs)
    byp = [l for l in lines if l.startswith(f'0x{order[13]:08X} ')][0]
    words = [int(w, 16) for w in byp.partition(' ')[2].split(',')]
    assert words[0] == (1 << 11) | (1 << 0)  # BYP + default
    # sparse: only the frames with set bits (BYP + default on tile0's
    # frame 13, the default on tile1's frame 33)
    frm2 = str(tmp_path / 'sparse.frm')
    run_f2f(['--die', 'testdie', fasm, '--frm', frm2, '--sparse'],
            monkeypatch)
    lines2 = open(frm2).read().splitlines()
    assert len(lines2) == 2


def test_npz_bits_npz_shape(tree, tmp_path, monkeypatch):
    """The .npz is the bits.npz design-directory shape (far/word/bit),
    readable back through designdata.load_bits + the decode engine."""
    fasm = write_fasm(tmp_path, [
        'CLEL_L_X0Y0.SLICE_X0Y0.FFMUXB1.SP.BYP.OUT1'])
    designs = tmp_path / 'designs'
    (designs / 's1').mkdir(parents=True)
    npz = str(designs / 's1' / 'bits.npz')
    run_f2f(['--die', 'testdie', fasm, '--npz', npz, '--sparse'],
            monkeypatch)
    z = np.load(npz)
    assert set(z.files) == {'far', 'word', 'bit'}
    assert z['far'].dtype == np.uint32
    # the design directory feeds back through check.py's input plumbing
    fasm2 = str(tmp_path / 'back.fasm')
    run_b2f(['--die', 'testdie', '--designs', str(designs),
             '--fasm', fasm2], monkeypatch)
    assert open(fasm2).read().splitlines() == [
        'CLEL_L_X0Y0.SLICE_X0Y0.FFMUXB1.SP.BYP.OUT1']


def test_filters(tree, tmp_path, monkeypatch):
    """The line filters (bit2fasm's reading-filter semantics): dropped
    lines are counted in the report, defaults still materialize."""
    fasm = write_fasm(tmp_path, [
        'CLEL_L_X0Y0.SLICE_X0Y0.FFMUXB1.SP.BYP.OUT1',
        'CLEL_L_X1Y0.SLICE_X0Y0.FFMUXB1.SP.D5.OUT1'])
    order = tree['order']
    npz = str(tmp_path / 'f1.npz')
    rep = str(tmp_path / 'f1.txt')
    run_f2f(['--die', 'testdie', fasm, '--npz', npz, '--sparse',
             '--tile-type', 'CLEM', '--report', rep], monkeypatch)
    assert npz_bits(npz) == {(order[13], 0, 0), (order[33], 0, 0)}
    assert 'dropped 2' in open(rep).read()
    npz2 = str(tmp_path / 'f2.npz')
    run_f2f(['--die', 'testdie', fasm, '--npz', npz2, '--sparse',
             '--roi-x1', '0', '--roi-x2', '0', '--roi-y1', '0',
             '--roi-y2', '0'], monkeypatch)
    # tile1 (X1Y0) is outside the box: its D5 line drops, tile0's BYP
    # stays; both tiles' defaults materialize
    assert npz_bits(npz2) == {(order[13], 0, 0), (order[13], 0, 11),
                              (order[33], 0, 0)}
    # the roi flags are an all-or-nothing group
    with pytest.raises(SystemExit):
        run_f2f(['--die', 'testdie', fasm, '--roi-x1', '0'],
                monkeypatch)


def test_site_inventory_warning(tree, tmp_path, monkeypatch, capsys):
    """Spec 7-Q5: a site key the inventory does not know is a WARNING
    -- the assembly proceeds and the bits land."""
    tiles = json.load(open(os.path.join(tree['dbdir'], 'testdie',
                                        'tilegrid.json')))
    grid = fasmnames.TileGrid(tiles)
    db = check.Database(tree['dbdir'])
    import designdata as DD
    die = dieslib.load()['testdie']
    fmap = fasmasm.FrameMap(tiles, ARCH, DD.DieFrames(die).frames)
    asm = fasmasm.Assembler(fmap, db, grid)
    lines = fasmasm.read_fasm_file(write_fasm(
        tmp_path, ['CLEL_L_X0Y0.SLICE_X0Y0.FFMUXB1.SP.BYP.OUT1']))
    asm.run(lines, site_inventory=lambda tt: [])  # a narrow inventory
    assert len(asm.site_warnings) == 1
    assert 'SLICE_X0Y0' in asm.site_warnings[0]
    frames, rep = asm.frames(sparse=True)  # no failure
    assert rep['warnings'] == 1
    # the full inventory (segbits-exercised) stays quiet
    asm2 = fasmasm.Assembler(fmap, db, grid)
    asm2.run(lines, site_inventory=lambda tt: fasmnames
             .site_key_inventory(tree['dbdir'], tt))
    assert asm2.site_warnings == []


def test_published_mode(tree, tmp_path, monkeypatch):
    """Published-DB mode (--db at a checkout shape): the frame order
    is synthesized from the region bases; FARs come out base+j."""
    root = tmp_path / 'pubdb'
    (root / 'testdie').mkdir(parents=True)
    (root / 'segbits_clel_l.db').write_text(
        'CLEL_L.SLICE_X0Y0.FFMUXB1.SP.BYP.OUT1 13_011\n')
    (root / 'defaults_clel_l.db').write_text(DEFAULTS_DB)
    base = 0x00000500
    (root / 'testdie' / 'tilegrid.json').write_text(json.dumps({
        'CLEL_L_X0Y0': {
            'type': 'CLEL_L', 'gx': 10, 'gy': 20,
            'bits': [{'base': f'{base:08X}', 'block': 0, 'col': 5,
                      'frames': 20, 'half': 0, 'row': 0, 'offset': 0,
                      'nbits': 48}]}}))
    monkeypatch.setattr(dieslib, 'META', str(tmp_path / 'no-meta'))
    fasm = write_fasm(tmp_path, [
        'CLEL_L_X0Y0.SLICE_X0Y0.FFMUXB1.SP.BYP.OUT1'])
    npz = str(tmp_path / 'pub.npz')
    rc = run_f2f(['--db', str(root), '--die', 'testdie',
                  '--arch', ARCH, fasm, '--npz', npz,
                  '--sparse'], monkeypatch)
    assert rc == 0
    assert npz_bits(npz) == {(base + 13, 0, 11), (base + 13, 0, 0)}


@pytest.fixture
def combo(tmp_path, monkeypatch):
    """The combined round-trip tree (review gap 8): a multi-region
    type (BM with segbits_bm.db + segbits_bm.1.db), the DB's [i]=0
    name shape, and a cross-type shared frame column (SA/SB slicing
    one base) with CONSISTENT defaults on the shared bit (the
    every-owner rule materializes it) -- the realistic DB shape in
    one die."""
    build = tmp_path / 'build'
    meta = build / 'meta'
    (meta / 'tiles').mkdir(parents=True)
    (meta / 'base' / 'combo').mkdir(parents=True)
    (meta / 'die_groups.json').write_text(json.dumps([{
        'arch': 'kintexuplus',
        'devices': [{'device': 'combo', 'part': PART}]}]))
    (meta / 'parts.txt').write_text('')
    (meta / 'tiles' / 'combo.tsv').write_text(
        'tile CL_X0Y0 CL 10 20 CR0 -\n'
        'tile CL_X1Y0 CL 11 20 CR0 -\n'
        'tile BM_X0Y0 BM 12 20 CR0 -\n'
        'tile SH_X0Y1 SA 13 20 CR0 -\n'
        'tile SH_X1Y1 SB 14 20 CR0 -\n')
    baseline = str(meta / 'base' / 'combo' / 'baseline_crc.bit')
    build_bit_file(baseline, nframes=60)
    _id, _fr, order = bitstream.frames_explicit(baseline, ARCH)
    dbdir = build / 'db' / 'UltraScalePlus'
    (dbdir / 'combo').mkdir(parents=True)

    def reg(base, off, n, frames=4):
        return {'base': f'{base:08X}', 'block': 0, 'col': 100,
                'frames': frames, 'half': 0, 'row': 0, 'offset': off,
                'nbits': n}

    (dbdir / 'combo' / 'tilegrid.json').write_text(json.dumps({
        'CL_X0Y0': {'type': 'CL', 'gx': 10, 'gy': 20,
                    'bits': [reg(order[0], 0, 48, 20)]},
        'CL_X1Y0': {'type': 'CL', 'gx': 11, 'gy': 20,
                    'bits': [reg(order[20], 0, 48, 20)]},
        'BM_X0Y0': {'type': 'BM', 'gx': 12, 'gy': 20,
                    'bits': [reg(order[40], 0, 48),
                             reg(order[40], 48, 48)]},
        'SH_X0Y1': {'type': 'SA', 'gx': 13, 'gy': 20,
                    'bits': [reg(order[50], 0, 96)]},
        'SH_X1Y1': {'type': 'SB', 'gx': 14, 'gy': 20,
                    'bits': [reg(order[50], 48, 48)]},
    }))
    (dbdir / 'segbits_cl.db').write_text('\n'.join([
        'CL.SLICE_X0Y0.CFG.REG[3]=0 07_002',
        'CL.A_OUT->A_OUT 06_001',
    ]) + '\n')
    (dbdir / 'defaults_cl.db').write_text('13_000\n')
    (dbdir / 'segbits_bm.db').write_text(
        'BM.RAMB18_X0Y0.BEL.A0 01_003\n')
    (dbdir / 'segbits_bm.1.db').write_text(
        'BM.RAMB18_X0Y0.BEL.B1 01_007\n')
    (dbdir / 'segbits_sa.db').write_text('SA.SIT.F0 01_050\n')
    (dbdir / 'defaults_sa.db').write_text('01_048\n')
    # SB's relative 01_000 IS SA's relative 01_048: the same physical
    # bit (frame 1, offset 48) -- consistent shared defaults, so the
    # every-owner rule materializes it and the watch item stays quiet
    (dbdir / 'defaults_sb.db').write_text('01_000\n')
    monkeypatch.setattr(dieslib, 'META', str(meta))
    monkeypatch.setattr(dieslib, 'DB', str(build / 'db'))
    return dict(dbdir=str(dbdir), order=order, baseline=baseline)


def test_combined_round_trip(combo, tmp_path, monkeypatch):
    """Review gap 8: shared-region + [i]=0 + multi-region
    (segbits_bm.1.db) through ONE bit2fasm -> fasm2frames identity --
    the combination is the realistic DB shape."""
    order = combo['order']
    sets = {
        6: [(0, 1)],            # CL pip 06_001
        7: [(0, 2)],            # CL [i]=0 feature 07_002
        13: [(0, 0)],           # CL default 13_000
        33: [(0, 0)],           # CL_X1Y0 default
        41: [(0, 3), (1, 23)],  # BM r0 A0 (01_003) + r1 B1 (phys 55)
        51: [(1, 16), (1, 18)],  # shared default phys 48 + F0 phys 50
    }
    design = str(tmp_path / 'combo.bit')
    write_frames_bit(design, frames_from_sets(order, sets))
    fasm = str(tmp_path / 'combo.fasm')
    rc = run_b2f(['--die', 'combo', '--bit', design,
                  '--fasm', fasm], monkeypatch)
    assert rc == 0
    assert open(fasm).read().splitlines() == [
        'BM_X0Y0.RAMB18_X0Y0.BEL.A0',
        'BM_X0Y0.RAMB18_X0Y0.BEL.B1',
        'CL_X0Y0.A_OUT->A_OUT',
        'CL_X0Y0.SLICE_X0Y0.CFG.REG[3]=0',
        'SH_X0Y1.SIT.F0',
    ]
    npz = str(tmp_path / 'combo.npz')
    rep = str(tmp_path / 'combo.txt')
    rc = run_f2f(['--die', 'combo', fasm, '--npz', npz,
                  '--sparse', '--census', '--report', rep],
                 monkeypatch)
    assert rc == 0
    assert npz_bits(npz) == design_bits(design)
    text = open(rep).read()
    assert 'census: missing 0 extra 0 (pass: 0/0)' in text
    # the shared default (phys 48, both owners list it) materializes;
    # the watch item stays quiet on the consistent fixture
    assert 'default for some owners only' not in text


def test_sidecar_out_of_coverage(tree, tmp_path, monkeypatch, capsys):
    """Findings 1/9: sidecar locations outside every region -- a far
    not in the frame order (phantom) and an in-order frame with an
    offset no region window covers (gap) -- are WRITTEN as-is (the
    sidecar is the only layer that can carry tileless-row baseline
    bits, and G5-3 needs them for residual 0) and REPORTED with
    counts + examples, never silent."""
    order = tree['order']
    die_dir = os.path.join(tree['dbdir'], 'testdie')
    side = os.path.join(die_dir, 'required_bits_testdie.txt')
    with open(side, 'w') as f:
        f.write('0x70000000 3 7\n')         # phantom frame
        f.write(f'0x{order[6]:08X} 5 3\n')  # gap: offset 163, the
        # regions cover offsets 0..47 only
    empty = write_fasm(tmp_path, ['# nothing'], 'oob.fasm')
    npz = str(tmp_path / 'oob.npz')
    rep = str(tmp_path / 'oob.txt')
    rc = run_f2f(['--die', 'testdie', empty, '--npz', npz,
                  '--sparse', '--census', '--report', rep],
                 monkeypatch)
    assert rc == 0
    bits = npz_bits(npz)
    assert (0x70000000, 3, 7) in bits   # written as-is
    assert (order[6], 5, 3) in bits
    text = open(rep).read()
    out = capsys.readouterr().out
    for hay in (text, out):
        assert '2 sidecar bit(s) outside every tile region' in hay
        assert '1 phantom frame, 1 gap' in hay
        assert '70000000:3:7:phantom' in hay
    # the per-region census stays exact (these bits belong to no
    # region), and the defaults still materialize
    assert 'census: missing 0 extra 0 (pass: 0/0)' in text
    assert bits >= {(order[13], 0, 0), (order[33], 0, 0)}


def test_missing_input_errors(tree, tmp_path, monkeypatch):
    """Finding 6: missing input files are clean CLI errors in the
    repo's SystemExit('error: ...') convention, not tracebacks."""
    fasm = write_fasm(
        tmp_path, ['CLEL_L_X0Y0.SLICE_X0Y0.TYPE.SLICEM'])
    with pytest.raises(SystemExit, match='input FASM not found'):
        run_f2f(['--die', 'testdie', str(tmp_path / 'nope.fasm')],
                monkeypatch)
    with pytest.raises(SystemExit,
                   match='required features not found'):
        run_f2f(['--die', 'testdie', fasm, '--required',
                 str(tmp_path / 'no.fasm')], monkeypatch)
    with pytest.raises(SystemExit,
                   match='raw-bits sidecar not found'):
        run_f2f(['--die', 'testdie', fasm, '--raw-bits',
                 str(tmp_path / 'no.txt')], monkeypatch)
    with pytest.raises(SystemExit, match='baseline not found'):
        run_f2f(['--die', 'testdie', fasm, '--baseline',
                 str(tmp_path / 'no.bit')], monkeypatch)
    # the export: no baseline -> clean error (the build tree's
    # baseline_crc.bit is the only source)
    os.remove(tree['baseline'])
    monkeypatch.setattr(sys, 'argv', ['export_required_features.py',
                                      '--die', 'testdie'])
    with pytest.raises(SystemExit, match='no baseline'):
        export_required_features.main()


# ---------------------------------------------------------- real DB


@pytest.mark.skipif(not os.path.isdir(REAL_DB),
                    reason='prjuray-db-ultrascaleplus checkout not '
                           'present')
def test_real_db_assembly(tmp_path, monkeypatch):
    """The published checkout: real CLEL_R feature lines assemble to
    the positions their segbits/defaults name (D5 13_011 and
    INIT[11] 08_013 of CLEL_R_X0Y0, base 0x500; the type's defaults
    on an untouched tile), in published-DB mode."""
    db = check.Database(REAL_DB)
    tiles = json.load(open(os.path.join(REAL_DB, 'xcku3p',
                                        'tilegrid.json')))
    grid = fasmnames.TileGrid(tiles)
    entry = grid.entry('CLEL_R_X0Y0')
    assert entry['type'] == 'CLEL_R'
    base = int(entry['bits'][0]['base'], 16)
    assert base == 0x500
    other = grid.instances_of('CLEL_R')[1]
    obase = int(grid.entry(other)['bits'][0]['base'], 16)
    fasm = write_fasm(tmp_path, [
        'CLEL_R_X0Y0.SLICE_X0Y0.FFMUXB1.SP.D5.OUT1',
        'CLEL_R_X0Y0.SLICE_X0Y0.A5LUT.INIT[11]'])
    npz = str(tmp_path / 'real.npz')
    rc = run_f2f(['--db', REAL_DB, '--die', 'xcku3p',
                  '--arch', ARCH, fasm, '--npz', npz,
                  '--sparse'], monkeypatch)
    assert rc == 0
    bits = npz_bits(npz)
    assert {(base + 13, 0, 11),   # FFMUXB1.SP.D5.OUT1 13_011
            (base + 8, 0, 13),    # A5LUT.INIT[11] 08_013
            (base, 0, 0),         # the type's default 00_000, touched
            (obase, 0, 0),        # ... and on an untouched CLE_R tile
            (obase + 4, 0, 8)} <= bits  # default 04_008