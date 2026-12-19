# Copyright 2020-2026 F4PGA Authors
# SPDX-License-Identifier: Apache-2.0
"""Xilinx bitstream CRC-32C (Castagnoli) implementation.

The bitstream CRC covers a stream of ``(5-bit register address, 32-bit data
word)`` pairs, LSB-first, with the reflected CRC-32C polynomial.  This is a
faithful Python port of the reference implementation in Project X-Ray
(``lib/include/prjxray/xilinx/xc7series/crc.h``, ISC license), cross-checked
against the independent formulation in
``amsimone/open-xilinx-bitstream-definitions`` (``src/configuration_crc.rs``).

Two CRC flavours exist on UltraScale/UltraScale+ (and 7-series):

* **Stream CRC** — the checkpoint values written to the CRC register
  (address ``00000``) after the frame data and after the startup packets.
  Coverage begins at the ``RCRC`` command; every write packet's data words
  are hashed together with the packet's register address; NOOP and read
  packets are not hashed.  See :func:`configuration_crc_checks`.

* **Per-frame CRC** — the SEM IP golden signature (``FRAME_ECCE3``/
  ``FRAME_ECCE4`` adjacent, UG570 Ch.10, XAPP1261).  Each frame's CRC
  hashes ``CMD=WCFG``, ``FAR``, every ``FDRI`` word and ``FAR`` again.
  See :func:`frame_crc`.

Note that UG570 documents the mechanism but *not* the polynomial; the
algorithm here is the reverse-engineered one verified against real bitstreams
by the prjxray/amsimone projects.

Usage as a script::

    crc.py verify <file.bit>        # check stored CRC values against computed
    crc.py strip  <file.bit>        # write a CRC-free copy (device recomputes)
    crc.py demo                     # run self-test vectors
"""
import argparse
import sys

# Reflected (LSB-first) CRC-32C polynomial.  Normal form: 0x1EDC6F41.
CRC32C_POLY_REFLECTED = 0x82F63B78

# Register addresses (5-bit, UG570 Table 9-19).
REG_CRC = 0x00
REG_FAR = 0x01
REG_FDRI = 0x02
REG_FDRO = 0x03
REG_CMD = 0x04

# CMD opcode values (UG570 Table 9-22).
CMD_WCFG = 0x01
CMD_RCRC = 0x07

_MASK32 = 0xFFFFFFFF


def icap_crc(addr, data, prev=0):
    """Extend a CRC with one ``(address, data)`` pair (prjxray ``icap_crc``).

    The 5-bit register address and the 32-bit data word are hashed as a
    single 37-bit value ``addr << 32 | data``, LSB-first, over the reflected
    CRC-32C polynomial.  Ported verbatim from prjxray
    ``lib/include/prjxray/xilinx/xc7series/crc.h``::

        uint64_t poly = kCrc32CastagnoliPolynomial << 1;
        uint64_t val  = (addr << 32) | data;
        uint64_t crc  = prev;
        for (i = 0; i < 37; i++) {
            if ((val & 1) != (crc & 1)) crc ^= poly;
            val >>= 1;
            crc >>= 1;
        }
        return crc;
    """
    poly = CRC32C_POLY_REFLECTED << 1
    val = ((addr & 0x1F) << 32) | (data & _MASK32)
    crc = prev & _MASK32
    for _ in range(37):
        if (val & 1) != (crc & 1):
            crc ^= poly
        val >>= 1
        crc >>= 1
    return crc & _MASK32


def _update_amsimone(current, register, value):
    """Independent formulation (amsimone/open-xilinx-bitstream-definitions).

    Standard reflected CRC-32C bit loop; used in tests to cross-check
    :func:`icap_crc`.
    """
    inp = (value & _MASK32) | ((register & 0x1F) << 32)
    for _ in range(37):
        carry = (current ^ inp) & 1
        current >>= 1
        if carry:
            current ^= CRC32C_POLY_REFLECTED
        inp >>= 1
    return current & _MASK32


class CrcCheck:
    """One stored CRC register write and the value computed for it."""

    __slots__ = ('word_offset', 'stored', 'expected')

    def __init__(self, word_offset, stored, expected):
        self.word_offset = word_offset
        self.stored = stored
        self.expected = expected

    @property
    def ok(self):
        return self.stored == self.expected

    def __repr__(self):
        return (f'CrcCheck(offset={self.word_offset}, '
                f'stored=0x{self.stored:08X}, '
                f'expected=0x{self.expected:08X}, ok={self.ok})')


def iter_write_words(words):
    """Yield ``(index, register, value)`` for every write-packet data word.

    ``words`` is the post-sync word stream (as returned by
    :func:`bitstream.read_words` minus the sync).  Packet decoding follows
    UG570 Tables 9-16/9-18: Type 1 headers carry the 5-bit register address
    in bits [17:13]; Type 2 headers inherit the address of the preceding
    Type 1.  NOOP packets (opcode 00) and read packets (opcode 01) yield
    nothing.

    ``index`` is the 0-based offset of the data word within ``words``.
    """
    i = 0
    n = len(words)
    last_reg = None
    while i < n:
        h = int(words[i])
        i += 1
        typ = h >> 29
        if typ == 1:
            op = (h >> 27) & 3
            reg = (h >> 13) & 0x1F
            cnt = h & 0x7FF
            last_reg = reg
        elif typ == 2:
            op = (h >> 27) & 3
            reg = last_reg
            cnt = h & 0x7FFFFFF
        else:
            # Not a packet header (dummy/preamble/second sync): skip.
            continue
        if op == 2 and reg is not None:  # Write
            for k in range(cnt):
                if i + k < n:
                    yield i + k, reg, int(words[i + k])
        i += cnt


def configuration_crc_checks(words):
    """Recompute stream CRC checkpoints over a post-sync word stream.

    Returns a list of :class:`CrcCheck`, one per CRC register write.  An
    empty list means the stream has no explicit CRC checkpoints (e.g. a
    ``BITSTREAM.GENERAL.CRC DISABLE`` bitstream).

    Coverage rules (verified against prjxray and amsimone):

    * Coverage starts (``current = 0``) at the ``RCRC`` command; RCRC itself
      is not hashed.
    * Every write packet's data words are hashed as ``(register, value)``
      pairs, in packet order.  Type 2 packets use the address inherited from
      the preceding Type 1.
    * CRC register writes are *checked* against the running value and then
      themselves hashed (the device keeps accumulating).
    * NOOP and read packets are not hashed.
    """
    checks = []
    current = 0
    for idx, reg, value in iter_write_words(words):
        if reg == REG_CMD and value == CMD_RCRC:
            current = 0
            continue
        if reg == REG_CRC:
            checks.append(CrcCheck(idx, value, current))
        current = icap_crc(reg, value, current)
    return checks


def frame_crc(frame_words, far, prefix_crc=0):
    """Per-frame SEM golden-signature CRC (UG570 Ch.10, XAPP1261).

    Hashes ``CMD=WCFG``, ``FAR=<far>``, every FDRI word, then ``FAR=<far>``
    again (prjxray ``ConfigurationPackets::GetCRC``).  ``prefix_crc`` allows
    continuing from the preceding frame's CRC for the first row's continuation
    cases; pass ``0`` for a standalone frame CRC.
    """
    crc = prefix_crc & _MASK32
    crc = icap_crc(REG_CMD, CMD_WCFG, crc)
    crc = icap_crc(REG_FAR, far, crc)
    for w in frame_words:
        crc = icap_crc(REG_FDRI, w, crc)
    crc = icap_crc(REG_FAR, far, crc)
    return crc


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _read_post_sync(path):
    data = open(path, 'rb').read()
    sync = data.find(b'\xaa\x99\x55\x66')
    if sync < 0:
        raise ValueError(f'{path}: no sync word')
    body = data[sync + 4:]
    body = body[:len(body) // 4 * 4]
    import numpy as np
    return np.frombuffer(body, dtype='>u4').astype(object).tolist()


def cmd_verify(args):
    words = _read_post_sync(args.file)
    checks = configuration_crc_checks(words)
    if not checks:
        print('no explicit CRC checkpoints in stream '
              '(CRC may be disabled)')
        return 0
    bad = 0
    for c in checks:
        status = 'OK' if c.ok else 'MISMATCH'
        print(f'CRC @ word {c.word_offset}: stored=0x{c.stored:08X} '
              f'expected=0x{c.expected:08X}  [{status}]')
        bad += not c.ok
    return 1 if bad else 0


def cmd_strip(args):
    """Write a copy with CRC register writes removed.

    prjxray's documented insight: CRC writes can simply be deleted rather
    than recomputed — the device recomputes and compares on the fly.  The
    stripped file keeps every other packet; the CRC register writes (Type 1
    or Type 2 to address 00000) are dropped.
    """
    data = open(args.file, 'rb').read()
    sync = data.find(b'\xaa\x99\x55\x66')
    if sync < 0:
        raise ValueError(f'{args.file}: no sync word')
    head, body = data[:sync + 4], data[sync + 4:]
    import numpy as np
    words = np.frombuffer(body[:len(body) // 4 * 4], dtype='>u4')
    out = []
    i = 0
    n = len(words)
    last_reg = None
    while i < n:
        h = int(words[i])
        i += 1
        typ = h >> 29
        if typ == 1:
            op = (h >> 27) & 3
            reg = (h >> 13) & 0x1F
            cnt = h & 0x7FF
        elif typ == 2:
            op = (h >> 27) & 3
            reg = last_reg
            cnt = h & 0x7FFFFFF
        else:
            out.append(h)
            continue
        last_reg = reg if typ == 1 else last_reg
        if op == 2 and reg == REG_CRC:
            i += cnt  # drop the CRC write entirely
            continue
        out.append(h)
        out.extend(int(w) for w in words[i:i + cnt])
        i += cnt
    arr = np.array(out, dtype='>u4')
    new_body = arr.tobytes() + body[len(body) // 4 * 4:]
    # A .bit container ends its header with 'e' and the 4-byte length of
    # everything after it: keep that length true for the shorter stream.
    from bitinspect import parse_container  # bitinspect imports crc
    fields, payload = parse_container(data)
    if fields:
        hdr = len(data) - len(payload)
        new_len = len(payload) - len(body) + len(new_body)
        head = (data[:hdr - 4] + new_len.to_bytes(4, 'big')
                + data[hdr:sync + 4])
    with open(args.out, 'wb') as f:
        f.write(head)
        f.write(new_body)
    print(f'wrote {args.out} ({len(out)} words, CRC writes removed)')
    return 0


def cmd_demo(_args):
    """Self-test vectors (prjxray algorithm, cross-checked formulations)."""
    import random
    random.seed(0x5A41A5)  # deterministic
    # 1. Seed-zero identity: hashing (0,0) from 0 stays 0.
    assert icap_crc(0, 0, 0) == 0
    # 2. Cross-check the two formulations on random vectors.
    for _ in range(1000):
        a = random.randrange(32)
        d = random.getrandbits(32)
        p = random.getrandbits(32)
        assert icap_crc(a, d, p) == _update_amsimone(p, a, d), (a, d, p)
    # 3. Small hand-buildable chain: RCRC reset, CMD=NULL, COR0 default write.
    REG_COR0 = 0x09
    crc = 0
    crc = icap_crc(REG_CMD, 0x00, crc)              # CMD=NULL
    crc = icap_crc(REG_COR0, 0x00003FF6, crc)       # COR0 default
    print('demo vectors OK; sample chain CRC = 0x%08X' % crc)
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    v = sub.add_parser('verify', help='check stored CRC checkpoints')
    v.add_argument('file')
    v.set_defaults(fn=cmd_verify)
    s = sub.add_parser('strip', help='write a CRC-free copy')
    s.add_argument('file')
    s.add_argument('--out', default=None, help='output path (default: <file>.nocrc.bit)')
    s.set_defaults(fn=cmd_strip)
    d = sub.add_parser('demo', help='run self-test vectors')
    d.set_defaults(fn=cmd_demo)
    args = ap.parse_args(argv)
    if args.cmd == 'strip' and args.out is None:
        args.out = args.file + '.nocrc.bit'
    return args.fn(args)


if __name__ == '__main__':
    sys.exit(main())