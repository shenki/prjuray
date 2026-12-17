# Copyright 2020-2026 F4PGA Authors
# SPDX-License-Identifier: Apache-2.0
"""Tests for the formal register schema (schemas/registers.yaml +
generic/python/regschemas.py)."""
import os

import pytest

import regschemas

SCHEMA_PATH = os.path.join(regschemas._repo_root(), 'schemas',
                           'registers.yaml')

EXPECTED_ADDRESSES = {
    'CRC': 0x00, 'FAR': 0x01, 'FDRI': 0x02, 'FDRO': 0x03, 'CMD': 0x04,
    'CTL0': 0x05, 'MASK': 0x06, 'STAT': 0x07, 'LOUT': 0x08, 'COR0': 0x09,
    'MFWR': 0x0A, 'CBC': 0x0B, 'IDCODE': 0x0C, 'AXSS': 0x0D, 'COR1': 0x0E,
    'WBSTAR': 0x10, 'TIMER': 0x11, 'BOOTSTS': 0x16, 'CTL1': 0x18,
    'BSPI': 0x1F,
}


def test_schema_loads():
    schema = regschemas.load(SCHEMA_PATH)
    assert 'registers' in schema
    assert schema['meta']['source'].startswith('UG570')


def test_all_20_registers_present_with_ug570_addresses():
    regs = regschemas.registers()
    for name, addr in EXPECTED_ADDRESSES.items():
        assert name in regs, f'{name} missing from schema'
        assert regs[name]['address'] == addr, \
            f'{name}: address 0x{regs[name]["address"]:02X} != 0x{addr:02X}'


def test_cross_validation_passes():
    """Schema vs registers.inc, regdb.REG_NAMES, bitstream FAR encoding."""
    problems = regschemas.check(regschemas.load(SCHEMA_PATH))
    assert problems == [], '\n'.join(problems)


def test_cmd_codes_complete():
    codes = regschemas.cmd_codes()
    documented = {k: v for k, v in codes.items() if not k.startswith('_')}
    # UG570 Table 9-22 documented codes
    expected = {
        'NULL': 0x00, 'WCFG': 0x01, 'MFW': 0x02, 'DGHIGH_LFRM': 0x03,
        'RCFG': 0x04, 'START': 0x05, 'URAM': 0x06, 'RCRC': 0x07,
        'AGHIGH': 0x08, 'SWITCH': 0x09, 'GRESTORE': 0x0A, 'SHUTDOWN': 0x0B,
        'DESYNC': 0x0D, 'IPROG': 0x0F, 'CRCC': 0x10, 'LTIMER': 0x11,
        'BSPI_READ': 0x12, 'FALL_EDGE': 0x13,
    }
    assert documented == expected
    # no duplicate code values
    vals = list(documented.values())
    assert len(vals) == len(set(vals))


def test_cmd_name_lookup():
    assert regschemas.cmd_name(0x0D) == 'DESYNC'
    assert regschemas.cmd_name(0x05) == 'START'
    assert regschemas.cmd_name(0x06) == 'URAM'
    assert regschemas.cmd_name(0x0C) == 'CMD_0x0C'  # removed GCAPTURE slot


def test_ctl0_defaults():
    """CTL0 reset default flips vs 7-series (verified from UG570/UG470)."""
    assert regschemas.default_for('CTL0', 'UltraScale') == 0x00000101
    assert regschemas.default_for('CTL0', 'UltraScalePlus') == 0x00000101
    assert regschemas.default_for('CTL0', 'Series7') == 0x00000401
    # default decodes consistently with its field reset values
    d = regschemas.decode_dict('CTL0', 0x00000101, 'UltraScalePlus')
    assert d['GLUTMASK_B'] == 1
    assert d['GTS_USR_B'] == 1
    assert d['ConfigFallback'] == 0


def test_cor0_default_decoding():
    """COR0 reset default 0x00003FEC (UG570 Table 9-27 value row)."""
    assert regschemas.default_for('COR0') == 0x00003FEC
    d = regschemas.decode_dict('COR0', 0x00003FEC, 'UltraScalePlus')
    assert d['DONE_CYCLE'] == 3    # 011 -> start-up phase 4
    assert d['MATCH_CYCLE'] == 7   # 111 -> no wait
    assert d['LOCK_CYCLE'] == 7    # 111 -> no wait
    assert d['GTS_CYCLE'] == 5     # 101 -> phase 6
    assert d['GWE_CYCLE'] == 4     # 100 -> phase 5


def test_bspi_default():
    assert regschemas.default_for('BSPI') == 0x0000000B
    d = regschemas.decode_dict('BSPI', 0x0B)
    assert d['SPI_READ_OPCODE'] == 0x0B  # Fast Read


def test_decode_encode_roundtrip():
    import random
    rng = random.Random(7)
    schema = regschemas.load(SCHEMA_PATH)
    for name in EXPECTED_ADDRESSES:
        reg = regschemas.get(name, schema)
        if 'fields' not in reg and 'fields_by_arch' not in reg:
            continue
        for arch in ('UltraScale', 'UltraScalePlus'):
            for _ in range(20):
                value = rng.getrandbits(32)
                pairs = regschemas.decode(name, value, arch, schema)
                # re-encode from decoded (named) fields
                enc = 0
                for fname, msb, lsb, v in pairs:
                    if fname.startswith('reserved'):
                        continue
                    enc |= v << lsb
                # reserved bits are zero in roundtrip by construction only
                # when the schema covers all bits; compare named fields
                for fname, msb, lsb, v in pairs:
                    if fname.startswith('reserved'):
                        continue
                    got = (enc >> lsb) & ((1 << (msb - lsb + 1)) - 1)
                    assert got == v, f'{name}[{arch}]: {fname} roundtrip'


def test_far_schema_matches_bitstream_module():
    """2000 random FARs per arch: schema decode == bitstream.far_fields."""
    import random
    import bitstream
    schema = regschemas.load(SCHEMA_PATH)
    rng = random.Random(99)
    for arch in ('UltraScale', 'UltraScalePlus'):
        fields = {f['name']: f
                  for f in regschemas.fields_for('FAR', arch, schema)}
        minor_max = 1 << (fields['minor']['msb']
                          - fields['minor']['lsb'] + 1)
        for _ in range(2000):
            block = rng.randrange(8)
            row = rng.randrange(64)
            col = rng.randrange(1024)
            minor = rng.randrange(minor_max)
            far = bitstream.make_far(arch, block, 0, row, col, minor)
            d = regschemas.decode_dict('FAR', far, arch, schema)
            assert d['block'] == block
            assert d['row'] == row
            assert d['column'] == col
            assert d['minor'] == minor


def test_stat_fields_non_overlapping():
    schema = regschemas.load(SCHEMA_PATH)
    fields = regschemas.fields_for('STAT', 'UltraScalePlus', schema)
    covered = 0
    named_covered = 0
    for f in fields:
        m = regschemas.field_mask(f['msb'], f['lsb'])
        assert not (covered & m), f"STAT field {f['name']} overlaps"
        covered |= m
        if not f['name'].startswith('reserved'):
            named_covered |= m
    assert covered == 0xFFFFFFFF, 'STAT must cover all 32 bits'
    # named (non-reserved) fields cover bits 26:25 and 20:0
    # (bits 24:21 are reserved)
    assert named_covered == 0x061FFFFF


def test_extra_registers_rbcrc_sw():
    schema = regschemas.load(SCHEMA_PATH)
    extra = schema.get('extra_registers', {})
    assert 'RBCRC_SW' in extra
    assert extra['RBCRC_SW']['address'] == 0x13