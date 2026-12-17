# Copyright 2020-2026 F4PGA Authors
# SPDX-License-Identifier: Apache-2.0
"""Tests for the database query tool (generic/python/dbquery.py).

Uses a synthetic mini-database so the suite stays deterministic and does
not depend on the 195 MB prjuray-db checkout.
"""
import json
import os

import pytest

import dbquery
import bitstream


@pytest.fixture
def mini_db(tmp_path):
    """Synthetic UltraScale+ database with one die, two tile types."""
    root = str(tmp_path / 'db')
    os.makedirs(os.path.join(root, 'testdie'))

    # segbits for CLEL_L: two features, one with a clear (!) bit
    with open(os.path.join(root, 'segbits_clel_l.db'), 'w') as f:
        f.write('CLEL_L.SLICE_X0Y0.A5LUT.INIT[11] 08_013\n')
        f.write('CLEL_L.SLICE_X0Y0.A6LUT.INIT[3] 09_012 10_012 !08_000\n')
    # an intentionally empty segbits file (the DSP48E2 gap pattern)
    open(os.path.join(root, 'segbits_dsp.db'), 'w').close()
    with open(os.path.join(root, 'defaults_clel_l.db'), 'w') as f:
        f.write('00_000\n01_001\n')

    # tilegrid: two CLEL_L tiles + one BRAM tile with two regions
    def region(block, row, col, frames, base_extra=0):
        far = bitstream.make_far('UltraScalePlus', block, 0, row, col, 0)
        return {'base': f'{far + base_extra:08X}', 'block': block,
                'col': col, 'frames': frames, 'half': 0, 'row': row,
                'offset': 0, 'nbits': frames * 48}

    tg = {
        'CLEL_L_X0Y0': {'type': 'CLEL_L', 'gx': 10, 'gy': 20,
                        'bits': [region(0, 5, 100, 4)]},
        'CLEL_L_X1Y0': {'type': 'CLEL_L', 'gx': 11, 'gy': 20,
                        'bits': [region(0, 5, 101, 4)]},
        'BRAM_X0Y0': {'type': 'BRAM', 'gx': 12, 'gy': 20,
                      'bits': [region(0, 6, 102, 6),
                               region(1, 6, 102, 256)]},
    }
    with open(os.path.join(root, 'testdie', 'tilegrid.json'), 'w') as f:
        json.dump(tg, f)

    with open(os.path.join(root, 'registers.db'), 'w') as f:
        f.write('BITSTREAM.CONFIG.CFGFALLBACK=ENABLE COR0#0:10\n')
        f.write('BITSTREAM.READBACK.BITSTREAM_READBACK=ENABLE '
                'CTL0#0:5\n')
    with open(os.path.join(root, 'registers.txt'), 'w') as f:
        f.write('COR0#0 fixed 13 12 11\n')
    return root


def run(args):
    """Invoke dbquery.main and capture the return code."""
    import io
    from contextlib import redirect_stdout
    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = dbquery.main(args)
    return rc, buf.getvalue()


def test_stats(mini_db, capsys):
    rc, out = run(['--db', mini_db, 'stats'])
    assert rc == 0
    assert 'tile types with segbits files: 2' in out
    assert 'empty (no bits documented): 1' in out
    assert 'segbits_dsp.db' in out
    assert 'dies with tilegrid.json: 1' in out
    assert 'total features across segbits files: 2' in out


def test_types_flags_empty(mini_db):
    rc, out = run(['--db', mini_db, 'types'])
    assert rc == 0
    assert 'CLEL_L' in out
    assert 'DSP' in out
    assert '<-- EMPTY' in out


def test_features_and_grep(mini_db):
    rc, out = run(['--db', mini_db, 'features', 'CLEL_L'])
    assert rc == 0
    assert 'A5LUT.INIT[11]: 08_013' in out
    assert '!08_000' in out
    rc, out = run(['--db', mini_db, 'features', 'CLEL_L', '--grep', 'A6LUT'])
    assert 'A6LUT' in out
    assert 'A5LUT' not in out


def test_features_missing_type(mini_db):
    with pytest.raises(SystemExit):
        run(['--db', mini_db, 'features', 'NOPE'])


def test_defaults(mini_db):
    rc, out = run(['--db', mini_db, 'defaults', 'CLEL_L'])
    assert rc == 0
    assert out.split() == ['00_000', '01_001']


def test_tiles_by_type(mini_db):
    rc, out = run(['--db', mini_db, 'tiles', '--type', 'CLEL_L'])
    assert rc == 0
    assert 'CLEL_L_X0Y0' in out
    assert 'CLEL_L_X1Y0' in out
    assert 'total CLEL_L tiles: 2' in out


def test_tile_regions(mini_db):
    rc, out = run(['--db', mini_db, 'tile', 'BRAM_X0Y0', '--die', 'testdie'])
    assert rc == 0
    assert 'region[0]' in out and 'region[1]' in out
    assert 'frames=256' in out


def test_far_ownership(mini_db):
    # FAR of CLEL_L_X0Y0 region: block 0, row 5, col 100, minor 2
    far = bitstream.make_far('UltraScalePlus', 0, 0, 5, 100, 2)
    rc, out = run(['--db', mini_db, 'far', f'0x{far:08X}',
                   '--die', 'testdie'])
    assert rc == 0
    assert 'CLEL_L_X0Y0' in out
    # minor beyond the region's frames -> unowned
    far2 = bitstream.make_far('UltraScalePlus', 0, 0, 5, 100, 99)
    rc, out = run(['--db', mini_db, 'far', f'0x{far2:08X}',
                   '--die', 'testdie'])
    assert rc == 1
    assert 'no tile owns this FAR' in out
    # BRAM block-1 region
    far3 = bitstream.make_far('UltraScalePlus', 1, 0, 6, 102, 10)
    rc, out = run(['--db', mini_db, 'far', f'0x{far3:08X}',
                   '--die', 'testdie'])
    assert rc == 0
    assert 'BRAM_X0Y0' in out


def test_registers_grep(mini_db):
    rc, out = run(['--db', mini_db, 'registers', '--grep', 'COR0'])
    assert rc == 0
    assert 'COR0#0:10' in out
    assert 'CTL0#0:5' not in out


def test_missing_db(tmp_path):
    with pytest.raises(SystemExit):
        run(['--db', str(tmp_path / 'nonexistent'), 'stats'])


def test_real_db_if_present(capsys):
    """Smoke-test against the real checkout when available (skipped
    otherwise)."""
    if not os.path.isdir(dbquery.DEFAULT_DB):
        pytest.skip('prjuray-db-ultrascaleplus checkout not present')
    rc, out = run(['stats'])
    assert rc == 0
    assert 'xcku3p' in out or 'dies with tilegrid.json' in out