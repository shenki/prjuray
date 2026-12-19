# Copyright 2020-2026 F4PGA Authors
# SPDX-License-Identifier: Apache-2.0
"""Tests for the exclusive-column fallback attribution of windows.py.

Hermetic: synthetic tile grids / frame layouts / design activity only --
no real DB, no design tree, no Vivado.  Covers the Wave-B mechanism 1
(attribution blind spot of the T1 audit: site-less and pip-less tiles,
e.g. the centre row RCLK_CLEL_R_L / RCLK_CLEL_R_R, are in no design's
feature dump, so the activity attribution can never reach their bits):

* an exclusive frame column (a single grid column, no peers) whose only
  window-holding inert type never enters the used set gets its otherwise
  unattributed changing bits attributed to that type, with the
  MIN_DESIGNS discipline (a bit changing in a single design stays
  unattributed),
* a frame column shared by more than one grid column does not fire the
  fallback (the t1 audit's exclusivity: no peers),
* the activity attribution wins: a bit a used-set tile claims stays with
  that tile; the fallback only picks up the otherwise dead bits,
* configured types the corpus merely did not exercise are not fallback
  candidates (a stimulus gap, not the blind spot): only inert types
  (no PIPs and no sites) are,
* exclusivity derivation: the colmap path (crmap + frame_columns) and,
  without a colmap, the tile grid's own frame columns.
"""
import json

import numpy as np
import pytest

import windows

# Synthetic geometry: one clock region row (cr 0), UltraScale+ frame
# layout with 2 words (64 bits) per frame.  INT row gy=0 at bit 0 (row
#_bit 0, window [0, 16)), centre row gy=2 at the centre bits (row_bit 32,
# window [32, 64)).  Frame columns (major: frame indices):
#   1: 0..3    exclusive, grid column 10 (site-less RCLK_FAKE only)
#   2: 4..7    shared by grid columns 20 and 21 (RCLK_FAKE_S)
#   3: 8..11   exclusive, grid column 30 (used ACTIVE_T + RCLK_FAKE)
#   5: 12..15  exclusive, grid column 40 (two inert types: ambiguous)
#   6: 16..17  exclusive, grid column 50 (configured unused type)
NBF = 64  # bits per frame (wpf 2)
DESIGNS = 6


def _far(col, minor):
    return (0 << 24) | (0 << 18) | (col << 8) | minor


def _tiles():
    return {
        # centre row site-less type (the blind-spot class)
        'RCLK_FAKE_X10Y2': dict(type='RCLK_FAKE', gx=10, gy=2, sites='-'),
        'RCLK_FAKE_S20_X20Y2': dict(type='RCLK_FAKE_S', gx=20, gy=2,
                                    sites='-'),
        'RCLK_FAKE_S21_X21Y2': dict(type='RCLK_FAKE_S', gx=21, gy=2,
                                    sites='-'),
        'RCLK_FAKE_A_X30Y2': dict(type='RCLK_FAKE', gx=30, gy=2, sites='-'),
        # the configured, used type of the ACTIVE column
        'ACTIVE_X30Y0': dict(type='ACTIVE_T', gx=30, gy=0,
                             sites='BEL:ACTIVE'),
        # ambiguous column: two inert windowed types in one grid column
        'RCLK_OTHER_X40Y0': dict(type='RCLK_OTHER', gx=40, gy=0, sites='-'),
        'RCLK_FAKE_X40Y2': dict(type='RCLK_FAKE', gx=40, gy=2, sites='-'),
        # configured type the corpus never exercised (stimulus gap)
        'CFG_FAKE_X50Y0': dict(type='CFG_FAKE', gx=50, gy=0,
                               sites='BEL:CFG'),
    }


CRROW = {gy: 0 for gy in (0, 2)}


class FakeGrid:
    def __init__(self, tiles=None):
        self.tiles = tiles if tiles is not None else _tiles()
        self.crrow = CRROW

    def row_bit(self, gy):
        return {0: 0, 2: 32}.get(gy)

    def structural_window(self, name):
        t = self.tiles[name]
        if t['type'] == 'NULL':
            return None
        if t['gy'] == 2:
            return (0, 32, 32)
        if t['gy'] == 0:
            return (0, 0, 16)
        return None


class FakeDF:
    def __init__(self):
        self.arch = 'UltraScalePlus'
        self.wpf = 2
        self.frames = [_far(c, m) for c, m in
                       [(1, 0), (1, 1), (1, 2), (1, 3),
                        (2, 0), (2, 1), (2, 2), (2, 3),
                        (3, 0), (3, 1), (3, 2), (3, 3),
                        (5, 0), (5, 1), (5, 2), (5, 3),
                        (6, 0), (6, 1)]]
        self.index = {f: i for i, f in enumerate(self.frames)}


INERT = {'RCLK_FAKE', 'RCLK_FAKE_S', 'RCLK_OTHER'}


def _activity():
    """act[frame, bit] design masks, use masks, D.  Bit changes:
    exclusive column (frames 0..3): 40 in designs 0,1,2; 41 in 0,1;
    42 in 0 only (MIN_DESIGNS).  ACTIVE column (8..11): 5 in 0,1 (the
    used tile explains it); 40 in 2,3 (dead).  Shared column (4..7): 20
    in 0,1.  Ambiguous column (12..15): 30 in 0,1."""
    act = np.zeros((18, NBF, 1), dtype=np.uint64)

    def chg(frame, bit, designs):
        m = 0
        for d in designs:
            m |= 1 << d
        act[frame, bit, 0] = m

    chg(0, 40, (0, 1, 2))
    chg(0, 41, (0, 1))
    chg(0, 42, (0,))
    chg(4, 20, (0, 1))
    chg(8, 5, (0, 1))
    chg(8, 40, (2, 3))
    chg(12, 30, (0, 1))
    use = {'ACTIVE_X30Y0': 0b000011}  # used in designs 0, 1
    return act, use, DESIGNS


def _tg():
    return {
        'ACTIVE_X30Y0': dict(
            type='ACTIVE_T', gx=30, gy=0,
            bits=[dict(block=0, half=0, row=0, col=3,
                       base=f'0x{_far(3, 0):08x}', frames=4,
                       offset=0, nbits=16)]),
        'RCLK_FAKE_X10Y2': dict(type='RCLK_FAKE', gx=10, gy=2, bits=[]),
        'RCLK_FAKE_S20_X20Y2': dict(type='RCLK_FAKE_S', gx=20, gy=2,
                                    bits=[]),
        'RCLK_FAKE_S21_X21Y2': dict(type='RCLK_FAKE_S', gx=21, gy=2,
                                    bits=[]),
        'RCLK_FAKE_A_X30Y2': dict(type='RCLK_FAKE', gx=30, gy=2, bits=[]),
        'RCLK_OTHER_X40Y0': dict(type='RCLK_OTHER', gx=40, gy=0, bits=[]),
        'RCLK_FAKE_X40Y2': dict(type='RCLK_FAKE', gx=40, gy=2, bits=[]),
        'CFG_FAKE_X50Y0': dict(type='CFG_FAKE', gx=50, gy=0, bits=[]),
    }


def _colmap(tmp_path):
    path = str(tmp_path / 'colmap.json')
    with open(path, 'w') as f:
        json.dump(dict(crmap={'0': [0, 0, 0]},
                       colmap=[[0, 10, 1], [0, 20, 2], [0, 21, 2],
                               [0, 30, 3], [0, 40, 5], [0, 50, 6]]), f)
    return path


@pytest.fixture
def fixture(monkeypatch, tmp_path):
    """(grid, df, colmap path) wired into windows.py's learn()."""
    grid = FakeGrid()
    df = FakeDF()
    monkeypatch.setattr(windows.TG, 'Grid', lambda die: grid)
    monkeypatch.setattr(windows.TG, 'inert_types', lambda die: INERT)
    monkeypatch.setattr(windows.DD, 'DieFrames', lambda die: df)
    monkeypatch.setattr(windows.TG, 'activity',
                        lambda die, dframes, root: _activity())
    return grid, df, _colmap(tmp_path)


# ------------------------------------------------- learn() end to end

def test_exclusive_column_fallback(fixture):
    """The site-less type of an exclusive frame column gets its otherwise
    unattributed changing bits (the T1 blind spot), with MIN_DESIGNS:
    bit 40 (3 designs) and 41 (2 designs) are attributed relative to the
    centre row (rel 8, 9); bit 42 (1 design) stays unattributed."""
    grid, _df, colmap = fixture
    out = windows.learn('fake', 'designs', _tg(), colmap=colmap)
    w = out['RCLK_FAKE']
    assert w['lo'] == 8 and w['hi'] == 10, w
    assert w['bits'] == 3, w  # rel 8 twice (cols 1 and 3) + rel 9
    assert w['tiles'] == 2
    # bit 42 (1 design, MIN_DESIGNS) stays unattributed: a 4th bit would
    # be rel 10, and the window would end at 11
    assert w['hist'] == {'0': 3}


def test_shared_column_does_not_fire(fixture):
    """A frame column shared by two grid columns is not exclusive: its
    changing bits stay unattributed (no type entry), even though its
    columns hold an inert type."""
    _grid, _df, colmap = fixture
    out = windows.learn('fake', 'designs', _tg(), colmap=colmap)
    assert 'RCLK_FAKE_S' not in out


def test_activity_attribution_wins(fixture):
    """The used tile keeps the bit it explains (ACTIVE_T rel 5); the
    fallback adds only the otherwise dead bits of the same exclusive
    column (rel 8 -- bit 40 of frame 8, which ACTIVE_T does not explain:
    it is unused in the designs the bit changes in).  Mutant: a fallback
    that re-attributes claimed bits gives RCLK_FAKE a 4th bit."""
    _grid, _df, colmap = fixture
    out = windows.learn('fake', 'designs', _tg(), colmap=colmap)
    a = out['ACTIVE_T']
    assert (a['lo'], a['hi'], a['bits']) == (5, 6, 1), a
    f = out['RCLK_FAKE']
    assert f['bits'] == 3, f
    assert sorted(f['hist']) == ['0']  # rels 8, 9, 8: no rel -27 (bit 5)


def test_configured_unused_type_is_not_a_candidate(fixture):
    """A configured type the corpus never exercised (CFG_FAKE: a stimulus
    gap, not the blind spot) does not become a fallback candidate: its
    exclusive column's bits stay unattributed."""
    _grid, _df, colmap = fixture
    out = windows.learn('fake', 'designs', _tg(), colmap=colmap)
    assert 'CFG_FAKE' not in out


def test_without_colmap_uses_the_tile_grid_columns(fixture):
    """No colmap: the frame columns come from the tile grid's own
    regions (by_col) -- only the ACTIVE column (grid column 30, the one
    with a regioned tile) is visible; its dead bit is attributed, the
    site-less-only column 10 is not."""
    _grid, _df, _colmap = fixture
    out = windows.learn('fake', 'designs', _tg())
    f = out['RCLK_FAKE']
    assert f['bits'] == 1, f  # only frame 8's dead bit 40 (rel 8)
    assert (f['lo'], f['hi']) == (8, 9)


# --------------------------------------------- exclusive_columns() direct

def _by_col(tg):
    """learn()'s by_col of the fixture tile grid (the no-colmap input)."""
    findex = FakeDF().index
    by_col = {}
    for name, t in tg.items():
        for r in t['bits']:
            if r['block'] == 0:
                fc = (findex[int(r['base'], 16)], r['frames'])
                cr = CRROW[t['gy']]
                by_col.setdefault((cr, t['gx']), fc)
    return by_col


def test_exclusive_columns_derivation(fixture, tmp_path):
    """The exclusivity derivation on the synthetic layout: column 1 (one
    grid column, one inert windowed type) and column 3 (the used ACTIVE_T
    excluded, the inert RCLK_FAKE the only candidate) are exclusive; the
    shared column 2 (two grid columns), the ambiguous column 5 (two inert
    types) and the configured-type column 6 are not.  The colmap path
    derives both; the by_col path only the regioned column 3."""
    grid, df, _ = fixture
    use = _activity()[1]
    fb = windows.exclusive_columns(grid, df, _by_col(_tg()), use, INERT)
    assert fb == {8: (4, 'RCLK_FAKE', 'RCLK_FAKE_A_X30Y2')}
    fb2 = windows.exclusive_columns(grid, df, _by_col(_tg()), use, INERT,
                                    colmap=_colmap(tmp_path))
    assert fb2 == {
        0: (4, 'RCLK_FAKE', 'RCLK_FAKE_X10Y2'),
        8: (4, 'RCLK_FAKE', 'RCLK_FAKE_A_X30Y2'),
    }


def test_exclusive_columns_no_colmap_by_col(fixture):
    """Without a colmap the derivation uses the tile grid's own frame
    columns: only grid column 30 (regioned ACTIVE_T tile) is visible."""
    grid, df, _ = fixture
    fb = windows.exclusive_columns(grid, df, _by_col(_tg()),
                                   _activity()[1], INERT)
    assert set(fb) == {8}