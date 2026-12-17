# Copyright 2020-2026 F4PGA Authors
# SPDX-License-Identifier: Apache-2.0
"""Tests for the bitfiltrator cross-check (generic/python/
bitfiltrator_xcheck.py, pilot gate G5-bitfiltrator).

Hermetic: a synthetic bitfiltrator-format checkout (architecture
tables with the validated shape -- 60 CLE / 24 BRAM Y_ofst keys,
16384 / 2048-entry BRAM tables -- device JSONs, parts_all.json) and
a synthetic mini-DB, so the suite is deterministic and independent of
the bitfiltrator checkout.  The synthetic tables exercise the two BRAM
rules (RAMB18E2 site-Y, RAMB36E2 even/odd-bit interleave), the 5LUT
positions sharing the 6LUT table, and the default-vs-missing
classification.  Plus skip-if-absent real-data tests against the
published DB and a bitfiltrator checkout: the location comes from the
PRJURAY_TEST_BITFILTRATOR environment variable (default: the
development machine's /tmp/opencode/priorart clone) -- the repo
convention of tests/test_packagepins.py.
"""
import json
import os
import shutil

import pytest

import bitfiltrator_xcheck as bfxc

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REAL_BF = os.environ.get('PRJURAY_TEST_BITFILTRATOR',
                         '/tmp/opencode/priorart/bitfiltrator/resources')
REAL_DB = bfxc.dbquery.DEFAULT_DB
REAL_REGISTRY_META = os.path.join(REPO, 'build', 'meta',
                                  'die_groups.json')

LETTERS = 'ABCDEFGH'
FF_BELS = tuple(f'{l}{s}' for l in LETTERS for s in ('FF', 'FF2'))
CLE_TTS = ('CLEL_L', 'CLEL_R', 'CLEM', 'CLEM_R')


# ---------------------------------------------------------------------------
# Synthetic positions (the single source for the tables and the DB
# lines, so "agreement" is agreement by construction)


def lut_pos(letter, i, y=0):
    li = ord(letter) - ord('A')
    return (i % 23, (li * 64 + i + y) % 48)


def ff_pos(bel):
    return (ord(bel[0]) % 16, 40 + FF_BELS.index(bel))


def mem_pos(y, i):
    return ((i // 16 + y) % 30, (i * 7 + y * 3) % 48)


def par_pos(y, j):
    return ((j // 8 + y) % 30, (j * 11 + y * 5 + 1) % 48)


def fmt(pos):
    return f'{pos[0]:02d}_{pos[1]:03d}'


# The CLEL_L bits the mini-DB leaves unnamed (default-classified):
MISSING = (('A', 31), ('A', 63))
# A default bit no published point needs (defaults_extra accounting):
EXTRA_DEFAULT = (30, 30)


# ---------------------------------------------------------------------------
# Synthetic bitfiltrator checkout + mini-DB


def synth_arch():
    arch = {}
    for tt in CLE_TTS:
        lut_min = {}
        lut_ofst = {}
        for l in LETTERS:
            bel = l + '6LUT'
            lut_min[bel] = [lut_pos(l, i)[0] for i in range(64)]
            lut_ofst[bel] = [lut_pos(l, i)[1] for i in range(64)]
        arch[tt] = {
            'LutLoc': {'Y_ofst': {
                str(y): {'minor': lut_min, 'frame_ofst': lut_ofst}
                for y in range(60)}},
            'RegLoc': {'Y_ofst': {
                str(y): {
                    'minor': {b: ff_pos(b)[0] for b in FF_BELS},
                    'frame_ofst': {b: ff_pos(b)[1]
                                   for b in FF_BELS}}
                for y in range(60)}},
        }
    arch['BRAM'] = {
        'BramMemLoc': {'Y_ofst': {
            str(y): {
                'minor': [(i // 16 + y) % 30 for i in range(16384)],
                'frame_ofst': [(i * 7 + y * 3) % 48
                               for i in range(16384)]}
            for y in range(24)}},
        'BramMemParityLoc': {'Y_ofst': {
            str(y): {
                'minor': [(j // 8 + y) % 30 for j in range(2048)],
                'frame_ofst': [(j * 11 + y * 5 + 1) % 48
                               for j in range(2048)]}
            for y in range(24)}},
    }
    return arch


def synth_db_lines():
    """The mini-DB's segbits lines: CLEL_L with two unnamed (default-
    classified) bits, the other CLE types complete, BRAM region 1
    complete under both BEL rules."""
    lines = []
    for tt in CLE_TTS:
        for l in LETTERS:
            for i in range(64):
                if tt == 'CLEL_L' and (l, i) in MISSING:
                    continue
                lines.append(f'{tt}.SLICE_X0Y0.{l}6LUT.INIT[{i}] '
                             f'{fmt(lut_pos(l, i))}')
            if tt == 'CLEL_L':
                # A 5-LUT subset: the 5LUT line sits at the 6LUT
                # position (the rule the tool checks).
                for i in range(24):
                    lines.append(
                        f'{tt}.SLICE_X0Y0.{l}5LUT.INIT[{i}] '
                        f'{fmt(lut_pos(l, i))}')
        for bel in FF_BELS:
            lines.append(f'{tt}.SLICE_X0Y0.{bel}.FFINIT=INIT0 '
                         f'{fmt(ff_pos(bel))}')
        # One conjunctive, one conditioned-free non-INIT and one
        # FFMUX / OUTMUX mux-tree line each: skipped, counted under
        # their own buckets.
        lines.append(f'{tt}.SLICE_X0Y0.AFF.FFORLATCH=LATCH&'
                     'SLICE_X0Y0.FFMUXA1.SP.XORIN.OUT1 08_019')
        lines.append(f'{tt}.SLICE_X0Y0.AFF.CE_ACTIVE=TRUE 14_007')
        lines.append(f'{tt}.SLICE_X0Y0.FFMUXA1.SP.BYP.OUT1 08_019')
        lines.append(f'{tt}.SLICE_X0Y0.OUTMUXA.SP.CY.OUT 10_003')
    for site, bel, y in (('RAMB18_X0Y0', 'RAMB18E2_L', 0),
                         ('RAMB18_X0Y1', 'RAMB18E2_U', 1)):
        for g in range(64):
            for b in range(256):
                lines.append(f'BRAM.{site}.{bel}.INIT_{g:02X}[{b}] '
                             f'{fmt(mem_pos(y, g * 256 + b))}')
        for g in range(8):
            for b in range(256):
                lines.append(f'BRAM.{site}.{bel}.INITP_{g:02X}[{b}] '
                             f'{fmt(par_pos(y, g * 256 + b))}')
    for g in range(128):
        for b in range(256):
            i = g * 128 + b // 2
            lines.append(f'BRAM.RAMB36_X0Y0.RAMB36E2.INIT_{g:02X}'
                         f'[{b}] {fmt(mem_pos(b % 2, i))}')
    for g in range(16):
        for b in range(256):
            j = g * 128 + b // 2
            lines.append(f'BRAM.RAMB36_X0Y0.RAMB36E2.INITP_{g:02X}'
                         f'[{b}] {fmt(par_pos(b % 2, j))}')
    return lines


@pytest.fixture(scope='session')
def synth(tmp_path_factory):
    """(checkout root, db root) of the synthetic setup: the checkout
    root (not its resources/ -- that resolution is part of the test)."""
    root = tmp_path_factory.mktemp('bfxc')
    res = root / 'bfcheck' / 'resources'
    (res / 'archs').mkdir(parents=True)
    (res / 'devices').mkdir(parents=True)
    with open(res / 'archs' / 'ULTRASCALE_PLUS.json', 'w') as f:
        json.dump(synth_arch(), f)
    for dev, idc in (('xcku3p', '0x04a63093'),
                     ('xcku5p', '0x04a62093')):
        with open(res / 'devices' / f'{dev}.json', 'w') as f:
            json.dump({'device': dev, 'part': f'{dev}-ffva676-1-e',
                       'slrs': {'SLR0': {'idcode': idc}}}, f)
    with open(res / 'parts_all.json', 'w') as f:
        json.dump({'Kintex UltraScale+': {
            'xcku3p': ['xcku3p-ffva676-1-e'],
            'xcku5p': ['xcku5p-ffva676-1-e']}}, f)
    db = root / 'db'
    db.mkdir()
    lines = synth_db_lines()
    with open(db / 'segbits_bram.1.db', 'w') as f:
        f.write('\n'.join(l for l in lines
                          if l.startswith('BRAM.')) + '\n')
    for tt in CLE_TTS:
        with open(db / f'segbits_{tt.lower()}.db', 'w') as f:
            f.write('\n'.join(l for l in lines
                              if l.startswith(tt + '.')) + '\n')
    with open(db / 'defaults_clel_l.db', 'w') as f:
        f.write('\n'.join(fmt(lut_pos(l, i))
                          for l, i in MISSING)
                + '\n' + fmt(EXTRA_DEFAULT) + '\n')
    open(db / 'defaults_bram.1.db', 'w').close()
    return str(root / 'bfcheck'), str(db)


# A registry in the dies.DieInfo shape: xcku3p covers two devices,
# xcku9p is UltraScale+ without a bitfiltrator JSON, xa7s15 is
# Series7 (outside this cross-check's database).
REGISTRY = [
    bfxc.Die('xcku3p', 'UltraScalePlus', ['xcku3p', 'xcku5p'],
             ['xcku3p-ffva676-1-e']),
    bfxc.Die('xcku9p', 'UltraScalePlus', ['xcku9p'],
             ['xcku9p-figd2104-2-e']),
    bfxc.Die('xa7s15', 'Series7', ['xa7s15'],
             ['xa7s15cpga196-1I']),
]


def run_main(synth, tmp_path, die=None, jobs=1, registry=REGISTRY,
             name='report.md'):
    bf, db = synth
    out = str(tmp_path / name)
    argv = ['--bitfiltrator', bf, '--db', db, '--out', out]
    if die is not None:
        argv += ['--die', die]
    argv += ['--jobs', str(jobs)]
    rc = bfxc.main(argv, registry=registry)
    return rc, out


def copy_db(synth, tmp_path):
    """A writable copy of the mini-DB (the mutation tests)."""
    dst = tmp_path / 'db'
    shutil.copytree(synth[1], dst)
    return str(dst)


def patch_line(db, prefix, old, new):
    """Rewrite the one line starting with ``prefix``, replacing its
    bit token ``old`` with ``new``."""
    tt = prefix.split('.')[0]
    fname = ('segbits_bram.1.db' if tt == 'BRAM'
             else f'segbits_{tt.lower()}.db')
    path = os.path.join(db, fname)
    with open(path) as f:
        lines = f.read().splitlines()
    hit = 0
    for n, line in enumerate(lines):
        if line.startswith(prefix) and line.endswith(' ' + old):
            lines[n] = line[: -len(old)] + new
            hit += 1
    assert hit == 1, f'{prefix}: {hit} lines matched'
    with open(path, 'w') as f:
        f.write('\n'.join(lines) + '\n')


# ---------------------------------------------------------------------------
# Agreement / disagreement / classification


def test_clean_run(synth, tmp_path):
    rc, out = run_main(synth, tmp_path)
    assert rc == 0
    text = open(out).read()
    assert 'PASS' in text
    # CLEL_L: two of the 512 published 6-LUT points unnamed and
    # default-classified; the other types complete.
    assert '| CLEL_L LUT 6-bit | 512 | 510 | 0 | 2 | 0 |' in text
    assert '| CLEL_R LUT 6-bit | 512 | 512 | 0 | 0 | 0 |' in text
    # The named 5-LUT subset agrees with the published 6-LUT
    # positions (8 letters x 24 lines).
    assert '| CLEL_L LUT 5-bit (named) | 192 | 192 | 0 | - | - |' \
        in text
    # FF INIT and both BRAM rules complete.
    assert '| CLEL_L FF INIT | 16 | 16 | 0 | 0 | 0 |' in text
    assert ('| BRAM RAMB18_X0Y0.RAMB18E2_L | 18432 | 18432 | 0 | 0 '
            '| 0 |') in text
    assert ('| BRAM RAMB18_X0Y1.RAMB18E2_U | 18432 | 18432 | 0 | 0 '
            '| 0 |') in text
    assert ('| BRAM RAMB36_X0Y0.RAMB36E2 | 36864 | 36864 | 0 | 0 '
            '| 0 |') in text
    # Registry-driven mapping notes: the uncovered UltraScale+ die and
    # the Series7 die are noted, not checked.
    assert 'xcku9p: bitfiltrator has no device JSON' in text
    assert 'xa7s15: Series7' in text
    # The extra default bit is accounted for.
    assert 'Default bits no published point needed' in text
    # Skip buckets name themselves truthfully: the '&' conjunction,
    # the FFMUX / OUTMUX mux-tree lines and the non-INIT line each
    # get their own count (no line is hidden in a 'conjunctive'
    # catch-all).
    assert ('Not comparable (counted): conjunctive 1, ffmux 1, '
            'other 1, outmux 1') in text


def test_disagreement_named_point(synth, tmp_path):
    db = copy_db(synth, tmp_path)
    # Move one named 6-LUT bit off its published position.
    patch_line(db, 'CLEL_L.SLICE_X0Y0.A6LUT.INIT[3]',
               fmt(lut_pos('A', 3)), fmt(lut_pos('A', 4)))
    out = str(tmp_path / 'report.md')
    rc = bfxc.main(['--bitfiltrator', synth[0], '--db', db,
                    '--out', out], registry=REGISTRY)
    assert rc == 1
    text = open(out).read()
    assert 'FAIL' in text
    assert 'CLEL_L.SLICE_X0Y0.A6LUT.INIT[3]' in text
    assert 'Named-point disagreements' in text


def test_disagreement_bram36_interleave(synth, tmp_path):
    db = copy_db(synth, tmp_path)
    # An odd RAMB36E2 bit lives in the upper half (table Y_ofst 1):
    # moving it onto a lower-half position must disagree.
    patch_line(db, 'BRAM.RAMB36_X0Y0.RAMB36E2.INIT_05[123]',
               fmt(mem_pos(1, 5 * 128 + 61)), fmt(mem_pos(0, 0)))
    out = str(tmp_path / 'report.md')
    rc = bfxc.main(['--bitfiltrator', synth[0], '--db', db,
                    '--out', out], registry=REGISTRY)
    assert rc == 1
    text = open(out).read()
    assert 'RAMB36_X0Y0.RAMB36E2.INIT_05[123]' in text


def test_disagreement_bram18_site_y(synth, tmp_path):
    db = copy_db(synth, tmp_path)
    # RAMB18E2_U sits at site Y 1 -> table Y_ofst 1 (group 0x0A).
    patch_line(db, 'BRAM.RAMB18_X0Y1.RAMB18E2_U.INIT_0A[5]',
               fmt(mem_pos(1, 0x0A * 256 + 5)), fmt(mem_pos(0, 0)))
    out = str(tmp_path / 'report.md')
    rc = bfxc.main(['--bitfiltrator', synth[0], '--db', db,
                    '--out', out], registry=REGISTRY)
    assert rc == 1
    assert 'RAMB18_X0Y1.RAMB18E2_U.INIT_0A[5]' in open(out).read()


def test_disagreement_5lut(synth, tmp_path):
    db = copy_db(synth, tmp_path)
    # A 5LUT line must sit at the 6LUT position of the same bit.
    patch_line(db, 'CLEL_L.SLICE_X0Y0.C5LUT.INIT[7]',
               fmt(lut_pos('C', 7)), fmt(lut_pos('C', 8)))
    out = str(tmp_path / 'report.md')
    rc = bfxc.main(['--bitfiltrator', synth[0], '--db', db,
                    '--out', out], registry=REGISTRY)
    assert rc == 1
    text = open(out).read()
    assert 'CLEL_L.SLICE_X0Y0.C5LUT.INIT[7]' in text


def test_missing_bit_is_failure(synth, tmp_path):
    db = copy_db(synth, tmp_path)
    # Drop the default bit of A6LUT.INIT[31]: the published position
    # is then explained by nothing -> truly missing.
    path = os.path.join(db, 'defaults_clel_l.db')
    keep = [l for l in open(path).read().splitlines()
            if l != fmt(lut_pos('A', 31))]
    with open(path, 'w') as f:
        f.write('\n'.join(keep) + '\n')
    out = str(tmp_path / 'report.md')
    rc = bfxc.main(['--bitfiltrator', synth[0], '--db', db,
                    '--out', out], registry=REGISTRY)
    assert rc == 1
    text = open(out).read()
    assert 'FAIL' in text
    assert 'CLEL_L.SLICE_X0Y0.A6LUT.INIT[31]' in text
    assert 'no feature and no default' in text


def test_device_mapping_errors(synth, tmp_path):
    # Unknown die.
    rc, _ = run_main(synth, tmp_path, die='nosuchdie')
    assert rc == 2
    # UltraScale+ die without a bitfiltrator device JSON.
    rc, _ = run_main(synth, tmp_path, die='xcku9p')
    assert rc == 2
    # Series7 die (outside the UltraScalePlus database).
    rc, _ = run_main(synth, tmp_path, die='xa7s15')
    assert rc == 2
    # Bad --bitfiltrator / --db paths.
    out = str(tmp_path / 'report.md')
    rc = bfxc.main(['--bitfiltrator', str(tmp_path), '--db',
                    synth[1], '--out', out], registry=REGISTRY)
    assert rc == 2
    rc = bfxc.main(['--bitfiltrator', synth[0], '--db',
                    str(tmp_path / 'nope'), '--out', out],
                   registry=REGISTRY)
    assert rc == 2


def test_die_selection(synth, tmp_path):
    # --die xcku3p checks only that die (both its devices map); the
    # unselected dies are not even noted.
    rc, out = run_main(synth, tmp_path, die='xcku3p')
    assert rc == 0
    text = open(out).read()
    assert '| xcku3p | xcku3p, xcku5p |' in text
    assert 'xcku9p' not in text
    assert 'xa7s15' not in text
    assert 'PASS' in text


def test_jobs_parallel_matches_serial(synth, tmp_path):
    rc1, out1 = run_main(synth, tmp_path, jobs=1, name='r1.md')
    rc2, out2 = run_main(synth, tmp_path, jobs=2, name='r2.md')
    assert rc1 == rc2 == 0
    assert open(out1).read() == open(out2).read()


# ---------------------------------------------------------------------------
# Real data (skip-if-absent; the gate re-run)


@pytest.mark.skipif(
    not (os.path.isdir(REAL_BF) and os.path.isdir(REAL_DB)
         and os.path.isfile(REAL_REGISTRY_META)),
    reason='bitfiltrator checkout (PRJURAY_TEST_BITFILTRATOR), the '
           'published DB or the die registry not present')
def test_real_db_gate(tmp_path):
    """The productionized gate: the published DB against the real
    bitfiltrator resources.  Numbers are the 2026-12-17 production
    run -- re-run after any database refresh and investigate any
    delta (the point of keeping the check in the refresh loop)."""
    out = str(tmp_path / 'report.md')
    rc = bfxc.main(['--bitfiltrator', REAL_BF, '--out', out])
    assert rc == 0
    text = open(out).read()
    assert 'PASS' in text
    # 76,692 published positions: 76,628 agree, 64 default-classified
    # (16 LUT INIT[31]/[63] bits per CLE type), 0 missing.
    assert ('| **total** | **76692** | **76628** | **0** | **64** '
            '| **0** |') in text
    # The skip buckets of CLEL_L's 123 non-position names: 13 '&'
    # conjunctions + 72 FFMUX + 38 OUTMUX mux-tree lines (the old
    # report labelled all of them 'conjunctive').
    assert ('Not comparable (counted): clear-only 1, conjunctive 13, '
            'ffmux 72, multi-bit 2, other 138, outmux 38') in text
    # The registry-driven mapping of the primary die.
    assert '| xcku3p | xcku3p, xcku5p |' in text