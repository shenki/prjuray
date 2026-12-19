#!/usr/bin/env python3
# Copyright 2020-2026 F4PGA Authors
# SPDX-License-Identifier: Apache-2.0
"""Tests for bit2fasm (generic/python/bit2fasm.py), the disassembly
direction of the FASM naming layer.

Vivado-free: synthetic UltraScale+ bitstreams in the conftest builder's
packet format (build_words / build_bit_file of tests/conftest.py, with
caller-chosen frame contents), synthetic check.py trees and database
directories (the test_muxgroups.py check_tree / dbdir fixture
patterns).  Covered: the exact feature set + unknown-bit annotations of
a multi-tile design, the --skip-defaults accounting rule (default bits
out of the set count, features never omitted), the --standard escaped
view, the --tile-type / --roi reading filters, the design-directory
input, published-DB mode (PublishedCollector), the report's equivalence
with check.py's own numbers on the same input, and the disassembly
identity (every decoded feature's bits are set in the input).  Real-DB
mode: any .bit passed via URAY_BIT2FASM_BIT (skipped when none).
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
import fasmnames
from conftest import (BIT_PREFIX, NOOP, SYNC, _tlv, build_bit_file, t1,
                      t2)

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REAL_DB = os.path.join(REPO_ROOT, 'database', 'prjuray-db-ultrascaleplus')

ARCH = 'UltraScalePlus'
WPF = bitstream.ARCHES[ARCH]['words']
PART = 'xcku3p-sfvc784-1-e'

# The synthetic CLEL_L segbits: every dirty class of the measured
# vocabulary split ('=' / '->' / '&'), a clean mux input and a site-in-
# use feature, plus a default bit of the type.
CLEL_L_DB = '\n'.join([
    'CLEL_L.SLICE_X0Y0.FFMUXB1.SP.BYP.OUT1 13_011',
    'CLEL_L.SLICE_X0Y0.FFMUXB1.SP.D5.OUT1 14_011',
    'CLEL_L.SLICE_X0Y0.BANK.VCCO=3.3 09_005',
    'CLEL_L.SLICE_X0Y0.TYPE.SLICEM 10_001',
    'CLEL_L.A_OUT->A_OUT 06_001',
    'CLEL_L.SLICE_X0Y0.OUTMUXA.SP.CY.OUT&SLICE_X0Y0.AFF.FFORLATCH='
    'LATCH 08_019',
]) + '\n'
DEFAULTS_DB = '13_000\n'

# The base design's set bits, as {frame-list index: [(word, bit)]}:
# tile0 (CLEL_L_X0Y0, region frames order[0..19]): the pip 06_001,
# VCCO 09_005, TYPE 10_001, BYP 13_011, the default bit 13_000 and an
# unknown bit 13_005; tile1 (CLEL_L_X1Y0, region frames order[20..39]):
# frame 14 of its region -> D5 14_011.
BASE_SETS = {
    6: [(0, 1)],
    9: [(0, 5)],
    10: [(0, 1)],
    13: [(0, 0), (0, 5), (0, 11)],
    34: [(0, 11)],
}

BASE_FASM = [
    'CLEL_L_X0Y0.A_OUT->A_OUT',
    'CLEL_L_X0Y0.SLICE_X0Y0.BANK.VCCO=3.3',
    'CLEL_L_X0Y0.SLICE_X0Y0.FFMUXB1.SP.BYP.OUT1',
    'CLEL_L_X0Y0.SLICE_X0Y0.TYPE.SLICEM',
    'CLEL_L_X1Y0.SLICE_X0Y0.FFMUXB1.SP.D5.OUT1',
    '{unknown_bit="CLEL_L_X0Y0.13_005"}',
]


def write_frames_bit(path, frames, part=PART, design='synthetic-test'):
    """A .bit in the conftest builder's packet format with the
    caller's frame contents: per frame FAR, WCFG-less FDRI, FAR (the
    explicit form frames_explicit reads), then DESYNC.  CRCs are not
    part of the read path (check.py / bitstream.py never verify)."""
    words = [NOOP, NOOP]
    for far, frame in frames.items():
        words += [t1(bitstream.REG_FAR, 2, 1), far,
                  t1(bitstream.REG_FDRI, 2, 0), t2(2, WPF)]
        words += frame
        words += [t1(bitstream.REG_FAR, 2, 1), far]
    words += [t1(bitstream.REG_CMD, 2, 1), 0xd]
    preamble = ([0xFFFFFFFF] * 16 + [0x000000BB, 0x11220044]
                + [0xFFFFFFFF] * 2)
    payload = np.array(preamble + [SYNC] + words,
                       dtype='>u4').tobytes()
    header = BIT_PREFIX
    header += _tlv(b'a', design.encode() + b'\x00')
    header += _tlv(b'b', part.encode() + b'\x00')
    header += _tlv(b'c', b'12-17-2026')
    header += _tlv(b'd', b'14:00:00')
    header += b'e' + len(payload).to_bytes(4, 'big') + payload
    with open(path, 'wb') as f:
        f.write(header)


def frames_from_sets(order, sets):
    """{frame-list index: [(word, bit)]} -> {FAR: frame words}."""
    frames = {}
    for idx in sorted(sets):
        frame = [0] * WPF
        for w, b in sets[idx]:
            frame[w] |= 1 << b
        frames[order[idx]] = frame
    return frames


def full_stream(order, sets):
    """The full-frame bitstream published-DB mode needs: EVERY frame in
    the device order (as Vivado writes), the sets' bits placed -- the
    stream's own order indexes the frames, so gaps would shift the
    region-relative codes."""
    frames = {}
    for idx in range(len(order)):
        frame = [0] * WPF
        for w, b in sets.get(idx, ()):
            frame[w] |= 1 << b
        frames[order[idx]] = frame
    return frames


@pytest.fixture
def tree(tmp_path, monkeypatch):
    """A synthetic check.py tree (the test_muxgroups check_tree
    pattern): die 'testdie' (kintexuplus -> UltraScalePlus), two CLEL_L
    tiles (X0Y0 / X1Y0) each owning 20 frames x 48 bits, the dirty-class
    segbits above, one default bit, a 40-frame baseline."""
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
    return dict(dbdir=str(dbdir), order=order)


def run_main(argv, monkeypatch):
    monkeypatch.setattr(sys, 'argv', ['bit2fasm.py'] + argv)
    return bit2fasm.main()


@pytest.fixture
def design_bit(tmp_path, tree):
    """The base design's .bit (BASE_SETS)."""
    path = str(tmp_path / 'design.bit')
    write_frames_bit(path, frames_from_sets(tree['order'], BASE_SETS))
    return path


def test_fasm_exact_set(tree, design_bit, tmp_path, monkeypatch,
                        capsys):
    """The multi-tile design disassembles to the exact canonical
    feature set, with the unknown bit as a prjxray-style annotation
    line (the refactor's tile-instance granularity)."""
    out = str(tmp_path / 'out.fasm')
    rc = run_main(['--die', 'testdie', '--bit', design_bit,
                   '--fasm', out], monkeypatch)
    assert rc == 0
    assert open(out).read().splitlines() == BASE_FASM
    outerr = capsys.readouterr().out
    # check.py's summary line for the same input (same engine)
    assert re.search(r'set 7 unowned 0 undocumented 1 bits 1 '
                     r'baseline_in_tileless_rows 0', outerr)


def test_stdout_default(tree, design_bit, monkeypatch, capsys):
    """Without --fasm the canonical text goes to stdout."""
    run_main(['--die', 'testdie', '--bit', design_bit], monkeypatch)
    cap = capsys.readouterr()
    # stdout is the FASM text alone (a redirect is a readable FASM
    # file); the summary line goes to stderr
    assert cap.out == '\n'.join(BASE_FASM) + '\n'
    assert 'undocumented 1' in cap.err


def test_skip_defaults(tree, design_bit, tmp_path, monkeypatch):
    """The issue #24 view's precise rule: default bits leave the set
    accounting (7 -> 6, default_bits 1), features are never omitted --
    the FASM text is unchanged."""
    out = str(tmp_path / 'out.fasm')
    rep = str(tmp_path / 'report.txt')
    run_main(['--die', 'testdie', '--bit', design_bit, '--fasm', out,
              '--report', rep, '--skip-defaults'], monkeypatch)
    assert open(out).read().splitlines() == BASE_FASM
    text = open(rep).read()
    assert 'set 6' in text and 'default_bits 1' in text


def test_standard_view(tree, design_bit, tmp_path, monkeypatch):
    """--standard escapes the dirty names (the token map); the clean
    subset and the annotation lines are untouched."""
    out = str(tmp_path / 'out.fasm')
    run_main(['--die', 'testdie', '--bit', design_bit, '--fasm', out,
              '--standard'], monkeypatch)
    assert open(out).read().splitlines() == [
        'CLEL_L_X0Y0.A_OUT_TOS_A_OUT',
        'CLEL_L_X0Y0.SLICE_X0Y0.BANK.VCCO_EQS_3_DOT_3',
        'CLEL_L_X0Y0.SLICE_X0Y0.FFMUXB1.SP.BYP.OUT1',
        'CLEL_L_X0Y0.SLICE_X0Y0.TYPE.SLICEM',
        'CLEL_L_X1Y0.SLICE_X0Y0.FFMUXB1.SP.D5.OUT1',
        '{unknown_bit="CLEL_L_X0Y0.13_005"}',
    ]


def test_tile_type_filter(tree, design_bit, tmp_path, monkeypatch):
    out = str(tmp_path / 'out.fasm')
    run_main(['--die', 'testdie', '--bit', design_bit, '--fasm', out,
              '--tile-type', 'CLEM'], monkeypatch)
    assert open(out).read() == ''
    out2 = str(tmp_path / 'out2.fasm')
    run_main(['--die', 'testdie', '--bit', design_bit, '--fasm', out2,
              '--tile-type', '^CLEL_L$'], monkeypatch)
    assert open(out2).read().splitlines() == BASE_FASM


def test_roi_filter(tree, design_bit, tmp_path, monkeypatch):
    """The ROI reading filter keeps the tiles whose NAME coordinates
    lie in the box (frame-set restriction for reading; assembly is 5C).
    Tile1 is X1Y0 -> outside a 0..0 box."""
    out = str(tmp_path / 'out.fasm')
    run_main(['--die', 'testdie', '--bit', design_bit, '--fasm', out,
              '--roi-x1', '0', '--roi-x2', '0', '--roi-y1', '0',
              '--roi-y2', '0'], monkeypatch)
    # tile1 (X1Y0) and its line are outside the box; tile0's unknown
    # annotation stays
    assert open(out).read().splitlines() == \
        BASE_FASM[:4] + BASE_FASM[5:]
    # the four ROI flags are an all-or-nothing group
    with pytest.raises(SystemExit):
        run_main(['--die', 'testdie', '--bit', design_bit, '--fasm',
                  str(tmp_path / 'x.fasm'), '--roi-x1', '0'],
                 monkeypatch)


def test_report_matches_check_py(tree, design_bit, tmp_path, monkeypatch,
                                 capsys):
    """Equivalence (the check.py --ref pattern): the same synthetic
    input through check.py and bit2fasm reports the same numbers --
    same decode engine, same accounting."""
    import check as checkmod
    rep = str(tmp_path / 'report.txt')
    monkeypatch.setattr(sys, 'argv', [
        'check.py', '--die', 'testdie', '--bit', design_bit])
    checkmod.main()
    check_line = [l for l in capsys.readouterr().out.splitlines()
                  if ' unowned ' in l][0]
    capsys.readouterr()
    monkeypatch.setattr(sys, 'argv', [
        'bit2fasm.py', '--die', 'testdie', '--bit', design_bit,
        '--report', rep])
    bit2fasm.main()
    capsys.readouterr()
    text = open(rep).read()
    assert check_line in text
    # and the per-tile-type section carries the type's numbers
    assert 'CLEL_L: 1 (1 distinct)' in text
    assert 'CLEL_L: set 7 features 5 undocumented 1' in text


def test_design_dir_input(tree, tmp_path, monkeypatch):
    """--designs: run_designs.py-style directories (bits.npz), the
    check.py input plumbing."""
    designs = tmp_path / 'designs'
    (designs / 's1').mkdir(parents=True)
    order = tree['order']
    np.savez(str(designs / 's1' / 'bits.npz'),
             far=np.array([order[13]], dtype=np.uint32),
             word=np.array([0], dtype=np.uint32),
             bit=np.array([11], dtype=np.uint32))
    out = str(tmp_path / 'out.fasm')
    rc = run_main(['--die', 'testdie', '--designs',
                   str(designs), '--fasm', out], monkeypatch)
    assert rc == 0
    assert open(out).read().splitlines() == [
        'CLEL_L_X0Y0.SLICE_X0Y0.FFMUXB1.SP.BYP.OUT1']


def test_multiple_inputs_named_files(tree, design_bit, tmp_path,
                                     monkeypatch):
    """Several inputs: --fasm becomes a stem, one file per input."""
    designs = tmp_path / 'designs'
    (designs / 's1').mkdir(parents=True)
    order = tree['order']
    np.savez(str(designs / 's1' / 'bits.npz'),
             far=np.array([order[13]], dtype=np.uint32),
             word=np.array([0], dtype=np.uint32),
             bit=np.array([11], dtype=np.uint32))
    base = str(tmp_path / 'all.fasm')
    run_main(['--die', 'testdie', '--bit', design_bit,
              '--designs', str(designs), '--fasm', base], monkeypatch)
    assert os.path.exists(os.path.splitext(base)[0] + '.s1.fasm')
    assert os.path.exists(os.path.splitext(base)[0]
                          + '.design.bit.fasm')


def test_same_basename_outputs_disambiguated(tree, tmp_path,
                                             monkeypatch):
    """Two inputs with the same basename under different directories
    get distinct output files (the parent name disambiguates; without
    it, one would silently overwrite the other)."""
    d1 = tmp_path / 'dir1'
    d2 = tmp_path / 'dir2'
    d1.mkdir()
    d2.mkdir()
    b1 = str(d1 / 'design.bit')
    b2 = str(d2 / 'design.bit')
    write_frames_bit(b1, frames_from_sets(tree['order'], BASE_SETS))
    write_frames_bit(b2, frames_from_sets(tree['order'],
                                          {6: [(0, 1)]}))
    base = str(tmp_path / 'all.fasm')
    run_main(['--die', 'testdie', '--bit', b1, '--bit', b2,
              '--fasm', base], monkeypatch)
    assert os.path.exists(
        str(tmp_path / 'all.dir1.design.bit.fasm'))
    assert os.path.exists(
        str(tmp_path / 'all.dir2.design.bit.fasm'))


def test_muxgroups_violation_and_clean(tree, design_bit, tmp_path,
                                       monkeypatch, capsys):
    """The --muxgroups pass-through over bit2fasm's own decoded lines:
    the base design (BYP on tile0, D5 on tile1 -- one input per site
    instance) is clean and exits 0; a design setting BOTH inputs of
    SLICE.FFMUXB1.OUT1 on ONE site instance violates, exits 1 (check.
    py's semantics -- semantic errors fail, undocumented bits stay
    reported-not-failed), with the bounded list on stdout and the full
    list in the report."""
    import muxgroups as mg
    muxdir = tmp_path / 'muxg'
    muxdir.mkdir()
    doc, _ = mg.group_type('CLEL_L',
                           mg.load_type(tree['dbdir'], 'CLEL_L'))
    assert 'SLICE.FFMUXB1.OUT1' in doc['muxes']
    mg.write_json(str(muxdir / 'muxgroup_CLEL_L.json'), doc)
    # clean: two tiles, one input each
    out = str(tmp_path / 'clean.fasm')
    rep = str(tmp_path / 'clean.txt')
    rc = run_main(['--die', 'testdie', '--bit', design_bit, '--fasm',
                   out, '--muxgroups', str(muxdir), '--report', rep],
                  monkeypatch)
    assert rc == 0
    assert 'mux group violation' not in capsys.readouterr().out
    # violation: BYP (13_011) AND D5 (14_011) on tile0's one instance
    bad = str(tmp_path / 'bad.bit')
    sets = dict(BASE_SETS)
    sets[14] = [(0, 11)]
    write_frames_bit(bad, frames_from_sets(tree['order'], sets))
    out2 = str(tmp_path / 'bad.fasm')
    rep2 = str(tmp_path / 'bad.txt')
    rc = run_main(['--die', 'testdie', '--bit', bad, '--fasm', out2,
                   '--muxgroups', str(muxdir), '--report', rep2],
                  monkeypatch)
    assert rc == 1
    outtxt = capsys.readouterr().out
    assert '1 mux group violation(s)' in outtxt
    assert 'CLEL_L_X0Y0 SLICE_X0Y0' in outtxt
    assert 'SLICE.FFMUXB1.OUT1' in outtxt
    assert 'BYP' in outtxt and 'D5' in outtxt
    assert 'CLEL_L_X0Y0.SLICE_X0Y0.FFMUXB1.SP.BYP.OUT1' in \
        open(out2).read()
    text = open(rep2).read()
    assert 'mux group violations: 1' in text
    assert 'CLEL_L_X0Y0 SLICE_X0Y0' in text
    # the FASM text itself is unfiltered by the violation (a decode,
    # not a gate on emission)
    assert len(open(out2).read().splitlines()) == \
        len(BASE_FASM) + 1  # + the D5 line on tile0


def test_disassembly_identity(tree, design_bit, tmp_path, monkeypatch):
    """frames -> FASM -> (re-resolve): every decoded feature line's DB
    key exists and every bit of that feature is set in the input -- the
    5A half of the round-trip identity (the frames direction needs 5B's
    fasm2frames; spec 6-V1)."""
    import mkdb
    out = str(tmp_path / 'id.fasm')
    run_main(['--die', 'testdie', '--bit', design_bit, '--fasm', out],
             monkeypatch)
    lines = open(out).read().splitlines()
    grid = fasmnames.TileGrid.load(
        os.path.join(tree['dbdir'], 'testdie', 'tilegrid.json'))
    db = check.Database(tree['dbdir'])
    names = fasmnames.feature_names(db, 'CLEL_L')
    # the design's set bits as (tile instance, relative bit name)
    die = dieslib.load()['testdie']
    tg = json.load(open(os.path.join(tree['dbdir'], 'testdie',
                                     'tilegrid.json')))
    col = mkdb.Collector(die, tg)
    _id, frames, _order = bitstream.frames_explicit(design_bit, ARCH)
    ids = np.sort(col.df.bit_ids(*bitstream.set_bits(frames, ARCH)))
    pos, reg, code = col.rmap.pairs(ids)
    set_pairs = {(col.regions[r][0], n) for r, n
                 in zip(reg.tolist(), col.rmap.names(code.tolist()))}
    n_feat = 0
    for line in lines:
        if line.startswith('{'):
            continue
        inst, tail = fasmnames.split_feature(line)
        tt, ok = fasmnames.resolve(inst, tail, grid, db, names)
        assert ok, line
        # every bit of the feature is set in this input, in the
        # line's tile's region
        bits = next(f[1] for f in db.get(tt, 0)[0]
                    if f[0] == f'{tt}.{tail}')
        for b in bits:
            assert (inst, b) in set_pairs, (line, b)
        n_feat += 1
    assert n_feat == 5
    # and the text re-parses to itself (canonical round-trip)
    assert '\n'.join(fasmnames.canonical_lines(
        fasmnames.emit_line(fasmnames.parse_line(l)) for l in lines)) \
        == '\n'.join(lines)


# ------------------------------------------------- published-DB mode

# A xcku3p-CLEL_R-shaped region base: block 0, row 0, col 5, minor 0.
# Published-DB streams run over consecutive-minor FARs (base+j): the
# region model mkdb/RegionMap assumes, verified on the published grid
# (far_fields/make_far round-trip exact, max minor+frames 256,
# overlapping regions share base+frames).
PUB_BASE = 0x00000500


def published_tree(tmp_path, monkeypatch, nframes=20):
    """A published-DB checkout shape (no build tree, no baseline):
    segbits/defaults at the root, the die's tilegrid under <die>/.
    Returns (root, frame list base+j).  The die registry is
    booby-trapped absent."""
    root = tmp_path / 'pubdb'
    (root / 'testdie').mkdir(parents=True)
    (root / 'segbits_clel_l.db').write_text(
        'CLEL_L.SLICE_X0Y0.FFMUXB1.SP.BYP.OUT1 13_011\n')
    (root / 'defaults_clel_l.db').write_text(DEFAULTS_DB)
    (root / 'testdie' / 'tilegrid.json').write_text(json.dumps({
        'CLEL_L_X0Y0': {
            'type': 'CLEL_L', 'gx': 10, 'gy': 20,
            'bits': [{'base': f'{PUB_BASE:08X}', 'block': 0,
                      'col': 5, 'frames': nframes, 'half': 0,
                      'row': 0, 'offset': 0, 'nbits': 48}]}}))
    monkeypatch.setattr(dieslib, 'META', str(tmp_path / 'no-meta'))
    return str(root), [PUB_BASE + j for j in range(nframes)]


def test_published_db_mode(tmp_path, monkeypatch):
    """--db at a database checkout: no build tree, the frame order from
    the input's own explicit addresses, arch from --arch.  This die's
    segbits hold only the BYP input: the other design bits surface as
    undocumented, the default bit stays documented."""
    root, order = published_tree(tmp_path, monkeypatch)
    design = str(tmp_path / 'design.bit')
    sets = {k: v for k, v in BASE_SETS.items() if k < len(order)}
    write_frames_bit(design, full_stream(order, sets))
    out = str(tmp_path / 'out.fasm')
    rc = run_main(['--db', root, '--die', 'testdie', '--arch', ARCH,
                   '--bit', design, '--fasm', out], monkeypatch)
    assert rc == 0
    # only the BYP input exists in this die's segbits: the other design
    # bits are undocumented (annotated), the default bit documented
    assert open(out).read().splitlines() == [
        'CLEL_L_X0Y0.SLICE_X0Y0.FFMUXB1.SP.BYP.OUT1',
        '{unknown_bit="CLEL_L_X0Y0.06_001"}',
        '{unknown_bit="CLEL_L_X0Y0.09_005"}',
        '{unknown_bit="CLEL_L_X0Y0.10_001"}',
        '{unknown_bit="CLEL_L_X0Y0.13_005"}',
    ]


def test_published_db_missing_frames_rejected(tmp_path, monkeypatch):
    """A partial stream (a tile's base frame absent) is an honest
    error, not a mis-indexed decode."""
    root, order = published_tree(tmp_path, monkeypatch)
    design = str(tmp_path / 'partial.bit')
    write_frames_bit(design, {order[13]: [0] * WPF})
    with pytest.raises(SystemExit, match='base frame'):
        run_main(['--db', root, '--die', 'testdie', '--arch', ARCH,
                  '--bit', design], monkeypatch)


def test_published_db_gapped_stream_rejected(tmp_path, monkeypatch):
    """The contiguity check: a stream carrying every base but skipping
    a mid-region frame is rejected naming the region and frame, not
    mis-decoded through shifted region-relative indices."""
    root, order = published_tree(tmp_path, monkeypatch)
    design = str(tmp_path / 'gapped.bit')
    frames = {f: [0] * WPF for f in order}
    del frames[order[5]]
    frames[order[13]][0] = 1 << 11
    write_frames_bit(design, frames)
    with pytest.raises(SystemExit, match='contiguously'):
        run_main(['--db', root, '--die', 'testdie', '--arch', ARCH,
                  '--bit', design], monkeypatch)


def test_published_db_needs_arch(tmp_path, monkeypatch):
    root, order = published_tree(tmp_path, monkeypatch)
    design = str(tmp_path / 'design.bit')
    sets = {k: v for k, v in BASE_SETS.items() if k < len(order)}
    write_frames_bit(design, full_stream(order, sets))
    with pytest.raises(SystemExit, match='--arch is required'):
        run_main(['--db', root, '--die', 'testdie', '--bit', design],
                 monkeypatch)


def test_published_db_rejects_designs(tmp_path, monkeypatch):
    """--designs needs the build tree's baseline frame index (the
    bits.npz frame addresses are resolved against it)."""
    root, order = published_tree(tmp_path, monkeypatch)
    designs = tmp_path / 'designs'
    (designs / 's1').mkdir(parents=True)
    np.savez(str(designs / 's1' / 'bits.npz'),
             far=np.array([order[13]], dtype=np.uint32),
             word=np.array([0], dtype=np.uint32),
             bit=np.array([11], dtype=np.uint32))
    with pytest.raises(SystemExit, match='build-tree mode'):
        run_main(['--db', root, '--die', 'testdie', '--arch', ARCH,
                  '--designs', str(designs)], monkeypatch)


def test_part_of_bit(tmp_path):
    path = str(tmp_path / 'p.bit')
    build_bit_file(path, nframes=2, part=PART)
    assert bit2fasm.part_of_bit(path) == PART
    junk = str(tmp_path / 'junk.bin')
    with open(junk, 'wb') as f:
        f.write(b'\x00' * 64)
    assert bit2fasm.part_of_bit(junk) is None


# --------------------------------------------------------- real DB


REAL_BIT = os.environ.get('URAY_BIT2FASM_BIT')


@pytest.mark.skipif(not REAL_BIT or not os.path.isfile(REAL_BIT)
                    or not os.path.isdir(REAL_DB),
                    reason='no .bit for URAY_BIT2FASM_BIT (or the '
                           'prjuray-db-ultrascaleplus checkout is '
                           'absent)')
def test_real_db_bit(tmp_path, monkeypatch):
    """Published-DB decode of any real .bit passed via
    URAY_BIT2FASM_BIT (die XCKU3P first, spec Q12): zero crashes, every
    feature line resolves against the real vocabulary."""
    out = str(tmp_path / 'out.fasm')
    rep = str(tmp_path / 'report.txt')
    rc = run_main(['--db', REAL_DB, '--die', 'xcku3p', '--arch', ARCH,
                   '--bit', REAL_BIT, '--fasm', out, '--report', rep],
                  monkeypatch)
    assert rc == 0
    grid = fasmnames.TileGrid.load(
        os.path.join(REAL_DB, 'xcku3p', 'tilegrid.json'))
    db = check.Database(REAL_DB)
    cache = {}
    n = 0
    for line in open(out):
        line = line.rstrip('\n')
        if line.startswith('{'):
            continue
        inst, tail = line.partition('.')
        tt = grid.type_of(inst)
        assert tt is not None, line
        if tt not in cache:
            cache[tt] = fasmnames.feature_names(db, tt)
        assert f'{tt}.{tail}' in cache[tt], line
        n += 1
    assert n > 0
    assert os.path.getsize(rep) > 0