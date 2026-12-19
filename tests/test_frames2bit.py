# Copyright 2020-2026 F4PGA Authors
# SPDX-License-Identifier: Apache-2.0
"""Tests for frames2bit (generic/python/frames2bit.py), the .bit writer.

Vivado-free by default: synthetic packet streams, the conftest tree
pattern and small hand-built orderings.  Covered: the CRC fold identity
and the Vivado ground-truth checkpoint vector, the packet-structure
fixtures of both layouts (prefix, per-frame FDRI/FAR/CRC triplets,
run-end duplicate frames, WCFG re-arms, bulk padding, startup tails),
the container byte shape, the ECC expansion against the legacy
tools/assemble.cpp comment vector, the CLI error paths, and the
byte-level round-trips of the real xcku3p Vivado baselines (skipped
when build/meta/base/xcku3p is absent).
"""
import argparse
import json
import os
import re

import numpy as np
import pytest

import bit2fasm
import bitinspect
import bitstream
import crc as crcmod
import dbquery
import dies as dieslib
import frames2bit as f2b
from conftest import build_bit_file

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REAL_BASE = os.path.join(REPO_ROOT, 'build', 'meta', 'base', 'xcku3p')
HAS_CRC_BASELINE = os.path.isfile(
    os.path.join(REAL_BASE, 'baseline_crc.bit'))
HAS_BULK_BASELINE = os.path.isfile(
    os.path.join(REAL_BASE, 'baseline.bit'))

ARCH = 'UltraScalePlus'
WPF = bitstream.ARCHES[ARCH]['words']
PART = 'xcku3p-ffva676-1-e'
IDCODE = 0x04A63093
COR0 = 0x38003FE5
COR1 = 0x00400000

# A small synthetic order: one (block, half, row) change after k=2
# (row 0 -> 1), so the crc layout grows two run-end duplicates.
ORDER5 = [0x00000000, 0x00000001, 0x00000002,
          0x00040000, 0x00040001]


def frames5():
    """Deterministic nonzero frame contents for ORDER5 (no ECC-region
    words touched, so dict equality survives every reading)."""
    out = {}
    for i, far in enumerate(ORDER5):
        w = np.zeros(WPF, dtype=np.uint32)
        w[i % WPF] = np.uint32(((i + 1) * 0x9E3779B9) & 0xFFFFFFFF)
        out[far] = w
    return out


def walk(path):
    """(op, reg, payload) per packet through the repo's own decoder."""
    words = bitstream.read_words(path)
    seq = []
    for p in bitinspect.iter_annotated(words):
        if p['op'] is None:
            continue
        seq.append((p['op'], p['reg'], list(p['payload'])))
    return seq


def W(reg, *vals):
    return (2, reg, [int(v) for v in vals])


def C():
    """A CRC checkpoint write; the value is verified separately."""
    return (2, 0, ['CRC'])


def N(n=1):
    return [(0, 0, [])] * n


def normalize(seq):
    out = []
    for op, reg, payload in seq:
        if op == 2 and reg == 0:
            out.append((op, reg, ['CRC']))
        else:
            out.append((op, reg, [int(v) for v in payload]))
    return out


def expect_prefix(idcode, bulk):
    """The documented preamble (the baselines' own template)."""
    mask2, ctl1 = (0, 0) if bulk else (0x00200000, 0x00200000)
    e = (N(2) + [W(0x11, 0), W(0x10, 0), W(4, 0)] + N(1) + [W(4, 7)]
         + N(2) + [W(1, 0), W(0x13, 0), W(9, COR0), W(0x0E, COR1),
                   W(0x0C, idcode), W(4, 9)] + N(1)
         + [W(6, 1), W(5, 0x101), W(6, mask2), W(0x18, ctl1)] + N(8))
    if bulk:
        e += [W(1, ORDER5[0]), W(4, 1)] + N(1)
    else:
        e += [W(4, 1)] + N(1) + [W(1, ORDER5[0])]
    return e


def expect_tail(bulk, us_extra=False):
    """The startup tail; the UltraScale layout adds CMD=0x15 + NOOPs."""
    mid = [] if bulk else [W(4, 0)] + N(2) + [W(6, 0x00200000),
                                              W(0x18, 0), C()]
    extra = ([W(4, 0x15)] + N(20)) if us_extra else []
    tail_far = 0x03BE0000 if us_extra else 0x07FC0000
    return (mid + N(2) + [W(4, 0x0A)] + N(2) + extra + [W(4, 3)]
            + N(20) + [W(4, 5)] + N(1) + [W(1, tail_far), W(6, 0x101),
                                          W(5, 0x101), C()] + N(2)
            + [W(4, 0x0D)] + N(400))


def write5(path, mode='crc', **kw):
    return f2b.write_bit(path, frames5(), ARCH, ORDER5, IDCODE, PART,
                         date='2020/01/01', time='00:00:00',
                         mode=mode, **kw)


# --------------------------------------------------------------- CRC model

def test_fold_identity():
    """Folding a checkpoint value back into the state is the identity:
    why the tail checkpoint values are identical across dies/layouts."""
    for s in (0, 1, 0xFFFFFFFF, 0x2EE6AA70, 0xDEADBEEF, 0x80000000):
        assert crcmod.icap_crc(0, s, s) == 0


def test_first_checkpoint_vector():
    """Vivado ground truth: the first per-frame checkpoint of
    baseline_crc.bit (xcku3p, Vivado 2025.2) is exactly the fold of
    the documented prefix chain over the zero first frame."""
    c = 0
    for reg, val in ((1, 0), (0x13, 0), (9, COR0), (0x0E, COR1),
                     (0x0C, IDCODE), (4, 9), (6, 1), (5, 0x101),
                     (6, 0x00200000), (0x18, 0x00200000), (4, 1),
                     (1, 0)):
        c = crcmod.icap_crc(reg, val, c)
    for _ in range(WPF):
        c = crcmod.icap_crc(2, 0, c)
    c = crcmod.icap_crc(1, 0, c)
    assert c == 0x2EE6AA70


def test_writer_checkpoints_verify(tmp_path):
    """Every checkpoint of the written stream verifies against the
    running-CRC model (crc.py's own checker), with the expected count:
    5 frames + 2 run-end duplicates + 2 tail checkpoints."""
    out = str(tmp_path / 'o.bit')
    summ = write5(out)
    assert summ['crc'] == 9
    words = bitstream.read_words(out)
    checks = crcmod.configuration_crc_checks(
        np.asarray(words, dtype=object))
    assert len(checks) == 9
    assert all(c.ok for c in checks)


# ------------------------------------------------------ packet structure

def test_crc_mode_packet_sequence(tmp_path):
    """The full crc-layout packet sequence, packet for packet."""
    out = str(tmp_path / 'o.bit')
    write5(out, 'crc')
    fr = frames5()
    e = expect_prefix(IDCODE, bulk=False)
    for k, far in enumerate(ORDER5):
        e.append(W(2, *fr[far]))
        e.append(W(1, far))
        e.append(C())
        if k == 2 or k == len(ORDER5) - 1:
            # the run-end duplicate repeats the frame: a zero frame
            # here would clear a run-end frame that carries data
            e.append(W(2, *fr[far]))
            e.append(W(1, far))
            e.append(C())
            if k != len(ORDER5) - 1:
                e.append(W(4, 1))
                e += N(1)
                e.append(W(1, ORDER5[k + 1]))
    e += expect_tail(bulk=False)
    assert normalize(walk(out)) == e


def test_bulk_mode_packet_sequence(tmp_path):
    """The bulk layout: one long FDRI write over the padded frame
    sequence (a single Type-1 header while the count fits 11 bits,
    Type-1(count 0) + Type-2 beyond that -- the baselines' rule), one
    checkpoint, the bulk tail."""
    out = str(tmp_path / 'o.bit')
    write5(out, 'bulk')
    fr = frames5()
    # the padded stream, hand-derived from ORDER5 (change after k=2):
    # f0 f1 f2 PAD PAD f3 f4 PAD PAD
    slots = [fr[ORDER5[0]], fr[ORDER5[1]], fr[ORDER5[2]],
             np.zeros(WPF, np.uint32), np.zeros(WPF, np.uint32),
             fr[ORDER5[3]], fr[ORDER5[4]],
             np.zeros(WPF, np.uint32), np.zeros(WPF, np.uint32)]
    allw = np.concatenate(slots)
    assert len(allw) <= 0x7FF   # the single-Type-1 path
    e = expect_prefix(IDCODE, bulk=True)
    e.append((2, 2, [int(v) for v in allw]))  # Type-1 + the words
    e.append(C())
    e += expect_tail(bulk=True)
    got = normalize(walk(out))
    assert got == e
    # the padding slots are zero, the data slots carry the frames
    t2 = [p for op, r, p in got if op == 2 and r == 2 and p][0]
    for slot in (3, 4, 7, 8):
        assert not any(t2[slot * WPF:(slot + 1) * WPF])


def test_us_template_tail(tmp_path):
    """The UltraScale tail adds the CMD=0x15 step and the other final
    FAR (the xcku025 baseline's shape)."""
    order = [0x00000000, 0x00000001]
    fr = {0x00000000: np.zeros(123, dtype=np.uint32),
          0x00000001: np.zeros(123, dtype=np.uint32)}
    out = str(tmp_path / 'o.bit')
    f2b.write_bit(out, fr, 'UltraScale', order, 0x03824093,
                  'xcku025-ffva1156-1-c', date='2020/01/01',
                  time='00:00:00', mode='crc')
    seq = walk(out)
    assert (2, 4, [0x15]) in seq
    assert (2, 1, [0x03BE0000]) in seq


def test_container_bytes(tmp_path):
    """The Vivado container shape: prefix, TLVs with 2-byte lengths
    (NUL included), 'e' with a 4-byte BE payload length, the 20-word
    preamble and the sync word."""
    out = str(tmp_path / 'o.bit')
    f2b.write_bit(out, frames5(), ARCH, ORDER5, IDCODE, PART,
                  design='cont_test', version='9.9.9',
                  sw_crc='aabbccdd', date='2020/01/02',
                  time='03:04:05', mode='crc')
    data = open(out, 'rb').read()
    assert data.startswith(f2b.BIT_PREFIX)
    i = 13
    tags = {}
    while data[i] != 0x65:
        tag = data[i:i + 1]
        ln = int.from_bytes(data[i + 1:i + 3], 'big')
        tags[tag] = data[i + 3:i + 3 + ln]
        i += 3 + ln
    assert tags[b'a'] == (b'cont_test;UserID=0XFFFFFFFF;'
                          b'Version=9.9.9;SW_CRC=aabbccdd\x00')
    assert tags[b'b'] == PART.encode() + b'\x00'
    assert tags[b'c'] == b'2020/01/02\x00'
    assert tags[b'd'] == b'03:04:05\x00'
    plen = int.from_bytes(data[i + 1:i + 5], 'big')
    payload = data[i + 5:]
    assert plen == len(payload) == len(data) - i - 5
    pre = np.frombuffer(payload[:80], dtype='>u4')
    assert [int(w) for w in pre] == f2b.PREAMBLE_WORDS
    assert payload[80:84] == b'\xaa\x99\x55\x66'


def test_frames_explicit_roundtrip(tmp_path):
    """The repo's own reader recovers the written frames and order."""
    out = str(tmp_path / 'o.bit')
    write5(out, 'crc')
    idcode, rframes, rorder = bitstream.frames_explicit(out, ARCH)
    assert idcode == IDCODE
    assert rorder == ORDER5
    assert set(rframes) == set(ORDER5)
    for far in ORDER5:
        assert np.array_equal(rframes[far], frames5()[far])


def test_bulk_frames_sequential_roundtrip(tmp_path):
    out = str(tmp_path / 'o.bit')
    write5(out, 'bulk')
    rframes = bitstream.frames_sequential(out, ARCH, ORDER5)
    assert set(rframes) == set(ORDER5)
    for far in ORDER5:
        assert np.array_equal(rframes[far], frames5()[far])


def test_no_crc_omits_writes(tmp_path):
    out = str(tmp_path / 'o.bit')
    summ = write5(out, 'crc', crc=False)
    assert summ['crc'] == 0
    assert not [1 for op, reg, _ in walk(out) if op == 2 and reg == 0]


# ------------------------------------------------------------------- ECC

def test_ecc_legacy_comment_vector():
    """The word-3/bit-9 expansion vector documented in the legacy
    tools/assemble.cpp comment (0x20200220020)."""
    assert f2b._ecc_bit_value(3, 9) == 0x020200220020


def test_ecc_single_bit_frame():
    w = np.zeros(WPF, dtype=np.uint32)
    w[3] = np.uint32(1 << 9)
    f2b.apply_ecc(w)
    assert int(w[45]) == 0x00220020
    assert int(w[46]) == 0x00000202


def test_ecc_zero_frame_and_region():
    """Zero frames stay zero; the ECC region (word 45, word 46 bits
    0-15) is stale-data-cleared and recomputed, word 46 bits 16-31
    are ordinary data: kept, and part of the computation."""
    w = np.zeros(WPF, dtype=np.uint32)
    assert f2b.frame_ecc(w) == 0
    f2b.apply_ecc(w)
    assert not w.any()
    # a single data bit (word 0, bit 0): offset = 163 << 3 = 0b10100011000,
    # odd parity into bit 11 -> set bits {3,4,8,10,11} -> positions
    # 4*i -> {12,16,32,40,44} (hand computation; the word-3/bit-9 twin
    # is the legacy C++ comment's own vector)
    w = np.zeros(WPF, dtype=np.uint32)
    w[0] = np.uint32(1 << 0)
    w[45] = 0xFFFFFFFF          # stale ECC junk: cleared
    w[46] = 0x00000123          # junk inside the ECC region: cleared
    f2b.apply_ecc(w)
    assert int(w[45]) == 0x00011000
    assert int(w[46]) == 0x00001101
    # word 46 bits 16-31 survive and feed the computation: applying
    # twice is the identity (a clobbered keep-region would not be)
    w2 = np.zeros(WPF, dtype=np.uint32)
    w2[46] = 0xFFFF0000
    f2b.apply_ecc(w2)
    snap = w2.copy()
    f2b.apply_ecc(w2)
    assert np.array_equal(w2, snap)
    assert int(w2[46]) & 0xFFFF0000 == 0xFFFF0000


def test_ecc_arch_guard():
    with pytest.raises(SystemExit, match='UltraScale'):
        f2b.write_bit('/dev/null', {}, 'UltraScale', [], 0, 'p',
                      ecc=True)


# ------------------------------------------------------------------- CLI

@pytest.fixture
def tree(tmp_path, monkeypatch):
    """The test_fasm2frames tree pattern: die 'testdie'
    (kintexuplus -> UltraScalePlus) with a conftest-built 40-frame
    baseline (the frame order and IDCODE source of build-tree mode)."""
    build = tmp_path / 'build'
    meta = build / 'meta'
    (meta / 'base' / 'testdie').mkdir(parents=True)
    (meta / 'die_groups.json').write_text(json.dumps([{
        'arch': 'kintexuplus',
        'devices': [{'device': 'testdie', 'part': PART}]}]))
    (meta / 'parts.txt').write_text('')
    baseline = str(meta / 'base' / 'testdie' / 'baseline_crc.bit')
    build_bit_file(baseline, nframes=40)
    monkeypatch.setattr(dieslib, 'META', str(meta))
    return dict(baseline=baseline, tmp=tmp_path)


def tree_npz(tree, tmp_path, name='design_bits.npz'):
    """An npz of the tree baseline's frames, ECC-masked (the
    bits.npz convention), at the corpus dtypes.  Returns
    (path, masked frames, frame order)."""
    _idcode, frames, order = bitstream.frames_explicit(
        tree['baseline'], ARCH)
    mask = bitstream.ecc_mask(ARCH)
    masked = {f: v & ~mask for f, v in frames.items()}
    far, word, bit = [], [], []
    for f in sorted(masked):
        for w in np.flatnonzero(masked[f]).tolist():
            v = int(masked[f][w])
            for b in range(32):
                if (v >> b) & 1:
                    far.append(f)
                    word.append(w)
                    bit.append(b)
    path = str(tmp_path / name)
    np.savez(path,
             far=np.array(far, dtype=np.uint32),
             word=np.array(word, dtype=np.uint16),
             bit=np.array(bit, dtype=np.uint8))
    return path, masked, order


def test_cli_tree_mode_npz(tree, tmp_path, capsys):
    npz, masked, order = tree_npz(tree, tmp_path)
    out = str(tmp_path / 'out.bit')
    rc = f2b.main(['--die', 'testdie', '--npz', npz, '-o', out,
                   '--mode', 'crc'])
    assert rc == 0
    assert 'testdie: wrote' in capsys.readouterr().out
    # the design defaults to the input file's stem
    data = open(out, 'rb').read()
    assert b'design_bits;UserID=0XFFFFFFFF' in data
    _idcode, frames2, order2 = bitstream.frames_explicit(out, ARCH)
    assert order2 == order
    # the ECC words are recomputed by default: compare the data bits
    mask = bitstream.ecc_mask(ARCH)
    for far, want in masked.items():
        assert np.array_equal(frames2[far] & ~mask, want)


def test_cli_tree_mode_bulk_and_headers(tree, tmp_path):
    _idcode, frames, order = bitstream.frames_explicit(
        tree['baseline'], ARCH)
    mask = bitstream.ecc_mask(ARCH)
    masked = {f: v & ~mask for f, v in frames.items()}
    frm = tmp_path / 'in.frm'
    frm.write_text('\n'.join(
        '0x%08X ' % f + ','.join('0x%08X' % w for w in v)
        for f, v in sorted(masked.items())) + '\n')
    out = str(tmp_path / 'o.bit')
    rc = f2b.main(['--die', 'testdie', '--frm', str(frm), '-o', out,
                   '--mode', 'bulk', '--no-crc', '--design', 'hdr_test',
                   '--version', '9.9.9', '--sw-crc', 'aabbccdd',
                   '--date', '2020/01/02', '--time', '03:04:05',
                   '--part', 'mypart-2', '--idcode', '0x12345678'])
    assert rc == 0
    data = open(out, 'rb').read()
    assert data.startswith(f2b.BIT_PREFIX)
    assert (b'hdr_test;UserID=0XFFFFFFFF;Version=9.9.9;'
            b'SW_CRC=aabbccdd\x00') in data
    assert b'mypart-2\x00' in data
    assert b'2020/01/02\x00' in data
    assert b'03:04:05\x00' in data
    seq = walk(out)
    assert not [1 for op, reg, _ in seq if op == 2 and reg == 0]
    assert (2, 0x0C, [0x12345678]) in seq
    # the bulk stream covers every frame, ECC-masked input included
    rframes = bitstream.frames_sequential(out, ARCH, order)
    assert set(rframes) == set(masked)
    for far in masked:
        assert np.array_equal(rframes[far] & ~mask, masked[far])


def test_cli_missing_input(tree, tmp_path):
    with pytest.raises(SystemExit, match='input not found'):
        f2b.main(['--die', 'testdie', '--npz',
                  str(tmp_path / 'nope.npz'),
                  '-o', str(tmp_path / 'o.bit')])


def test_cli_input_required(tree, tmp_path):
    with pytest.raises(SystemExit):
        f2b.main(['--die', 'testdie', '-o', str(tmp_path / 'o.bit')])
    with pytest.raises(SystemExit):
        f2b.main(['--die', 'testdie', '--npz', 'a', '--frm', 'b',
                  '-o', str(tmp_path / 'o.bit')])


def test_cli_unknown_die(tmp_path, monkeypatch):
    monkeypatch.setattr(bit2fasm, 'load_registry', lambda: {})
    monkeypatch.setattr(dbquery, 'DEFAULT_DB',
                        str(tmp_path / 'no-such-db'))
    dummy = tmp_path / 'in.frm'
    dummy.write_text('')
    with pytest.raises(SystemExit, match='database not found'):
        f2b.main(['--die', 'nosuch', '--frm', str(dummy),
                  '-o', str(tmp_path / 'o.bit')])


def test_cli_series7_unsupported(tmp_path, monkeypatch):
    meta = tmp_path / 'meta'
    (meta / 'base' / 's7die').mkdir(parents=True)
    (meta / 'die_groups.json').write_text(json.dumps([{
        'arch': 'spartan7',
        'devices': [{'device': 's7die', 'part': 's7-1'}]}]))
    (meta / 'parts.txt').write_text('')
    monkeypatch.setattr(dieslib, 'META', str(meta))
    dummy = tmp_path / 'in.frm'
    dummy.write_text('')
    with pytest.raises(SystemExit, match='Series7'):
        f2b.main(['--die', 's7die', '--frm', str(dummy),
                  '-o', str(tmp_path / 'o.bit')])


def test_cli_arch_conflict(tree, tmp_path):
    dummy = tmp_path / 'in.frm'
    dummy.write_text('')
    with pytest.raises(SystemExit, match='conflicts'):
        f2b.main(['--die', 'testdie', '--arch', 'UltraScale',
                  '--frm', str(dummy), '-o', str(tmp_path / 'o.bit')])


def test_resolve_device_alias(tmp_path, monkeypatch):
    """A device name of a die group (xcku5p of xcku3p) resolves to
    the group."""
    meta = tmp_path / 'meta'
    (meta / 'base' / 'groupdie').mkdir(parents=True)
    (meta / 'die_groups.json').write_text(json.dumps([{
        'arch': 'kintexuplus',
        'devices': [{'device': 'groupdie', 'part': 'g-1'},
                    {'device': 'aliasdev', 'part': 'a-1'}]}]))
    (meta / 'parts.txt').write_text('')
    baseline = str(meta / 'base' / 'groupdie' / 'baseline_crc.bit')
    build_bit_file(baseline, nframes=4)
    monkeypatch.setattr(dieslib, 'META', str(meta))
    args = argparse.Namespace(die='aliasdev', db=None, arch=None,
                              part=None, idcode=None)
    arch, order, idcode, part, label = f2b.resolve_die(args)
    assert label == 'groupdie'
    assert args.die == 'groupdie'
    assert arch == ARCH
    assert len(order) == 4
    assert part == 'g-1'


@pytest.fixture
def pubdb(tmp_path):
    """A published-DB root: one die directory with a 3-frame tilegrid."""
    dbdir = tmp_path / 'db'
    (dbdir / 'testdie').mkdir(parents=True)
    tiles = {'T_X0Y0': {'type': 'T', 'bits': [
        {'base': '00000100', 'block': 0, 'col': 1, 'frames': 3,
         'half': 0, 'row': 0, 'offset': 0, 'nbits': 96}]}}
    (dbdir / 'testdie' / 'tilegrid.json').write_text(json.dumps(tiles))
    return str(dbdir)


def test_cli_published_mode(pubdb, tmp_path):
    frm = tmp_path / 'in.frm'
    lines = []
    for i in range(3):
        w = [0] * WPF
        w[0] = i + 1
        lines.append('0x%08X ' % (0x100 + i)
                     + ','.join('0x%08X' % v for v in w))
    frm.write_text('\n'.join(lines) + '\n')
    out = str(tmp_path / 'o.bit')
    rc = f2b.main(['--db', pubdb, '--die', 'testdie', '--arch', ARCH,
                   '--idcode', '0x04a63093', '--part', PART,
                   '--frm', str(frm), '-o', out, '--mode', 'crc'])
    assert rc == 0
    _idcode, frames2, order2 = bitstream.frames_explicit(out, ARCH)
    assert order2 == [0x100, 0x101, 0x102]
    assert int(frames2[0x101][0]) == 2


def test_cli_defaults_bulk_with_ecc(pubdb, tmp_path):
    """The defaults: the bulk layout (what Vivado writes by default)
    with the frame ECC recomputed; --no-crc is refused with the crc
    layout, which enables the per-frame check."""
    frm = tmp_path / 'in.frm'
    w = [0] * WPF
    w[0] = 5
    frm.write_text('0x%08X ' % 0x101
                   + ','.join('0x%08X' % v for v in w) + '\n')
    out = str(tmp_path / 'o.bit')
    base = ['--db', pubdb, '--die', 'testdie', '--arch', ARCH,
            '--idcode', '0x04a63093', '--part', PART,
            '--frm', str(frm), '-o', out]
    assert f2b.main(base) == 0
    rframes = bitstream.frames_sequential(out, ARCH,
                                          [0x100, 0x101, 0x102])
    got = np.array(rframes[0x101], dtype=np.uint32)
    assert int(got[0]) == 5
    want = np.array(w, dtype=np.uint32)
    f2b.apply_ecc(want)
    assert np.array_equal(got, want) and int(want[45]) != 0
    assert f2b.main(base + ['--no-ecc']) == 0
    rframes = bitstream.frames_sequential(out, ARCH,
                                          [0x100, 0x101, 0x102])
    assert int(rframes[0x101][45]) == 0
    with pytest.raises(SystemExit):
        f2b.main(base + ['--mode', 'crc', '--no-crc'])


def test_cli_published_requires_idcode_and_part(pubdb, tmp_path):
    frm = tmp_path / 'in.frm'
    frm.write_text('')
    base = ['--db', pubdb, '--die', 'testdie', '--arch', ARCH,
            '--frm', str(frm), '-o', str(tmp_path / 'o.bit')]
    with pytest.raises(SystemExit, match='--idcode'):
        f2b.main(base + ['--part', PART])
    with pytest.raises(SystemExit, match='--part'):
        f2b.main(base + ['--idcode', '0x1'])


def test_cli_unknown_frame_npz(tree, tmp_path):
    npz = str(tmp_path / 'bad.npz')
    np.savez(npz,
             far=np.array([0x0000FFFF], dtype=np.uint32),
             word=np.array([0], dtype=np.uint32),
             bit=np.array([0], dtype=np.uint32))
    with pytest.raises(SystemExit, match='not in the die frame list'):
        f2b.main(['--die', 'testdie', '--npz', npz,
                  '-o', str(tmp_path / 'o.bit')])


def test_cli_negative_index_npz(tree, tmp_path):
    """A signed-dtype npz with negative word/bit is rejected: the
    range guard fires before any negative indexing could wrap into
    the wrong word (review finding F6)."""
    npz = str(tmp_path / 'neg.npz')
    np.savez(npz,
             far=np.array([0x0000FFFF], dtype=np.int64),
             word=np.array([-1], dtype=np.int64),
             bit=np.array([0], dtype=np.int64))
    with pytest.raises(SystemExit, match='outside the'):
        f2b.main(['--die', 'testdie', '--npz', npz,
                  '-o', str(tmp_path / 'o.bit')])


def test_npz_empty(tree, tmp_path):
    """An empty npz (no set bits) writes the all-zero design."""
    npz = str(tmp_path / 'empty.npz')
    np.savez(npz,
             far=np.array([], dtype=np.uint32),
             word=np.array([], dtype=np.uint32),
             bit=np.array([], dtype=np.uint32))
    out = str(tmp_path / 'o.bit')
    assert f2b.main(['--die', 'testdie', '--npz', npz, '-o', out]) == 0
    _idcode, frames2, _order = bitstream.frames_explicit(out, ARCH)
    assert all(not v.any() for v in frames2.values())


# ------------------------------------------------------- loader guards

def test_load_frm_errors(tree, tmp_path):
    _idcode, frames, order = bitstream.frames_explicit(
        tree['baseline'], ARCH)
    far0 = order[0]
    good = ','.join('0x%08X' % 0 for _ in range(WPF))
    cases = [
        (f'0x{far0:08X} ' + ','.join(['0x00000000'] * (WPF - 1)),
         'wants 93'),
        (f'0x{far0 + 1000:08X} {good}', 'not in the die frame list'),
        ('0xZZ ' + good, 'bad frame address'),
        (f'0x{far0:08X} ' + ','.join(['0x1'] * (WPF - 1)
                                     + ['notahex']), 'bad word'),
    ]
    for text, match in cases:
        p = tmp_path / 'bad.frm'
        p.write_text(text + '\n')
        with pytest.raises(SystemExit, match=match):
            f2b.load_frm(str(p), WPF, order)
    # a duplicate line with different content is rejected
    p = tmp_path / 'dup.frm'
    line_a = f'0x{far0:08X} ' + ','.join(['0x%08X' % 0] * WPF)
    line_b = f'0x{far0:08X} ' + ','.join(['0x%08X' % 1] * WPF)
    p.write_text(line_a + '\n' + line_b + '\n')
    with pytest.raises(SystemExit, match='duplicate frame'):
        f2b.load_frm(str(p), WPF, order)


def test_write_bit_guards(tmp_path):
    fr = frames5()
    with pytest.raises(SystemExit, match='not in the frame order'):
        f2b.write_bit(str(tmp_path / 'a.bit'),
                      {0x0000FFFF: fr[0]}, ARCH, ORDER5, IDCODE, PART)
    with pytest.raises(SystemExit, match='duplicate frame address'):
        f2b.write_bit(str(tmp_path / 'b.bit'), fr, ARCH,
                      ORDER5 + [ORDER5[0]], IDCODE, PART)
    with pytest.raises(SystemExit, match='unknown mode'):
        f2b.write_bit(str(tmp_path / 'c.bit'), fr, ARCH, ORDER5,
                      IDCODE, PART, mode='nope')
    with pytest.raises(SystemExit, match='Series7'):
        f2b.write_bit(str(tmp_path / 'd.bit'), {}, 'Series7',
                      [], 0, 'p')


# ------------------------------------------------- real baseline gates

def _parse_header(path):
    data = open(path, 'rb').read()
    assert data.startswith(f2b.BIT_PREFIX)
    i = 13
    tags = {}
    while data[i] != 0x65:
        tag = chr(data[i])
        ln = int.from_bytes(data[i + 1:i + 3], 'big')
        tags[tag] = data[i + 3:i + 3 + ln].rstrip(b'\x00').decode()
        i += 3 + ln
    m = re.match(r'^(.*);UserID=0XFFFFFFFF;Version=([^;]+);'
                 r'SW_CRC=([0-9a-fA-F]{8})$', tags['a'])
    assert m, tags['a']
    return dict(design=m.group(1), version=m.group(2),
                sw_crc=m.group(3), part=tags['b'], date=tags['c'],
                time=tags['d'])


@pytest.fixture(scope='module')
def xcku3p_crc():
    idcode, frames, order = bitstream.frames_explicit(
        os.path.join(REAL_BASE, 'baseline_crc.bit'), ARCH)
    return idcode, frames, order


@pytest.mark.skipif(not HAS_CRC_BASELINE,
                    reason='build/meta/base/xcku3p/baseline_crc.bit '
                           'absent')
def test_baseline_crc_roundtrip(xcku3p_crc, tmp_path):
    """Byte-exact reproduction of the Vivado per-frame-CRC baseline
    (volatile header fields passed through as-is)."""
    src = os.path.join(REAL_BASE, 'baseline_crc.bit')
    hdr = _parse_header(src)
    idcode, frames, order = xcku3p_crc
    out = str(tmp_path / 'rt.bit')
    f2b.write_bit(out, frames, ARCH, order, idcode, hdr['part'],
                  design=hdr['design'], version=hdr['version'],
                  sw_crc=hdr['sw_crc'], date=hdr['date'],
                  time=hdr['time'], mode='crc')
    assert open(out, 'rb').read() == open(src, 'rb').read()


@pytest.mark.skipif(not HAS_BULK_BASELINE,
                    reason='build/meta/base/xcku3p/baseline.bit '
                           'absent')
def test_baseline_bulk_roundtrip(xcku3p_crc, tmp_path):
    """Byte-exact reproduction of the Vivado bulk baseline."""
    src = os.path.join(REAL_BASE, 'baseline.bit')
    hdr = _parse_header(src)
    idcode, _frames, order = xcku3p_crc
    frames = bitstream.frames_sequential(src, ARCH, order)
    out = str(tmp_path / 'rt.bit')
    f2b.write_bit(out, frames, ARCH, order, idcode, hdr['part'],
                  design=hdr['design'], version=hdr['version'],
                  sw_crc=hdr['sw_crc'], date=hdr['date'],
                  time=hdr['time'], mode='bulk')
    assert open(out, 'rb').read() == open(src, 'rb').read()