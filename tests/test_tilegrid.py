# Copyright 2020-2026 F4PGA Authors
# SPDX-License-Identifier: Apache-2.0
"""Tests for the centre-window invariant of the tile grid learner.

The centre window (the HCLK / RCLK bits of a clock region row) belongs to
the centre row's type: a tile in an INT row of the upper half starts
above the centre bits and never owns them.  A learnt window of an
upper-half tile type reaching down into the centre window is clipped at
the first bit above the centre (tilegrid.Grid.tile_window) -- the old
flow's AMS entry (offset 1488 = 1536 - 48, nbits 1488 = nbf / 2 on every
die) came from exactly such a window: the centre row's option presence
marker bit caught by an overlapping probe region, attributed to the
AMS type one row (48 bits) below its grid row.

Hermetic: a synthetic UltraScalePlus die (one clock region row, 60 INT
rows, the centre row between them), no real DB, no designs, no Vivado.
"""
import tilegrid

# Synthetic UltraScalePlus geometry (tilegrid.GEOM): rows=60, bpr=48,
# centre=96 -> centre bits [1440, 1536), first bit above the centre 1536,
# frame 2976 bits.  One clock region row (cr X0Y0): INT tiles (type INT,
# site-less filler column gx=0) at gy 63..123 except the centre row
# gy=93, so gy=92 is INT row 30 (the first row above the centre,
# row_bit 1536) and gy=94 is INT row 29 (row_bit 1392).  The sited
# AMS-like tile sits at (10, 92) above an empty column (its structural
# window spans to the frame top, like the real xcku3p AMS tile), the
# site-less RCLK-like tile at (10, 93) in the centre row, and a sited
# LOWER-like tile at (10, 94).
GYS = [gy for gy in range(63, 124) if gy != 93]


class FakeDie:
    arch = 'UltraScalePlus'

    def __init__(self, tmp_path):
        lines = []
        for gy in GYS:
            lines.append(f'tile INT_F_X0Y{gy} INT 0 {gy} X0Y0 -')
        lines.append('tile AMS_LIKE_X10Y92 AMS 10 92 X0Y0 BEL:AMS')
        lines.append('tile RCLK_LIKE_X10Y93 RCLK_LIKE 10 93 X0Y0 -')
        lines.append('tile LOWER_LIKE_X10Y94 LOWER_LIKE 10 94 X0Y0 '
                     'BEL:LOW')
        self.tiles_tsv = str(tmp_path / 'tiles.tsv')
        with open(self.tiles_tsv, 'w') as f:
            f.write('\n'.join(lines) + '\n')


CENTER_LO = 1440        # first centre bit
CENTER_HI = 1536        # first bit above the centre (INT row 30's base)
FRAME_BITS = 2976       # 93 words x 32


def _grid(tmp_path):
    g = tilegrid.Grid(FakeDie(tmp_path))
    # sanity of the synthetic layout itself
    assert g.rowidx[92] == 30 and g.row_bit(92) == CENTER_HI
    assert g.row_bit(93) == CENTER_LO
    assert g.rowidx[94] == 29 and g.row_bit(94) == 29 * 48
    assert g.structural_window('AMS_LIKE_X10Y92') == (0, CENTER_HI,
                                                      FRAME_BITS - CENTER_HI)
    return g


def test_structural_window_of_the_ams_like_tile(tmp_path):
    """Without a learnt window the tile keeps its structural window:
    [1536, 2976) -- the re-learned AMS entry's shape."""
    g = _grid(tmp_path)
    assert g.tile_window('AMS_LIKE_X10Y92') == (0, CENTER_HI,
                                                FRAME_BITS - CENTER_HI)


def test_learnt_window_into_the_centre_window_is_clipped(tmp_path):
    """The old flow's poisoned window (rel -48: the centre row's presence
    marker bit attributed one row below the tile's grid row) is clipped
    at the first bit above the centre: the entry stays (1536, 1440)
    instead of the (1488, 1488) = (nbf/2, nbf/2) fingerprint."""
    g = _grid(tmp_path)
    g.type_windows['AMS'] = (-48, 324)
    assert g.tile_window('AMS_LIKE_X10Y92') == (0, CENTER_HI,
                                                FRAME_BITS - CENTER_HI)


def test_learnt_window_above_the_centre_is_kept(tmp_path):
    """The clip is one-sided: an upper-half tile's learnt window may
    still reach down over other INT rows' territory (above the centre),
    it only stops at the centre window."""
    g = _grid(tmp_path)
    # rel (-96, 96): [1440, 1632) would reach into the centre window;
    # the clip lifts lo to 1536, the structural union then spans to the
    # frame top.
    g.type_windows['AMS'] = (-96, 96)
    assert g.tile_window('AMS_LIKE_X10Y92') == (0, CENTER_HI,
                                                FRAME_BITS - CENTER_HI)
    # a window whose lo is already above the centre is untouched
    g.type_windows['AMS'] = (48, 300)
    assert g.tile_window('AMS_LIKE_X10Y92') == (0, CENTER_HI,
                                                FRAME_BITS - CENTER_HI)


def test_lower_half_tile_is_not_clipped(tmp_path):
    """A tile below the centre keeps a learnt window reaching up into
    and across the centre bits (a tall block's structural span covers
    them; the invariant does not apply to its row)."""
    g = _grid(tmp_path)
    g.type_windows['LOWER_LIKE'] = (-100, 300)
    cr, lo, n = g.tile_window('LOWER_LIKE_X10Y94')
    # base 1392 + (-100) = 1292, below the centre start: the clip must
    # not have lifted it (an upper-half mutant would).
    assert lo == 1392 - 100
    assert lo < CENTER_LO


def test_centre_row_type_is_not_clipped(tmp_path):
    """The centre row's own type keeps its learnt window (its tiles hold
    the centre bits; the invariant is about the tiles ABOVE the centre
    reaching down, not the centre row reaching over)."""
    g = _grid(tmp_path)
    # LOWER_LIKE gets a learnt window of its own row: out of the
    # owner-clip's candidate set, so the clip under test is the only
    # mechanism that could move the centre-row window.
    g.type_windows['LOWER_LIKE'] = (0, 48)
    g.type_windows['RCLK_LIKE'] = (-48, 96)
    cr, lo, n = g.tile_window('RCLK_LIKE_X10Y93')
    # base 1440 + (-48) = 1392 stays (the row below the centre is not
    # the centre window, and rowidx has no entry for the centre row);
    # the structural centre window is kept in the union.
    assert lo == CENTER_LO - 48
    assert lo + n >= CENTER_HI  # the centre bits are inside the window


def test_probe_windows_are_not_clipped(tmp_path):
    """In probe mode the +-span windows stay unclipped: the probe tile
    grid must cover the full span around the grid row (the invariant is
    a learning-output rule, not a probe-window rule)."""
    g = _grid(tmp_path)
    g.probe = True
    g.type_windows['AMS'] = (-2976, 2976)
    assert g.tile_window('AMS_LIKE_X10Y92') == (0, CENTER_HI - 2976,
                                                2 * 2976)