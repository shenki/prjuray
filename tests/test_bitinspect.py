# Copyright 2020-2026 F4PGA Authors
# SPDX-License-Identifier: Apache-2.0
"""Tests for the bitstream inspector (generic/python/bitinspect.py)."""
import json
import os

import pytest

import bitinspect
import bitstream
from conftest import BIT_PREFIX, NOOP, SYNC, t1, t2


def test_arch_of_part():
    assert bitinspect.arch_of_part('xcku3p-sfvc784-1-e') == 'UltraScalePlus'
    assert bitinspect.arch_of_part('xcku5p-sbva484-1-i') == 'UltraScalePlus'
    assert bitinspect.arch_of_part('xcku025-ffvb676-1-e') == 'UltraScale'
    assert bitinspect.arch_of_part('xcku040-ffva1156-2-i') == 'UltraScale'
    assert bitinspect.arch_of_part('xczu3eg-sfvc784-1-e') == 'UltraScalePlus'
    assert bitinspect.arch_of_part('xc7a50t-cpg236-1') == 'Series7'
    assert bitinspect.arch_of_part('xc7k160t-sg676-2-i') == 'Series7'
    # Virtex: P suffix = UltraScale+ (VU9P per UG570), no suffix = UltraScale
    assert bitinspect.arch_of_part('xcvu9p-flga2104-2-l-e') == 'UltraScalePlus'
    assert bitinspect.arch_of_part('xcvu095-flga2104-2-i-e') == 'UltraScale'
    assert bitinspect.arch_of_part('xcvu440-flga2104-2-i-e') == 'UltraScale'
    assert bitinspect.arch_of_part('xcau10p-ccga211-1-e') == 'UltraScalePlus'
    assert bitinspect.arch_of_part('xcu250-figd2104-2l-e') == 'UltraScalePlus'
    # Automotive ("a"-family) device names of parts.txt: xazu* Zynq US+
    # (xazu1eg a test die, xazu7ev the published-DB ZU7EV die --
    # f4pga/prjuray#19's part), xaau* Artix US+, xck2x Kintex US+;
    # the a-prefixed 7-series (xa7a*) stays Series7.
    assert bitinspect.arch_of_part('xazu7ev-ffvc1156-2-i') == 'UltraScalePlus'
    assert bitinspect.arch_of_part('xazu1eg-sbva484-1-i') == 'UltraScalePlus'
    assert bitinspect.arch_of_part('xaau7p-fcva289-1-i') == 'UltraScalePlus'
    assert bitinspect.arch_of_part('xck24-ubva530-2LV-c') == 'UltraScalePlus'
    assert bitinspect.arch_of_part('xa7a100tfgg484-1I') == 'Series7'
    assert bitinspect.arch_of_part('xcv80-hbga1557-1-rp-v') is None  # Versal


def test_parse_container_roundtrip(synthetic_bit):
    path, (words, crc1, crc2, frames) = synthetic_bit(
        part='xcku3p-sfvc784-1-e', design='my-design')
    data = open(path, 'rb').read()
    fields, payload = bitinspect.parse_container(data)
    assert fields['part'] == 'xcku3p-sfvc784-1-e'
    assert fields['design'] == 'my-design'
    assert fields['date'] == '12-17-2026'
    assert fields['bits'] == len(payload) * 8
    # payload starts with the preamble (20 words = 80 bytes), then sync
    assert payload[80:84] == bytes.fromhex('AA995566')


def test_raw_bin_passthrough(tmp_path):
    p = str(tmp_path / 'raw.bin')
    data = b'\x00' * 16 + bytes.fromhex('AA995566') + b'\x00' * 8
    open(p, 'wb').write(data)
    fields, payload = bitinspect.parse_container(data)
    assert fields == {}
    assert payload == data


def test_container_length_mismatch(tmp_path):
    from conftest import _tlv
    # declared payload length (99) lies about the actual 8 bytes
    data = BIT_PREFIX + _tlv(b'e', (99).to_bytes(4, 'big') + b'\x00' * 8)
    with pytest.raises(ValueError, match='payload length'):
        bitinspect.parse_container(data)


def test_read_bitstream_words(synthetic_bit):
    path, (words, crc1, crc2, frames) = synthetic_bit(nframes=3)
    fields, got_words, pre = bitinspect.read_bitstream(path)
    assert list(got_words) == words
    # preamble: 16 dummies + BB + 11220044 + 2 dummies = 20 words
    assert len(pre) == 20
    assert pre[0] == 0xFFFFFFFF
    assert pre[16] == 0x000000BB
    assert pre[17] == 0x11220044


def test_detect_arch_from_container(synthetic_bit):
    path, _ = synthetic_bit(part='xcku5p-ffvb676-1-i')
    fields, _, _ = bitinspect.read_bitstream(path)
    assert bitinspect.detect_arch(fields) == 'UltraScalePlus'
    assert bitinspect.detect_arch(fields, 'UltraScale') == 'UltraScale'


def test_packet_annotated_stream(synthetic_bit):
    path, (words, crc1, crc2, frames) = synthetic_bit(nframes=2)
    fields, got, _ = bitinspect.read_bitstream(path)
    pkts = [p for p in bitinspect.iter_annotated(got)]
    writes = [p for p in pkts if p['op'] == 2]
    # CMD writes annotated with opcode names
    cmd_writes = [p for p in writes if p['reg'] == 0x04]
    notes = [p['note'] for p in cmd_writes]
    assert any('DESYNC' in n for n in notes)
    assert any('RCRC' in n for n in notes)
    assert any('WCFG' in n for n in notes)
    assert any('START' in n for n in notes)
    # FAR writes annotated with fields
    far_writes = [p for p in writes if p['reg'] == 0x01]
    assert any('block=0' in p['note'] for p in far_writes)
    # FDRI long writes present (Type-1 count=0 header + Type-2 payload)
    fdri = [p for p in writes if p['reg'] == 0x02 and p['count'] > 0]
    assert len(fdri) == 2
    assert all(p['count'] == 93 for p in fdri)


def test_summary_crc_ok(synthetic_bit, capsys):
    path, (words, crc1, crc2, frames) = synthetic_bit(with_crc=True)
    rc = bitinspect.main(['--arch', 'UltraScalePlus', 'summary', path,
                          '--json'])
    out = json.loads(capsys.readouterr().out)
    assert rc == 0
    assert out['arch'] == 'UltraScalePlus'
    assert out['container']['part'] == 'xcku3p-sfvc784-1-e'
    assert len(out['crc_checks']) == 2
    assert all(c['ok'] for c in out['crc_checks'])
    assert out['fdri_writes'] == 3
    assert out['words_per_frame'] == 93
    assert out['fdri_words'] == 3 * 93


def test_crc_subcommand_pass(synthetic_bit):
    path, _ = synthetic_bit(with_crc=True)
    assert bitinspect.main(['--arch', 'UltraScalePlus', 'crc', path]) == 0


def test_crc_subcommand_detects_corruption(synthetic_bit, tmp_path):
    path, (words, crc1, crc2, frames) = synthetic_bit(with_crc=True)
    # corrupt a frame word in the file
    data = bytearray(open(path, 'rb').read())
    sync = data.find(bytes.fromhex('AA995566'))
    offset = sync + 4 + 4 * (len(words) // 2)  # middle of the stream
    data[offset] ^= 0x01
    bad = str(tmp_path / 'bad.bit')
    open(bad, 'wb').write(bytes(data))
    # Corruption either breaks packet framing (exception) or parses with a
    # CRC checkpoint mismatch (rc=1); both count as detection.
    try:
        rc = bitinspect.main(['--arch', 'UltraScalePlus', 'crc', bad])
    except Exception:
        return  # framing broken -> detected
    assert rc != 0, 'CRC mismatch must be reported'


def test_frames_subcommand(synthetic_bit, capsys):
    path, (words, crc1, crc2, frames) = synthetic_bit(nframes=4)
    rc = bitinspect.main(['summary', path, '--arch', 'UltraScalePlus'])
    capsys.readouterr()
    rc = bitinspect.main(['frames', path, '--arch', 'UltraScalePlus'])
    out = capsys.readouterr().out
    assert rc == 0
    assert 'FDRI writes: 4' in out
    assert 'total words: 372' in out
    assert '~frames: 4.0' in out


def test_regs_subcommand(synthetic_bit, capsys):
    path, _ = synthetic_bit(nframes=1)
    rc = bitinspect.main(['regs', path, '--arch', 'UltraScalePlus'])
    out = capsys.readouterr().out
    assert rc == 0
    assert 'COR0' in out
    assert '0x02003FE5' in out
    # CMD lines decoded
    assert 'DESYNC' in out
    # CTL0 field decode present
    assert 'GLUTMASK_B=1' in out


def test_packets_subcommand(synthetic_bit, capsys):
    path, _ = synthetic_bit(nframes=1)
    rc = bitinspect.main(['packets', path, '-n', '12',
                          '--arch', 'UltraScalePlus'])
    out = capsys.readouterr().out
    assert rc == 0
    assert 'T1' in out or 'T2' in out
    assert 'CMD' in out


def test_no_sync_raises(tmp_path):
    p = str(tmp_path / 'nosync.bit')
    open(p, 'wb').write(b'\x00' * 32)  # raw data, no container prefix
    with pytest.raises(ValueError, match='no sync word'):
        bitinspect.read_bitstream(p)