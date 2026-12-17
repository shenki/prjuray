# Copyright 2020-2026 F4PGA Authors
# SPDX-License-Identifier: Apache-2.0
"""Shared fixtures: sys.path setup and a synthetic UltraScale+ bitstream
builder that mimics the UG570 Table 9-15 (KU040) configuration flow.

The builder folds the running CRC with explicit ``icap_crc`` calls in exact
stream order (every write packet's data words after RCRC, RCRC itself and
NOOPs excluded, CRC register writes folded after being recorded), so the
expected checkpoints are computed independently of the inspector's walking
logic.  Regression anchor: the CRC core itself is cross-checked against the
compiled prjxray C++ reference in test_crc.py.
"""
import os
import sys

import numpy as np
import pytest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GEN_PYTHON = os.path.join(REPO_ROOT, 'generic', 'python')
if GEN_PYTHON not in sys.path:
    sys.path.insert(0, GEN_PYTHON)

from crc import icap_crc, REG_CRC, REG_FAR, REG_FDRI, REG_CMD  # noqa: E402

BIT_PREFIX = bytes([0x00, 0x09, 0x0F, 0xF0, 0x0F, 0xF0, 0x0F, 0xF0,
                    0x0F, 0xF0, 0x00, 0x00, 0x01])

NOOP = 0x20000000
SYNC = 0xAA995566


def t1(reg, op, cnt):
    """Type 1 packet header (UG570 Table 9-16)."""
    return (1 << 29) | (op << 27) | ((reg & 0x1F) << 13) | (cnt & 0x7FF)


def t2(op, cnt):
    """Type 2 packet header (UG570 Table 9-18)."""
    return (2 << 29) | (op << 27) | (cnt & 0x7FFFFFF)


def _tlv(tag, value):
    return tag + len(value).to_bytes(2, 'big') + value


def make_far(arch, block, row, col, minor):
    if arch == 'UltraScalePlus':
        return (block << 24) | (row << 18) | (col << 8) | minor
    if arch == 'UltraScale':
        return (block << 23) | (row << 17) | (col << 7) | minor
    return (block << 23) | (row << 17) | (col << 7) | minor  # half=0


def build_words(nframes=3, with_crc=True, arch='UltraScalePlus',
                far0=(0, 0, 100)):
    """Build the post-sync word stream of a synthetic bitstream.

    Returns ``(words, crc1, crc2, frames)`` where ``frames`` maps
    FAR -> frame word list and ``crc1``/``crc2`` are the expected CRC
    register checkpoint values (``None`` when ``with_crc`` is False).

    Flow mirrors UG570 Table 9-15: TIMER, WBSTAR, CMD=NULL, RCRC, FAR=0,
    reg 0x13, COR0, COR1, IDCODE, SWITCH, MASK/CTL0/MASK/CTL1, per-frame
    (FAR, WCFG, FDRI, FAR), CRC1, GRESTORE, DGHIGH/LFRM, START, FAR, MASK,
    CTL0, CRC2, DESYNC.
    """
    wpf = {'UltraScalePlus': 93, 'UltraScale': 123, 'Series7': 101}[arch]

    words = []
    frames = {}
    state = {'crc': None}  # running CRC; None until RCRC

    def fold(reg, value):
        if state['crc'] is not None:
            state['crc'] = icap_crc(reg, value, state['crc'])

    def wr(reg, vals):
        """Emit one write packet; long writes use Type1(cnt=0)+Type2."""
        vals = [int(v) for v in vals]
        if len(vals) == 1:
            words.append(t1(reg, 2, 1))
            words.append(vals[0])
        elif len(vals) > 1:
            words.append(t1(reg, 2, 0))
            words.append(t2(2, len(vals)))
            words.extend(vals)
        else:
            words.append(t1(reg, 2, 0))
        for v in vals:
            fold(reg, v)

    def cmd(code):
        wr(REG_CMD, [code])

    words.append(NOOP)
    words.append(NOOP)
    wr(0x11, [0x00000000])           # TIMER
    wr(0x10, [0x00000000])           # WBSTAR
    cmd(0x00)                         # CMD=NULL
    cmd(0x07)                         # CMD=RCRC — CRC coverage begins
    state['crc'] = 0                  # RCRC resets; itself not hashed
    wr(REG_FAR, [0x00000000])
    wr(0x13, [0x00000000])           # RBCRC_SW ("reserved" in UG570 flow)
    wr(0x09, [0x02003FE5])           # COR0 (KU040 sample value)
    wr(0x0E, [0x00000000])           # COR1
    wr(0x0C, [0x04B31093])           # IDCODE (VU9P-style)
    cmd(0x09)                         # CMD=SWITCH
    wr(0x06, [0x00000000])           # MASK
    wr(0x05, [0x00000501])           # CTL0
    wr(0x06, [0x00000000])           # MASK
    wr(0x18, [0x00000000])           # CTL1

    b, r, c = far0
    for i in range(nframes):
        addr = make_far(arch, b, r + i, c, 0)
        frame = [((i * 31 + w) * 2654435761) & 0xFFFFFFFF
                 for w in range(wpf)]
        frames[addr] = frame
        wr(REG_FAR, [addr])
        cmd(0x01)                     # WCFG
        wr(REG_FDRI, frame)           # long write: T1(cnt=0) + T2 + words
        wr(REG_FAR, [addr])           # FAR after frame

    crc1 = state['crc'] if with_crc else None
    crc2 = None
    if with_crc:
        wr(REG_CRC, [crc1])           # checkpoint 1 (wr folds it after)
    cmd(0x0A)                         # GRESTORE
    cmd(0x03)                         # DGHIGH/LFRM
    cmd(0x05)                         # START
    words.append(NOOP)
    wr(REG_FAR, [make_far(arch, 1, 5, 200, 0)])
    wr(0x06, [0x00000100])           # MASK (protect GLUTMASK_B)
    wr(0x05, [0x00000501])           # CTL0
    if with_crc:
        crc2 = state['crc']
        wr(REG_CRC, [crc2])           # checkpoint 2
    cmd(0x0D)                         # DESYNC
    words.append(NOOP)
    words.append(NOOP)
    return words, crc1, crc2, frames


def build_bit_file(path, nframes=3, with_crc=True, arch='UltraScalePlus',
                   part='xcku3p-sfvc784-1-e', design='synthetic-test'):
    """Write a complete synthetic .bit file.

    Returns ``(words, crc1, crc2, frames)`` for the payload.
    """
    words, crc1, crc2, frames = build_words(nframes, with_crc, arch)
    preamble = ([0xFFFFFFFF] * 16 + [0x000000BB, 0x11220044]
                + [0xFFFFFFFF] * 2)
    payload_words = preamble + [SYNC] + words
    payload = np.array(payload_words, dtype='>u4').tobytes()
    header = BIT_PREFIX
    header += _tlv(b'a', design.encode() + b'\x00')
    header += _tlv(b'b', part.encode() + b'\x00')
    header += _tlv(b'c', b'12-17-2026')
    header += _tlv(b'd', b'14:00:00')
    header += _tlv(b'e', len(payload).to_bytes(4, 'big') + payload)
    with open(path, 'wb') as f:
        f.write(header)
    return words, crc1, crc2, frames


@pytest.fixture
def synthetic_bit(tmp_path):
    """Factory fixture: build synthetic .bit files under tmp_path."""
    def _build(name='test.bit', **kw):
        path = os.path.join(str(tmp_path), name)
        return path, build_bit_file(path, **kw)
    return _build