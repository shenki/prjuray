# Copyright 2020-2026 F4PGA Authors
# SPDX-License-Identifier: Apache-2.0
"""Xilinx bitstream inspector: decode the container, packets, registers and
frames of a ``.bit`` (or raw ``.bin``) file.

Combines :mod:`bitstream` (packet/frame walking), :mod:`regschemas` (the
formal register schema, ``schemas/registers.yaml``) and :mod:`crc`
(CRC-32C verification).  The Vivado ``.bit`` container header is parsed as
TLV records (tag, 2-byte BE length, value) after the 13-byte file prefix:

    00 09 0F F0 0F F0 0F F0 0F F0 00 00 01   (prefix)
    'a' <len> <design name>
    'b' <len> <part name>
    'c' <len> <date>
    'd' <len> <time>
    'e' <len:4> <FPGA payload: preamble + sync + packets>

(format per the fpga-faq TLV description used by prjxray and the verified
amsimone/open-xilinx-bitstream-definitions Rust parser).

Usage::

    inspect.py summary  file.bit [--arch UltraScalePlus] [--json]
    inspect.py regs     file.bit          # every register write, schema-decoded
    inspect.py packets  file.bit [-n N]   # first N packets annotated
    inspect.py crc      file.bit          # verify CRC checkpoints
    inspect.py frames   file.bit          # FDRI/FAR frame statistics
    inspect.py arch     file.bit          # detect architecture from part
"""
import argparse
import json
import os
import re
import sys

import numpy as np

import bitstream
import crc as crcmod
import regschemas

BIT_PREFIX = bytes([0x00, 0x09, 0x0F, 0xF0, 0x0F, 0xF0, 0x0F, 0xF0,
                    0x0F, 0xF0, 0x00, 0x00, 0x01])

# Part-name -> architecture rules (Vivado family naming per
# generic/python/dies.py ARCH_OF_FAMILY).  Documented fallback: unknown
# parts report None with a warning rather than guessing.
# The "a"-prefixed device names (xaau / xazu) are the automotive-grade
# variants of the aartixuplus / azynquplus part families; the a-prefix
# 7-series names (xa7a...) stay Series7 via the first rule.  xck2x
# (xck24 / xck26) carry ARCHITECTURE=zynquplus in parts.txt (the die
# registry maps that to UltraScalePlus; the published US+ database
# carries both dies).  Verified against every device of parts.txt:
# with these rules arch_of_part agrees with dies.ARCH_OF_FAMILY over
# the ARCHITECTURE column for all of them.
_PART_PATTERNS = [
    (re.compile(r'^x[acq]7'), 'Series7'),          # xc7a/xc7k/xc7s/xc7z
    (re.compile(r'^xcku\d+p$'), 'UltraScalePlus'),  # Kintex US+ (xcku3p...)
    (re.compile(r'^xcku\d+$'), 'UltraScale'),       # Kintex US  (xcku025...)
    (re.compile(r'^xck\d+'), 'UltraScalePlus'),     # xck24 / xck26 (see above)
    (re.compile(r'^xcvu\d+p$'), 'UltraScalePlus'),
    (re.compile(r'^xcvu\d+$'), 'UltraScale'),       # Virtex US  (xcvu095...)
    (re.compile(r'^xcau\d+p?$'), 'UltraScalePlus'),  # Artix US+ (all have P)
    (re.compile(r'^xaau\d+p$'), 'UltraScalePlus'),  # Artix US+ automotive
    (re.compile(r'^xczu\d+'), 'UltraScalePlus'),    # Zynq US+ MPSoC
    (re.compile(r'^xazu\d+'), 'UltraScalePlus'),    # Zynq US+ MPSoC autom.
    (re.compile(r'^xcu\d+'), 'UltraScalePlus'),     # Alveo (Virtex US+ die)
    (re.compile(r'^xcsu\d+p?$'), 'UltraScalePlus'),  # Spartan US+ (new family)
]


def arch_of_part(part):
    """Architecture of a Vivado part name, or None if unknown.

    Matches the device token (the part name before the first '-', e.g.
    ``xcku3p`` from ``xcku3p-sfvb784-1-e``).
    """
    p = part.lower().split('-')[0].split('_')[0]
    for pat, arch in _PART_PATTERNS:
        if pat.match(p):
            return arch
    return None


def parse_container(data):
    """Split a ``.bit`` file into (TLV header fields, FPGA payload bytes).

    Returns ``(fields, payload)`` where *fields* is a dict with keys
    ``design``, ``part``, ``date``, ``time``, ``bits`` when a Vivado header
    is present, else ``{}`` and the raw input as payload.  Raw ``.bin``
    files (no prefix) are passed through unchanged.
    """
    if not data.startswith(BIT_PREFIX):
        return {}, data
    cursor = data[len(BIT_PREFIX):]
    fields = {}
    tags = {'a': 'design', 'b': 'part', 'c': 'date', 'd': 'time'}
    while cursor:
        tag = cursor[0:1]
        if tag == b'e':
            # 'e' is the tag followed by a 4-byte big-endian payload
            # length (the other fields carry a 2-byte length).
            if len(cursor) < 5:
                raise ValueError('truncated .bit payload length')
            declared = int.from_bytes(cursor[1:5], 'big')
            payload = cursor[5:]
            if declared != len(payload):
                raise ValueError(
                    f'.bit payload length {declared} != actual {len(payload)}')
            fields['bits'] = declared * 8
            return fields, payload
        if len(cursor) < 3:
            raise ValueError('truncated .bit header field')
        length = int.from_bytes(cursor[1:3], 'big')
        value = cursor[3:3 + length]
        if len(value) != length:
            raise ValueError('truncated .bit header value')
        name = tags.get(tag.decode('ascii', 'replace'))
        if name:
            fields[name] = value.rstrip(b'\x00').decode('ascii', 'replace')
        cursor = cursor[3 + length:]
    raise ValueError('.bit header ended without payload field (e)')


def read_bitstream(path):
    """Load a .bit/.bin file: returns (fields, words, preamble_words).

    *fields* is the parsed container header (possibly empty), *words* the
    post-sync 32-bit word stream, and *preamble_words* the words between the
    payload start and the sync word (bus-width detection pattern etc.).
    """
    data = open(path, 'rb').read()
    fields, payload = parse_container(data)
    sync = payload.find(b'\xaa\x99\x55\x66')
    if sync < 0:
        raise ValueError(f'{path}: no sync word in payload')
    preamble = payload[:sync]
    body = payload[sync + 4:]
    body = body[:len(body) // 4 * 4]
    words = np.frombuffer(body, dtype='>u4').astype(np.uint32)
    pre_words = np.frombuffer(
        preamble[:len(preamble) // 4 * 4], dtype='>u4').astype(np.uint32)
    return fields, words, pre_words


def detect_arch(fields, args_arch=None):
    """Architecture from --arch, else from the container part name."""
    if args_arch:
        return args_arch
    part = fields.get('part')
    if part:
        arch = arch_of_part(part)
        if arch:
            return arch
        print(f'warning: unknown part {part!r}; use --arch', file=sys.stderr)
    return None


REG_ACCESS_NOTE = {
    0x00: 'CRC checkpoint',
    0x04: 'CMD',
}


def iter_annotated(words):
    """Yield dicts describing each packet with register names/values decoded.

    Each dict: {word, type, op, reg, reg_name, count, payload(list), note}.
    ``note`` carries a schema decode for well-known registers (CMD opcode
    name, FAR fields, CTL0/COR0/COR1/BSPI field values).
    """
    i = 0
    n = len(words)
    last_reg = None
    while i < n:
        h = int(words[i])
        start = i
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
            yield {'word': start, 'type': typ, 'op': None, 'reg': None,
                   'reg_name': None, 'count': 0, 'payload': [],
                   'header': h, 'note': 'non-packet word (preamble/dummy)'}
            continue
        payload = [int(w) for w in words[i:i + cnt]]
        i += cnt
        yield annotate(start, h, typ, op, reg, cnt, payload)


def annotate(start, h, typ, op, reg, cnt, payload):
    reg_name = regschemas_reg_name(reg)
    note = ''
    if op == 2 and payload:
        if reg == 0x04:  # CMD
            note = f'CMD = {regschemas.cmd_name(payload[0])}'
        elif reg == 0x01 and len(payload) == 1:  # FAR
            note = far_note(payload[0])
        elif reg in DECODE_REGISTERS:
            note = field_note(reg, payload[0])
    elif op == 1:
        note = 'read request'
    elif op == 0:
        note = 'NOOP'
    return {'word': start, 'type': typ, 'op': op, 'reg': reg,
            'reg_name': reg_name, 'count': cnt, 'payload': payload,
            'header': h, 'note': note}


DECODE_REGISTERS = {0x05: 'CTL0', 0x09: 'COR0', 0x0E: 'COR1',
                    0x1F: 'BSPI', 0x10: 'WBSTAR', 0x11: 'TIMER'}


def regschemas_reg_name(reg):
    if reg is None:
        return None
    for name, r in regschemas.registers().items():
        if r['address'] == reg:
            return name
    extra = regschemas.load().get('extra_registers', {})
    for name, r in extra.items():
        if r['address'] == reg:
            return f'{name}*'
    return f'R{reg:02X}'


def far_note(far, arch='UltraScalePlus'):
    try:
        d = regschemas.decode_dict('FAR', far, arch)
        return (f"FAR block={d['block']} row={d['row']} "
                f"col={d['column']} minor={d['minor']}")
    except Exception:
        return ''


def field_note(reg, value, arch='UltraScalePlus'):
    name = DECODE_REGISTERS.get(reg)
    if not name:
        return ''
    try:
        d = regschemas.decode_dict(name, value, arch)
    except Exception:
        return ''
    items = [f'{k}={v}' for k, v in d.items()]
    return ' '.join(items[:6])


def op_name(op):
    return {0: 'NOOP', 1: 'READ', 2: 'WRITE'}.get(op, f'op{op}')


# ---------------------------------------------------------------------------
# subcommands
# ---------------------------------------------------------------------------

def cmd_summary(args):
    fields, words, pre = read_bitstream(args.file)
    arch = detect_arch(fields, args.arch)
    summary = {
        'file': args.file,
        'container': fields or None,
        'arch': arch,
        'preamble_words': [f'0x{w:08X}' for w in pre],
        'sync': '0xAA995566',
        'post_sync_words': len(words),
    }
    # packet census
    census = {}
    frames_fdri_words = 0
    fdri_writes = 0
    far_writes = 0
    crc_checks = []
    for p in iter_annotated(words):
        if p['type'] in (1, 2):
            key = (p['reg_name'] or f'R{p["reg"]:02X}', op_name(p['op']))
            census[key] = census.get(key, 0) + 1
            if p['reg'] == 0x02 and p['op'] == 2 and p['count'] > 0:
                fdri_writes += 1
                frames_fdri_words += p['count']
            if p['reg'] == 0x01 and p['op'] == 2:
                far_writes += 1
    summary['packet_census'] = {
        f'{k[0]}/{k[1]}': v for k, v in sorted(census.items())}
    summary['fdri_writes'] = fdri_writes
    summary['fdri_words'] = frames_fdri_words
    summary['far_writes'] = far_writes
    if arch:
        wpf = bitstream.ARCHES[arch]['words']
        summary['words_per_frame'] = wpf
        summary['fdri_frame_equivalents'] = round(frames_fdri_words / wpf, 1)
    checks = crcmod.configuration_crc_checks(words)
    summary['crc_checks'] = [
        {'word': c.word_offset, 'stored': f'0x{c.stored:08X}',
         'expected': f'0x{c.expected:08X}', 'ok': c.ok} for c in checks]
    if args.json:
        print(json.dumps(summary, indent=1))
    else:
        for k, v in summary.items():
            if isinstance(v, (dict, list)) and v:
                print(f'{k}:')
                if isinstance(v, dict):
                    for kk, vv in v.items():
                        print(f'  {kk}: {vv}')
                else:
                    for item in v:
                        print(f'  {item}')
            else:
                print(f'{k}: {v}')
    return 0


def cmd_regs(args):
    fields, words, _ = read_bitstream(args.file)
    arch = detect_arch(fields, args.arch) or 'UltraScalePlus'
    for p in iter_annotated(words):
        if p['op'] != 2 or p['reg'] is None:
            continue
        name = p['reg_name'] or f'R{p["reg"]:02X}'
        for idx, v in enumerate(p['payload']):
            extra = ''
            if len(p['payload']) == 1:
                if p['reg'] == 0x04:
                    extra = regschemas.cmd_name(v)
                elif p['reg'] in DECODE_REGISTERS:
                    extra = field_note(p['reg'], v, arch)
                elif p['reg'] == 0x01:
                    extra = far_note(v, arch)
            print(f'{p["word"]:8d}  {name:10}[{idx}] = 0x{v:08X}  {extra}')
    return 0


def cmd_packets(args):
    fields, words, _ = read_bitstream(args.file)
    arch = detect_arch(fields, args.arch) or 'UltraScalePlus'
    for n, p in enumerate(iter_annotated(words)):
        if n >= args.count:
            print(f'... ({len(words)} words total; use -n for more)')
            break
        hdr = f'0x{p["header"]:08X}'
        if p['type'] in (1, 2):
            print(f'{p["word"]:8d}  T{p["type"]} {hdr}  '
                  f'{op_name(p["op"]):5} reg={p["reg_name"] or "-":10} '
                  f'count={p["count"]:<8} {p["note"]}')
        else:
            print(f'{p["word"]:8d}  --  {hdr}  {p["note"]}')
    return 0


def cmd_crc(args):
    fields, words, _ = read_bitstream(args.file)
    checks = crcmod.configuration_crc_checks(words)
    if not checks:
        print('no explicit CRC checkpoints (CRC may be disabled)')
        return 0
    bad = 0
    for c in checks:
        status = 'OK' if c.ok else 'MISMATCH'
        print(f'CRC @ word {c.word_offset}: stored=0x{c.stored:08X} '
              f'expected=0x{c.expected:08X}  [{status}]')
        bad += not c.ok
    return 1 if bad else 0


def cmd_frames(args):
    fields, words, _ = read_bitstream(args.file)
    arch = detect_arch(fields, args.arch)
    if not arch:
        print('error: cannot determine architecture (use --arch)',
              file=sys.stderr)
        return 2
    wpf = bitstream.ARCHES[arch]['words']
    far = None
    fdri_ranges = []
    for p in iter_annotated(words):
        if p['op'] != 2:
            continue
        if p['reg'] == 0x01 and p['payload']:
            far = p['payload'][0]
        elif p['reg'] == 0x02 and p['payload']:
            fdri_ranges.append((far, len(p['payload'])))
    total = sum(n for _, n in fdri_ranges)
    print(f'arch: {arch}  words/frame: {wpf}')
    print(f'FDRI writes: {len(fdri_ranges)}  total words: {total}  '
          f'~frames: {total / wpf:.1f}')
    show = fdri_ranges if args.verbose else fdri_ranges[:10]
    for far0, n in show:
        fs = ''
        if far0 is not None:
            try:
                fs = far_note(far0, arch)
            except Exception:
                fs = ''
        print(f'  FDRI @{far0 if far0 is None else f"0x{far0:08X}":>10}  '
              f'{n} words ({n / wpf:.2f} frames)  {fs}')
    if len(fdri_ranges) > len(show):
        print(f'  ... {len(fdri_ranges) - len(show)} more FDRI writes')
    return 0


def cmd_arch(args):
    fields, _, _ = read_bitstream(args.file)
    part = fields.get('part')
    if not part:
        print('no part name in container (raw .bin?)')
        return 1
    arch = arch_of_part(part)
    print(f'part: {part}')
    print(f'arch: {arch or "UNKNOWN"}')
    return 0 if arch else 1


def main(argv=None):
    # --arch on a parent parser (with SUPPRESS default) so it is accepted
    # both before and after the subcommand without clobbering.
    parent = argparse.ArgumentParser(add_help=False)
    parent.add_argument('--arch', default=argparse.SUPPRESS,
                        choices=list(bitstream.ARCHES),
                        help='override architecture detection')
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--arch', default=None, choices=list(bitstream.ARCHES),
                    help=argparse.SUPPRESS)
    sub = ap.add_subparsers(dest='cmd', required=True)

    s = sub.add_parser('summary', parents=[parent],
                      help='container + packet census + CRC')
    s.add_argument('file')
    s.add_argument('--json', action='store_true')
    s.set_defaults(fn=cmd_summary)

    r = sub.add_parser('regs', parents=[parent],
                      help='all register writes, schema-decoded')
    r.add_argument('file')
    r.set_defaults(fn=cmd_regs)

    p = sub.add_parser('packets', parents=[parent],
                       help='annotated packet stream')
    p.add_argument('file')
    p.add_argument('-n', '--count', type=int, default=40)
    p.set_defaults(fn=cmd_packets)

    c = sub.add_parser('crc', parents=[parent],
                       help='verify CRC checkpoints')
    c.add_argument('file')
    c.set_defaults(fn=cmd_crc)

    f = sub.add_parser('frames', parents=[parent],
                       help='FDRI/FAR frame statistics')
    f.add_argument('file')
    f.add_argument('--verbose', '-v', action='store_true')
    f.set_defaults(fn=cmd_frames)

    a = sub.add_parser('arch', parents=[parent],
                       help='detect architecture from part name')
    a.add_argument('file')
    a.set_defaults(fn=cmd_arch)

    args = ap.parse_args(argv)
    if not hasattr(args, 'arch'):
        args.arch = None
    return args.fn(args)


if __name__ == '__main__':
    sys.exit(main())