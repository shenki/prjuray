#!/usr/bin/env python3
# Copyright 2020-2026 F4PGA Authors
# SPDX-License-Identifier: Apache-2.0
"""Frames -> .bit writer: the container side of the round-trip (the
reading direction is bitstream.frames_explicit / frames_sequential via
bit2fasm; this is the missing inverse, hwplan W5).

Usage:
  frames2bit.py (--die <die> | --db <root> --die <die> [--arch <arch>])
      (--npz FILE | --frm FILE) -o FILE [options]

Inputs (exactly one):

  --npz FILE   bits.npz design-directory shape: far/word/bit arrays of
               the set bits (fasm2frames --npz / run_designs output;
               by that convention the arrays carry the non-ECC bits)
  --frm FILE   prjxray's .frm convention (fasm2frames --frm output):
               '0x<addr> <w0>,<w1>,...' one line per frame at the
               architecture's word count

Die resolution mirrors bit2fasm.resolve: build-tree mode (--die of the
die registry; the die baseline gives the frame order and the IDCODE),
published-DB mode (an explicit --db at a database checkout; the frame
order is synthesized from the tilegrid's region bases -- the 5B
FrameMap convention -- and --idcode/--part are required because the
published database carries no baseline).  A device name of a die group
(xcku5p of the xcku3p group) resolves to the group.

The output is always dense: every frame of the resolved frame order is
written (missing frames zero-fill), because a configuration bitstream
must carry every frame.  Two packet layouts are emitted, both
byte-reproduced from the Vivado baselines in build/meta/base:

  --mode crc            the per-frame-checkpoint layout of
                        baseline_crc.bit: FDRI/FAR/CRC triplets in
                        device frame order, the last frame repeated at
                        every run end (a run ends where the frame
                        order's block/half/row fields change -- the
                        frames_sequential padding rule), a CMD=WCFG
                        re-arm between runs, and the tail's
                        NULL/MASK/CTL1/CRC block.
  --mode bulk (default) the layout of baseline.bit: one long FDRI
                        write (Type-1 header with count 0 + Type-2)
                        over the frame order with two zero padding
                        frames per run change and two at the end, one
                        CRC checkpoint, and the startup tail.

CRC: the checkpoint values are the running stream CRC of crc.py
(configuration_crc_checks semantics: coverage starts at RCRC, every
write packet's data words are hashed with their register address, the
CRC register writes are recorded and then folded, NOOP/read packets are
not hashed).  Folding a checkpoint value into the state is the identity
(icap_crc(0, s, s) == 0), so each checkpoint resets the running CRC --
the reason the tail checkpoint values are identical across dies and
layouts.  --no-crc omits the CRC register writes entirely (the device
recomputes and compares on the fly; crc.py strip's semantics).

Header: the Vivado container (docs/format/bitstream_container.rst):
13-byte prefix, TLVs 'a' design / 'b' part / 'c' date / 'd' time
(2-byte BE length, NUL-terminated), then 'e' with a 4-byte BE payload
length (no 2-byte TLV length -- the shape bitinspect.parse_container
cannot read back; this writer and the round-trip test parse it
directly).  The design TLV is '<design>;UserID=0XFFFFFFFF;Version=<ver>;
SW_CRC=<hex8>'.  SW_CRC is a Vivado-internal checksum whose algorithm
is not documented in the repo; the writer emits the --sw-crc value
(default 00000000) and the baseline round-trip test passes the
baseline's own value.  Date defaults to the current local date in
Vivado's format (%Y/%m/%d), time %H:%M:%S.

ECC: --ecc recomputes the UltraScale+ frame ECC (word 45 and word 46
bits 0-15, the prjxray odd-parity expansion of the legacy
tools/assemble.cpp add_frame_ecc) from the frame data.  The formula is
verified against a real non-empty Vivado US+ stream (every nonzero
frame's stored ECC reproduced exactly); it is UltraScale+-only -- the
other architectures lay their ECC bits out differently.

Limitations (honest ones):

* Series7 is out of scope: its container differs (single leading NOOP,
  COR0=0x02003fe5, MASK/CTL0=0x401/0x501, a different startup tail).
* The IDCODE is the die's registry value (DieFrames.idcode from the
  die baseline).  xcku5p shares the xcku3p tile grid but carries its
  own IDCODE (0x04a62093 vs 0x04a63093); writing for a KU5P part with
  --die xcku3p needs --idcode 0x04a62093 to match Vivado's xcku5p
  output (Vivado itself imports the KU5P evaluation boards as xcku3p).
* The run-end duplicate frames repeat the run's last frame.  In every
  observed Vivado output that frame and its duplicate are zero, but
  the database places features there (block RAM contents among them),
  so a zero duplicate could clear configuration data.
* Published-DB mode writes the region-frame order of the tilegrid, not
  the full device order; a full device-order stream (bit2fasm's
  published-DB reader input) must come from build-tree mode.
"""
import argparse
import datetime
import json
import os
import sys
import zipfile

import numpy as np

import bit2fasm
import bitstream
import crc as crcmod
import designdata as DD
import fasmasm

# Container constants (docs/format/bitstream_container.rst; the values
# are the Vivado baselines' own).
SYNC = 0xAA995566
PREAMBLE_WORDS = ([0xFFFFFFFF] * 16 + [0x000000BB, 0x11220044]
                  + [0xFFFFFFFF] * 2)
BIT_PREFIX = bytes([0x00, 0x09, 0x0F, 0xF0, 0x0F, 0xF0, 0x0F, 0xF0,
                    0x0F, 0xF0, 0x00, 0x00, 0x01])

OP_NOOP, OP_WRITE = 0, 2
NOOP_HEADER = (1 << 29) | (OP_NOOP << 27)   # 0x20000000

# Register addresses (UG570 Table 9-19; schemas/registers.yaml).
REG_CRC, REG_FAR, REG_FDRI, REG_CMD = 0x00, 0x01, 0x02, 0x04
REG_CTL0, REG_MASK = 0x05, 0x06
REG_COR0, REG_IDCODE, REG_COR1 = 0x09, 0x0C, 0x0E
REG_WBSTAR, REG_TIMER, REG_RBCRC, REG_CTL1 = 0x10, 0x11, 0x13, 0x18

# CMD opcodes (UG570 Table 9-22; crc.py's CMD_WCFG/CMD_RCRC).
CMD_NULL, CMD_WCFG = 0x00, 0x01
CMD_DGHIGH_LFRM, CMD_START, CMD_RCRC = 0x03, 0x05, 0x07
CMD_SWITCH, CMD_GRESTORE, CMD_DESYNC = 0x09, 0x0A, 0x0D
CMD_US_EXTRA = 0x15   # UltraScale startup step, not in Table 9-22

# Per-architecture template constants, all read off the Vivado
# baselines (build/meta/base/<die>/baseline*.bit).
TEMPLATES = {
    'UltraScalePlus': dict(
        cor0=0x38003FE5, cor1=0x00400000,
        mask_pre=0x00200000, ctl1_pre=0x00200000,
        ctl0=0x00000101, mask_post=0x00000101,
        tail_far=0x07FC0000, us_extra_cmd=False,
    ),
    'UltraScale': dict(
        cor0=0x38003FE5, cor1=0x00400000,
        mask_pre=0x00200000, ctl1_pre=0x00200000,
        ctl0=0x00000101, mask_post=0x00000101,
        tail_far=0x03BE0000, us_extra_cmd=True,
    ),
}


def t1(reg, op, cnt):
    """Type 1 packet header (UG570 Table 9-16)."""
    return (1 << 29) | (op << 27) | ((reg & 0x1F) << 13) | (cnt & 0x7FF)


def t2(op, cnt):
    """Type 2 packet header (UG570 Table 9-18)."""
    return (2 << 29) | (op << 27) | (cnt & 0x7FFFFFF)


def _tlv(tag, value):
    """A container TLV: tag, 2-byte BE length (NUL included), value."""
    return tag + len(value).to_bytes(2, 'big') + value


# ---------------------------------------------------------------------------
# ECC (UltraScale+ only; the legacy tools/assemble.cpp expansion)
# ---------------------------------------------------------------------------

def _ecc_bit_value(word, bit):
    """One data bit's contribution to the 48-bit frame ECC.

    Offset = ((word + 163) << 3) | nibble, odd parity into bit 11,
    expanded one bit per nibble lane (positions 4*i) and shifted by
    the bit's position within its nibble (prjxray's expansion)."""
    offset = ((word + 163) << 3) | (bit // 4)
    offset ^= 1 << 11
    for i in range(11):
        if offset & (1 << i):
            offset ^= 1 << 11
    out = 0
    for i in range(12):
        if offset & (1 << i):
            out |= 1 << (4 * i)
    return out << (bit % 4)


def frame_ecc(words):
    """The 48-bit ECC of a UltraScale+ frame: word 45 [31:0] followed
    by word 46 [15:0] (bitstream.is_ecc_bit's region).  Word 45 and
    word 46 bits 0-15 are the ECC region itself (skipped); word 46
    bits 16-31 are ordinary data."""
    ecc = 0
    for word in range(len(words)):
        w = int(words[word])
        if not w:
            continue
        if word == 45:
            continue
        lo = 16 if word == 46 else 0
        for i in range(lo, 32):
            if (w >> i) & 1:
                ecc ^= _ecc_bit_value(word, i)
    return ecc & 0xFFFFFFFFFFFF


def apply_ecc(words):
    """Clear the ECC region and recompute it in place (UltraScale+)."""
    words[45] = 0
    w46 = int(words[46]) & 0xFFFF0000   # keep bits 16-31 (not ECC)
    ecc = frame_ecc(words)
    words[45] = ecc & 0xFFFFFFFF
    words[46] = w46 | (ecc >> 32)


# ---------------------------------------------------------------------------
# the word stream with running CRC
# ---------------------------------------------------------------------------

class Stream:
    """The post-sync packet stream with crc.py's running CRC state.

    Folding mirrors crc.configuration_crc_checks: coverage starts at
    RCRC (which resets and is not hashed), every write packet's data
    words are hashed with their register address, NOOP packets are not
    hashed.  A CRC register write records the running value and is then
    folded like any other write -- folding a checkpoint into the state
    is the identity (icap_crc(0, s, s) == 0), so the state resets to 0
    at every checkpoint, as the device does."""

    def __init__(self, crc_enabled=True):
        self.chunks = []
        self.crc = 0
        self.crc_enabled = crc_enabled
        self.covered = False
        self.checkpoints = 0

    def noop(self):
        self.chunks.append(np.array([NOOP_HEADER], dtype=np.uint32))

    def write(self, reg, vals):
        vals = np.asarray(vals, dtype=np.uint32).ravel()
        n = len(vals)
        if n == 1:
            self.chunks.append(np.array([t1(reg, OP_WRITE, 1)],
                                        dtype=np.uint32))
        elif n == 0:
            self.chunks.append(np.array([t1(reg, OP_WRITE, 0)],
                                        dtype=np.uint32))
        else:
            if n > 0x7FF:
                # long write: Type-1 header with count 0 + Type-2
                self.chunks.append(np.array(
                    [t1(reg, OP_WRITE, 0), t2(OP_WRITE, n)],
                    dtype=np.uint32))
            else:
                self.chunks.append(np.array([t1(reg, OP_WRITE, n)],
                                            dtype=np.uint32))
        self.chunks.append(vals)
        if self.covered:
            for v in vals.tolist():
                if reg == REG_CMD and v == crcmod.CMD_RCRC:
                    self.crc = 0
                    continue
                self.crc = crcmod.icap_crc(reg, v, self.crc)

    def cmd(self, code):
        self.write(REG_CMD, [code])

    def checkpoint(self):
        """One CRC register write carrying the running value."""
        if not self.crc_enabled:
            return
        self.write(REG_CRC, [self.crc])
        self.checkpoints += 1

    def words(self):
        return np.concatenate(self.chunks).astype('>u4')


# ---------------------------------------------------------------------------
# input loaders
# ---------------------------------------------------------------------------

def load_npz(path, wpf, order):
    """bits.npz (far/word/bit) -> {far: uint32[wpf]}, dense over order."""
    try:
        z = np.load(path)
    except (OSError, ValueError, zipfile.BadZipFile) as e:
        raise SystemExit(f'error: cannot load {path}: {e}')
    for key in ('far', 'word', 'bit'):
        if key not in z.files:
            raise SystemExit(f'error: {path}: npz without a '
                             f'{key!r} array (bits.npz shape)')
    frames = {int(f): np.zeros(wpf, dtype=np.uint32) for f in order}
    far = z['far']
    word = z['word']
    bit = z['bit']
    if not (len(far) == len(word) == len(bit)):
        raise SystemExit(f'error: {path}: far/word/bit length mismatch')
    if len(word):
        bad = np.flatnonzero((word < 0) | (word >= wpf)
                             | (bit < 0) | (bit >= 32))
        if len(bad):
            i = int(bad[0])
            raise SystemExit(f'error: {path}: bit {int(word[i])}:'
                             f'{int(bit[i])} outside the {wpf}-word '
                             f'frame')
    unknown = {int(f) for f in np.unique(far)} - set(frames)
    if unknown:
        first = min(unknown)
        raise SystemExit(f'error: {path}: frame address {first:08x} '
                         f'not in the die frame list ({len(unknown)} '
                         f'unknown frame(s))')
    for f, w, b in zip(far.tolist(), word.tolist(), bit.tolist()):
        frames[f][w] |= np.uint32(1 << b)
    return frames


def load_frm(path, wpf, order):
    """prjxray .frm text -> {far: uint32[wpf]}, dense over order."""
    frames = {int(f): np.zeros(wpf, dtype=np.uint32) for f in order}
    seen = set()
    with open(path) as f:
        for lineno, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            addr_s, _, words_s = line.partition(' ')
            try:
                addr = int(addr_s, 16)
            except ValueError:
                raise SystemExit(f'error: {path}:{lineno}: bad frame '
                                 f'address {addr_s!r}')
            if addr not in frames:
                raise SystemExit(f'error: {path}:{lineno}: frame '
                                 f'address {addr:08x} not in the die '
                                 f'frame list')
            try:
                words = [int(w, 16) for w in words_s.split(',')]
            except ValueError:
                raise SystemExit(f'error: {path}:{lineno}: bad word '
                                 f'in frame {addr:08x}')
            if len(words) != wpf:
                raise SystemExit(f'error: {path}:{lineno}: frame '
                                 f'{addr:08x} carries {len(words)} '
                                 f'words, the architecture wants '
                                 f'{wpf}')
            if any(w < 0 or w > 0xFFFFFFFF for w in words):
                raise SystemExit(f'error: {path}:{lineno}: word out '
                                 f'of range in frame {addr:08x}')
            arr = np.array(words, dtype=np.uint32)
            if addr in seen:
                if not np.array_equal(frames[addr], arr):
                    raise SystemExit(f'error: {path}:{lineno}: '
                                     f'duplicate frame {addr:08x} with '
                                     f'different content')
            else:
                seen.add(addr)
                frames[addr] = arr
    return frames


# ---------------------------------------------------------------------------
# die / frame-order resolution
# ---------------------------------------------------------------------------

def resolve_die(args):
    """(arch, order, idcode, part, die label) of the run.

    Build-tree mode: the die registry resolves --die (or --part's
    device); the die's baseline_crc.bit gives the frame order and the
    IDCODE (designdata.DieFrames).  Published-DB mode: --db at a
    database checkout, the order synthesized from the tilegrid's region
    bases (fasmasm.FrameMap), --idcode and --part required.  A --die
    that names a device of a die group (xcku5p) resolves to the group
    (xcku3p)."""
    registry = bit2fasm.load_registry()
    if args.die and args.die not in registry:
        for d in registry.values():
            if args.die in d.devices:
                args.die = d.name
                break
    mode, die, arch, dbdir, die_name = bit2fasm.resolve(args, args.part)
    if arch not in bitstream.ARCHES:
        raise SystemExit(f'error: unknown architecture {arch}')
    if arch == 'Series7':
        raise SystemExit('error: frames2bit does not support Series7 '
                         '(the 7-series container differs: single '
                         'leading NOOP, COR0=0x02003fe5, '
                         'MASK/CTL0=0x401/0x501, a different startup '
                         'tail; W5 targets UltraScale/UltraScale+)')
    if mode == 'tree':
        if args.arch is not None and args.arch != die.arch:
            raise SystemExit(f'error: --arch {args.arch} conflicts with '
                             f'the die registry (die {die.name} is '
                             f'{die.arch})')
        baseline = os.path.join(die.base_dir, 'baseline_crc.bit')
        if not os.path.exists(baseline):
            raise SystemExit(f'error: die baseline not found: '
                             f'{baseline} (build-tree mode reads the '
                             f'frame order and IDCODE from it)')
        df = DD.DieFrames(die)
        part = args.part or die.part
        idcode = df.idcode
        if args.idcode is not None:
            idcode = _check_idcode(args.idcode)
        return arch, list(df.frames), idcode, part, die.name
    tiles_path = os.path.join(dbdir, die_name, 'tilegrid.json')
    if not os.path.exists(tiles_path):
        raise SystemExit(f'error: no tilegrid at {tiles_path}')
    if args.idcode is None:
        raise SystemExit('error: published-DB mode has no die baseline: '
                         '--idcode is required (the device IDCODE, e.g. '
                         '0x04a63093 for xcku3p)')
    if args.part is None:
        raise SystemExit('error: published-DB mode has no die registry: '
                         '--part is required (the header part name, e.g. '
                         'xcku3p-ffva676-1-e)')
    tiles = json.load(open(tiles_path))
    order = fasmasm.FrameMap(tiles, arch).order
    return arch, [int(f) for f in order], _check_idcode(args.idcode), \
        args.part, die_name


def _check_idcode(text):
    try:
        v = int(text, 0)
    except ValueError:
        raise SystemExit(f'error: bad --idcode {text!r} (hex, e.g. '
                         f'0x04a63093)')
    if not 0 <= v <= 0xFFFFFFFF:
        raise SystemExit(f'error: --idcode {text!r} out of 32-bit range')
    return v


# ---------------------------------------------------------------------------
# the writer
# ---------------------------------------------------------------------------

def run_changes(order, arch):
    """Indices k where the order's block/half/row fields change between
    order[k] and order[k+1] -- the frames_sequential padding rule, and
    the run boundaries of the per-frame-CRC layout (verified against
    every die's baseline: the duplicate-FAR values are exactly the run
    ends, the run starts and the last frame)."""
    return [k for k in range(len(order) - 1)
            if bitstream.far_fields(arch, order[k])[:3]
            != bitstream.far_fields(arch, order[k + 1])[:3]]


def _prefix(s, tpl, order, idcode, bulk):
    """The configuration preamble up to the first frame write."""
    s.noop()
    s.noop()
    s.write(REG_TIMER, [0])
    s.write(REG_WBSTAR, [0])
    s.cmd(CMD_NULL)
    s.noop()
    s.cmd(CMD_RCRC)          # CRC coverage starts here (state = 0)
    s.covered = True
    s.noop()
    s.noop()
    s.write(REG_FAR, [0])
    s.write(REG_RBCRC, [0])
    s.write(REG_COR0, [tpl['cor0']])
    s.write(REG_COR1, [tpl['cor1']])
    s.write(REG_IDCODE, [idcode])
    s.cmd(CMD_SWITCH)
    s.noop()
    s.write(REG_MASK, [1])
    s.write(REG_CTL0, [tpl['ctl0']])
    if bulk:
        # the bulk layout disarms the mask/CTL1 bits the CRC layout
        # keeps set, and orders FAR/WCFG the other way round
        s.write(REG_MASK, [0])
        s.write(REG_CTL1, [0])
        for _ in range(8):
            s.noop()
        s.write(REG_FAR, [order[0]])
        s.cmd(CMD_WCFG)
        s.noop()
    else:
        s.write(REG_MASK, [tpl['mask_pre']])
        s.write(REG_CTL1, [tpl['ctl1_pre']])
        for _ in range(8):
            s.noop()
        s.cmd(CMD_WCFG)
        s.noop()
        s.write(REG_FAR, [order[0]])


def _tail(s, tpl, bulk):
    """The startup tail: the CRC-block (crc layout only), GRESTORE, the
    UltraScale extra step, DGHIGH/LFRM, START, the post-start register
    block with the second checkpoint, DESYNC, NOOP pad."""
    if not bulk:
        s.cmd(CMD_NULL)
        s.noop()
        s.noop()
        s.write(REG_MASK, [tpl['mask_pre']])
        s.write(REG_CTL1, [0])
        s.checkpoint()
    s.noop()
    s.noop()
    s.cmd(CMD_GRESTORE)
    s.noop()
    s.noop()
    if tpl['us_extra_cmd']:
        s.cmd(CMD_US_EXTRA)
        for _ in range(20):
            s.noop()
    s.cmd(CMD_DGHIGH_LFRM)
    for _ in range(20):
        s.noop()
    s.cmd(CMD_START)
    s.noop()
    s.write(REG_FAR, [tpl['tail_far']])
    s.write(REG_MASK, [tpl['mask_post']])
    s.write(REG_CTL0, [tpl['ctl0']])
    s.checkpoint()
    s.noop()
    s.noop()
    s.cmd(CMD_DESYNC)
    for _ in range(400):
        s.noop()


def write_bit(path, frames, arch, order, idcode, part,
              design='netlist_EMPTY', version='2025.2',
              sw_crc='00000000', date=None, time=None,
              mode='crc', crc=True, ecc=False):
    """Write the .bit at *path*; returns a summary dict.

    *frames* maps frame address -> wpf uint32 words; *order* is the
    device frame order (the stream's frame sequence); every frame of
    *order* is written, missing ones zero-fill.  See the module
    docstring for the layouts, the CRC model and the limitations."""
    if arch not in bitstream.ARCHES:
        raise SystemExit(f'error: unknown architecture {arch}')
    if arch == 'Series7':
        raise SystemExit('error: frames2bit does not support Series7')
    if mode not in ('crc', 'bulk'):
        raise SystemExit(f"error: unknown mode {mode!r} (crc/bulk)")
    if ecc and arch != 'UltraScalePlus':
        raise SystemExit('error: --ecc is UltraScale+-only (the ECC '
                         'layout differs per architecture)')
    if len(set(order)) != len(order):
        raise SystemExit('error: duplicate frame address in the frame '
                         'order')
    if not order:
        raise SystemExit('error: empty frame order')
    tpl = TEMPLATES[arch]
    wpf = bitstream.ARCHES[arch]['words']
    known = set(order)
    for far in frames:
        if far not in known:
            raise SystemExit(f'error: frame {far:08x} is not in the '
                             f'frame order')
    zeros = np.zeros(wpf, dtype=np.uint32)
    s = Stream(crc_enabled=crc)

    def frame_words(far):
        w = frames.get(far, zeros)
        if ecc:
            w = np.array(w, dtype=np.uint32, copy=True)
            apply_ecc(w)
        return w

    _prefix(s, tpl, order, idcode, bulk=mode == 'bulk')
    if mode == 'bulk':
        # one long FDRI over the padded frame sequence: two zero
        # frames per run change, two at the end (the bulk padding the
        # frames_sequential reader skips)
        changes = set(run_changes(order, arch))
        stream = []
        for k, far in enumerate(order):
            stream.append(frame_words(far))
            if k in changes:
                stream.append(zeros)
                stream.append(zeros)
        stream.append(zeros)
        stream.append(zeros)
        n_words = len(stream) * wpf
        if n_words > 0x7FFFFFF:
            raise SystemExit('error: frame stream too long for a '
                             'Type-2 packet count')
        s.write(REG_FDRI, np.concatenate(stream))
        s.checkpoint()
    else:
        ends = set(run_changes(order, arch))
        last = len(order) - 1
        for k, far in enumerate(order):
            s.write(REG_FDRI, frame_words(far))
            s.write(REG_FAR, [far])
            s.checkpoint()
            if k in ends or k == last:
                # the run-end duplicate: the frame again at the same
                # FAR, then -- when another run follows -- the WCFG
                # re-arm and the next run's explicit FAR.  Vivado's
                # duplicates are zero because its run-end frames are;
                # repeating the frame's own content is the same stream
                # then, and loses nothing when the frame carries data
                # (block RAM contents, the last column of a row),
                # whether the device takes the duplicate as a write or
                # as a flush of the frame before it.
                s.write(REG_FDRI, frame_words(far))
                s.write(REG_FAR, [far])
                s.checkpoint()
                if k != last:
                    s.cmd(CMD_WCFG)
                    s.noop()
                    s.write(REG_FAR, [order[k + 1]])
    _tail(s, tpl, bulk=mode == 'bulk')

    words = s.words()
    payload = (np.array(PREAMBLE_WORDS + [SYNC], dtype='>u4').tobytes()
               + words.tobytes())
    design_s = (f'{design};UserID=0XFFFFFFFF;Version={version};'
                f'SW_CRC={sw_crc}')
    now = datetime.datetime.now()
    date = date or now.strftime('%Y/%m/%d')
    time = time or now.strftime('%H:%M:%S')
    header = BIT_PREFIX
    header += _tlv(b'a', design_s.encode('ascii') + b'\x00')
    header += _tlv(b'b', part.encode('ascii') + b'\x00')
    header += _tlv(b'c', date.encode('ascii') + b'\x00')
    header += _tlv(b'd', time.encode('ascii') + b'\x00')
    header += b'e' + len(payload).to_bytes(4, 'big') + payload
    with open(path, 'wb') as f:
        f.write(header)
    return dict(bytes=len(header), frames=len(order), mode=mode,
                crc=s.checkpoints if crc else 0)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main(argv=None):
    ap = argparse.ArgumentParser(
        description='frames -> .bit (docs/format/bitstream_container.'
                    'rst); the inverse reading direction is bit2fasm.')
    ap.add_argument('--die', default=None,
                    help='die of the die registry (build-tree mode) or '
                         'a die directory of --db (published-DB mode)')
    ap.add_argument('--db', default=None, metavar='DIR',
                    help='database root -- an explicit --db means '
                         'published-DB mode (no build tree needed; '
                         '--idcode and --part required)')
    ap.add_argument('--arch', default=None,
                    help='override the architecture (UltraScale / '
                         'UltraScalePlus)')
    ap.add_argument('--npz', default=None, metavar='FILE',
                    help='bits.npz input (far/word/bit set bits)')
    ap.add_argument('--frm', default=None, metavar='FILE',
                    help='prjxray .frm input (one line per frame)')
    ap.add_argument('-o', '--out', required=True, metavar='FILE',
                    help='the .bit to write')
    ap.add_argument('--mode', default='bulk', choices=('crc', 'bulk'),
                    help='packet layout: the bulk long-FDRI stream '
                         '(default, baseline.bit shape: what Vivado '
                         'writes by default) or per-frame CRC '
                         'checkpoints (baseline_crc.bit shape)')
    ap.add_argument('--no-crc', action='store_true',
                    help='omit the CRC register writes (bulk mode '
                         'only: the crc layout enables the per-frame '
                         'check it would then never satisfy)')
    ap.add_argument('--ecc', dest='ecc', action='store_true',
                    default=None,
                    help='recompute the UltraScale+ frame ECC from the '
                         'frame data (word 45 / word 46 bits 0-15); '
                         'the default on UltraScale+')
    ap.add_argument('--no-ecc', dest='ecc', action='store_false',
                    help='write the ECC words as the input has them')
    ap.add_argument('--part', default=None,
                    help='header part-name override (published-DB mode '
                         'requires it)')
    ap.add_argument('--idcode', default=None, metavar='HEX',
                    help='IDCODE override (published-DB mode requires '
                         'it; default: the die baseline\'s value)')
    ap.add_argument('--design', default=None,
                    help='design name of the header (default: the '
                         'input file stem)')
    ap.add_argument('--version', default='2025.2',
                    help='Vivado version string of the design TLV '
                         '(default 2025.2, the corpus Vivado)')
    ap.add_argument('--sw-crc', default='00000000', metavar='HEX8',
                    help='SW_CRC field of the design TLV (a '
                         'Vivado-internal checksum; the default is a '
                         'placeholder -- the round-trip test passes '
                         'the baseline\'s own value)')
    ap.add_argument('--date', default=None,
                    help='header date (default: today, %%Y/%%m/%%d)')
    ap.add_argument('--time', default=None,
                    help='header time (default: now, %%H:%%M:%%S)')
    args = ap.parse_args(argv)

    if bool(args.npz) == bool(args.frm):
        ap.error('exactly one input is required: --npz or --frm')
    path = args.npz or args.frm
    if not os.path.exists(path):
        raise SystemExit(f'error: input not found: {path}')

    if args.no_crc and args.mode != 'bulk':
        ap.error('--no-crc needs --mode bulk')

    arch, order, idcode, part, die_name = resolve_die(args)
    if args.ecc is None:
        args.ecc = arch == 'UltraScalePlus'
    wpf = bitstream.ARCHES[arch]['words']
    if args.npz:
        frames = load_npz(path, wpf, order)
    else:
        frames = load_frm(path, wpf, order)
    design = args.design or os.path.splitext(os.path.basename(path))[0]
    summary = write_bit(args.out, frames, arch, order, idcode, part,
                        design=design, version=args.version,
                        sw_crc=args.sw_crc, date=args.date,
                        time=args.time, mode=args.mode,
                        crc=not args.no_crc, ecc=args.ecc)
    print(f'{die_name}: wrote {args.out} ({summary["bytes"]} bytes, '
          f'{summary["frames"]} frames, mode {summary["mode"]}, '
          f'{summary["crc"]} CRC checkpoints)')
    return 0


if __name__ == '__main__':
    sys.exit(main())