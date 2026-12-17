#!/usr/bin/env python3
# Copyright 2020-2026 F4PGA Authors
# SPDX-License-Identifier: Apache-2.0
"""Tests for the package-pin export (generic/python/packagepins.py,
generic/python/export_packagepins.py, xcheck_prjxray.py
--package-pins).

Everything runs on synthetic raw dumps and synthetic trees -- no
Vivado, no build tree (the dump fixtures stand in for what
generic/tcl/dump_packagepins.tcl writes).  The consumer-contract tests
re-implement the three read loops of the consumers verbatim (the
tests/test_sitetypes.py schema-contract pattern), including their
unguarded-lookup failure modes.  Plus skip-if-absent real-data tests
against the old prjuray-db zynqusp checkout and the prjxray-db
checkout, when present: their locations come from the
PRJURAY_TEST_OLD_DB (the old checkout's zynqusp family directory) and
PRJURAY_TEST_PRJXRAY_DB (the prjxray-db checkout root) environment
variables -- defaults: the development machine's /tmp/opencode
checkouts; the published-database checkout (PUB_DB) is repo-relative.
"""
import collections
import csv as csvmod
import json
import os
import sys

import pytest

import dies as dieslib
import export_packagepins as exp
import packagepins as pkg
import xcheck_prjxray as xc

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PUB_DB = os.path.join(REPO, 'database', 'prjuray-db-ultrascaleplus')
# External checkouts, env-var driven (skip-if-absent keeps CI safe):
#   PRJURAY_TEST_OLD_DB     -- old prjuray-db checkout's zynqusp
#                               family directory (US+ package_pins.csv)
#   PRJURAY_TEST_PRJXRAY_DB -- prjxray-db checkout root (Series7
#                               package_pins.csv under <fam>/<part>/)
OLD_DB = os.environ.get('PRJURAY_TEST_OLD_DB',
                        '/tmp/opencode/prjuray-db-old/zynqusp')
OPENXC7_DB = os.environ.get('PRJURAY_TEST_PRJXRAY_DB',
                            '/tmp/opencode/prjxray-db-openxc7')

PART = 'xcku3p-ffva676-1-i'


def _t(*fields):
    return '\t'.join(str(f) for f in fields)


# A minimal dump in Vivado collection order (deliberately NOT natural
# order -- the exporter re-sorts): 4 mapped IOB pins (the A2 / A10 /
# AA21 digit-boundary trap), one SYSMONE4 pin with the empty BANK
# normalized to "-", one unmapped GT-style pin (the 005-pins skip
# case, made visible), one PS8 pin (PS rows stay in the CSV:
# arch-defs filters PSS* tiles itself).
DUMP = '\n'.join([
    _t('part', PART, 'xcku3p', 'FFVA676', '1'),
    _t('pkgpin', 'E5', 'PS8_X0Y0', 'PSS_ALTO_X0Y0', '502',
       'PS_MIO57_502'),
    _t('pkgpin', 'A2', 'IOB_X1Y1', 'HPIO_RIGHT_X32Y1', '35',
       'IO_L1P_T0_35'),
    _t('pkgpin', 'AA21', 'IOB_X1Y2', 'HPIO_RIGHT_X32Y1', '35',
       'IO_L2P_T0_35'),
    _t('pkgpin', 'C3', 'SYSMONE4_X0Y0', 'AMS_X24Y150', '-', 'VP'),
    _t('pkgpin', 'A10', 'IOB_X1Y3', 'HPIO_RIGHT_X32Y2', '35',
       'IO_L3P_T0_35'),
    _t('pkgpin', 'D3', '-', '-', '112', 'GTYTXN0_112'),
    _t('pkgpin', 'B1', 'IOB_X1Y4', 'HPIO_RIGHT_X32Y2', '34',
       'IO_L4P_T0_34'),
    _t('pkgcensus', PART, 7, 6, 1),
]) + '\n'

# The CSV the fixture must produce: the exact header, the mapped pins
# only (D3 excluded), natural order (A2 < A10 < AA21 -- the digit
# boundary a lexicographic sort gets wrong), "-" kept for the
# SYSMONE4 bank, the PS row kept.
CSV_EXPECTED = '\n'.join([
    'pin,bank,site,tile,pin_function',
    'A2,35,IOB_X1Y1,HPIO_RIGHT_X32Y1,IO_L1P_T0_35',
    'A10,35,IOB_X1Y3,HPIO_RIGHT_X32Y2,IO_L3P_T0_35',
    'AA21,35,IOB_X1Y2,HPIO_RIGHT_X32Y1,IO_L2P_T0_35',
    'B1,34,IOB_X1Y4,HPIO_RIGHT_X32Y2,IO_L4P_T0_34',
    'C3,-,SYSMONE4_X0Y0,AMS_X24Y150,VP',
    'E5,502,PS8_X0Y0,PSS_ALTO_X0Y0,PS_MIO57_502',
]) + '\n'

# The flow's own site inventory for the (site, tile) join (G4-2):
# dump_tiles.tcl records (tile <name> <type> <gx> <gy> <cr> <sites>
# <int_x> <int_y>).
TILES_TSV = '\n'.join([
    f'part {PART} xcku3p kintexuplus',
    'tile HPIO_RIGHT_X32Y1 HPIO_RIGHT 64 252 - '
    'IOB_X1Y1:HPIOB_M,IOB_X1Y2:HPIOB_M 10 10',
    'tile HPIO_RIGHT_X32Y2 HPIO_RIGHT 66 252 - '
    'IOB_X1Y3:HPIOB_M,IOB_X1Y4:HPIOB_M 12 10',
    'tile AMS_X24Y150 AMS 68 300 - SYSMONE4_X0Y0:SYSMONE4 14 12',
    'tile PSS_ALTO_X0Y0 PSS_ALTO 70 150 - PS8_X0Y0:PS8 16 6',
]) + '\n'

PARTS_TXT = '\n'.join([
    f'{PART} kintexuplus UltraScalePlus xcku3p FFVA676 1 -',
    'xcku3p-ffva676-3-i kintexuplus UltraScalePlus xcku3p FFVA676 3 -',
    'xcku5p-ffva676-1-i kintexuplus UltraScalePlus xcku5p FFVA676 1 -',
]) + '\n'

DIE_GROUPS = [{'arch': 'kintexuplus', 'sig': 'synthetic', 'devices': [
    {'device': 'xcku3p', 'part': PART, 'ntiles': 10},
    {'device': 'xcku5p', 'part': 'xcku5p-ffva676-1-i', 'ntiles': 10}]}]

# A Stage 2 connectivity dump with pkgpin hook records for two of the
# fixture's pins (the containment cross-check input; the real dump is
# TAB separated, read_conn_records splits on any whitespace).
CONN_TXT = '\n'.join([
    _t('site', 'HPIO_RIGHT_X32Y1', 'IOB_X1Y1', 'HPIOB_M', '-'),
    _t('site', 'HPIO_RIGHT_X32Y1', 'IOB_X1Y2', 'HPIOB_M', '-'),
    _t('pkgpin', 'IOB_X1Y1', 'A2'),
    _t('pkgpin', 'IOB_X1Y2', 'AA21'),
]) + '\n'


@pytest.fixture
def dump(tmp_path):
    def _dump(name='pp.txt', text=DUMP):
        p = tmp_path / name
        p.write_text(text)
        return str(p)
    return _dump


# ---------------------------------------------------------------------------
# 1. Parser


def test_parse(dump):
    r = pkg.parse(dump())
    assert r['parse_problems'] == []
    assert r['part'] == dict(part=PART, device='xcku3p',
                             package='FFVA676', speed='1')
    assert len(r['pins']) == 7
    assert r['pins']['A2'] == dict(site='IOB_X1Y1',
                                   tile='HPIO_RIGHT_X32Y1', bank='35',
                                   pin_function='IO_L1P_T0_35')
    # "-" kept as the missing marker (site / tile / bank).
    assert r['pins']['D3'] == dict(site='-', tile='-', bank='112',
                                   pin_function='GTYTXN0_112')
    assert r['pins']['C3']['bank'] == '-'
    assert r['census'] == dict(total=7, mapped=6, unmapped=1)
    assert r['duplicates'] == []
    # Dump order preserved (the exporter re-sorts).
    assert list(r['pins']) == ['E5', 'A2', 'AA21', 'C3', 'A10', 'D3',
                               'B1']


def test_parse_bounds(dump):
    # N-7 pattern: a truncated / malformed line is collected as a
    # problem and skipped -- never an IndexError, never a silent
    # misparse; the good records around it still parse.
    text = (DUMP
            + 'pkgpin\tTRUNC\tIOB_X1Y1\tT\t35\n'      # 5 fields
            + 'weird\tkind\tfields\n'                  # unknown kind
            + 'pkgpin\tX1\tS\tT\t35\tF\textra\n')     # 7 fields
    r = pkg.parse(dump('bad.txt', text))
    assert len(r['parse_problems']) == 3
    assert any('pkgpin record with 5 fields' in p
               for p in r['parse_problems'])
    assert any('unknown record kind' in p for p in r['parse_problems'])
    assert any('pkgpin record with 7 fields' in p
               for p in r['parse_problems'])
    assert len(r['pins']) == 7
    assert r['census'] == dict(total=7, mapped=6, unmapped=1)
    # A non-numeric census count is a problem, not a crash.
    text = DUMP.replace(_t('pkgcensus', PART, 7, 6, 1),
                        _t('pkgcensus', PART, 7, 'a', 1))
    r = pkg.parse(dump('census.txt', text))
    assert any('non-numeric counts' in p for p in r['parse_problems'])
    assert r['census'] is None


def test_parse_duplicate_pin(dump):
    text = DUMP + _t('pkgpin', 'A2', 'IOB_X9Y9', 'HPIO_RIGHT_X32Y9',
                     '99', 'IO_L9P_T0_99') + '\n'
    r = pkg.parse(dump('dup.txt', text))
    assert r['duplicates'] == ['A2']
    assert any('duplicate pin A2' in p for p in r['parse_problems'])
    # First occurrence wins the dict ...
    assert r['pins']['A2']['site'] == 'IOB_X1Y1'
    # ... and the record count now disagrees with the census (the
    # duplicated record is visible, not silently merged).
    problems, stats = pkg.validate(r)
    assert any('census total 7 != 8 pkgpin records' in p
               for p in problems)
    assert stats['duplicates'] == 1


def test_parse_identity(dump):
    # The identity record guards against a dump mix-up: the expected
    # part must match, a second identity record is a problem, and a
    # dump without one reports "no part identity record".
    r = pkg.parse(dump(), expect_part=PART)
    assert r['parse_problems'] == []
    r = pkg.parse(dump(), expect_part='xcku5p-ffva676-1-i')
    assert any('expected xcku5p-ffva676-1-i' in p
               for p in r['parse_problems'])
    r = pkg.parse(dump('nopart.txt',
                       '\n'.join(l for l in DUMP.splitlines()
                                 if not l.startswith('part\t'))
                       + '\n'))
    assert any('no part identity record' in p for p in r['parse_problems'])
    text = DUMP + _t('part', 'other', 'd', 'p', '1') + '\n'
    r = pkg.parse(dump('twopart.txt', text))
    assert any('second part record' in p for p in r['parse_problems'])
    assert r['part']['part'] == PART


def test_parse_second_census(dump):
    text = DUMP + _t('pkgcensus', PART, 8, 7, 1) + '\n'
    r = pkg.parse(dump('census2.txt', text))
    assert any('second pkgcensus record' in p
               for p in r['parse_problems'])


# ---------------------------------------------------------------------------
# 2. Validation


def test_validate_clean(dump):
    r = pkg.parse(dump())
    problems, stats = pkg.validate(r)
    assert problems == []
    assert stats['mapped'] == 6 and stats['unmapped'] == 1
    assert stats['empty_bank'] == 1 and stats['missing_tile'] == 0
    assert dict(stats['prefixes']) == {'IOB': 4, 'SYSMONE4': 1,
                                       'PS8': 1}
    assert stats['tiles_checked'] == 0  # no inventory given


def test_validate_census_mismatch(dump):
    text = DUMP.replace(_t('pkgcensus', PART, 7, 6, 1),
                        _t('pkgcensus', PART, 7, 6, 0))
    problems, _ = pkg.validate(pkg.parse(dump('bad.txt', text)))
    assert any('6 mapped + 0 unmapped != total 7' in p
               for p in problems)
    assert any('census unmapped 0 != 1 pins' in p for p in problems)


def test_validate_site_syntax(dump):
    text = DUMP.replace(_t('pkgpin', 'B1', 'IOB_X1Y4',
                           'HPIO_RIGHT_X32Y2', '34', 'IO_L4P_T0_34'),
                        _t('pkgpin', 'B1', 'BOGUS', 'HPIO_RIGHT_X32Y2',
                           '34', 'IO_L4P_T0_34'))
    problems, stats = pkg.validate(pkg.parse(dump('bad.txt', text)))
    assert any("site 'BOGUS' is not a <prefix>_X<x>Y<y> site name"
               in p for p in problems)
    assert stats['prefixes']['BOGUS'] == 1


def test_validate_missing_tile_and_bank(dump):
    text = DUMP.replace(_t('pkgpin', 'B1', 'IOB_X1Y4',
                           'HPIO_RIGHT_X32Y2', '34', 'IO_L4P_T0_34'),
                        _t('pkgpin', 'B1', 'IOB_X1Y4', '-', '34',
                           'IO_L4P_T0_34'))
    problems, stats = pkg.validate(pkg.parse(dump('bad.txt', text)))
    assert any('mapped site IOB_X1Y4 has no tile' in p
               for p in problems)
    assert stats['missing_tile'] == 1
    text = DUMP.replace(_t('pkgpin', 'B1', 'IOB_X1Y4',
                           'HPIO_RIGHT_X32Y2', '34', 'IO_L4P_T0_34'),
                        _t('pkgpin', 'B1', 'IOB_X1Y4',
                           'HPIO_RIGHT_X32Y2', 'abc', 'IO_L4P_T0_34'))
    problems, _ = pkg.validate(pkg.parse(dump('bad2.txt', text)))
    assert any("bank 'abc' is not an integer" in p for p in problems)


def test_validate_tiles_join(dump, tmp_path):
    # The (site, tile) join against the flow's own inventory (G4-2):
    # the matching inventory is clean, a displaced site is a problem.
    r = pkg.parse(dump())
    sites = {}
    with open(str(tmp_path / 't.tsv'), 'w') as f:
        f.write(TILES_TSV)
    import connectivity as conn
    _part, tiles = conn.parse_tiles_tsv(str(tmp_path / 't.tsv'))
    for tile, t in tiles.items():
        for s, st in t['sites'].items():
            sites[s] = (tile, st)
    problems, stats = pkg.validate(r, tiles_sites=sites)
    assert problems == []
    assert stats['tiles_checked'] == 6 and stats['tiles_unmatched'] == 0
    assert dict(stats['types']) == {'HPIOB_M': 4, 'SYSMONE4': 1,
                                    'PS8': 1}
    # IOB_X1Y1 lives in HPIO_RIGHT_X32Y1 per the inventory; the dump
    # says HPIO_RIGHT_X32Y1 too -- displace the inventory instead.
    sites['IOB_X1Y1'] = ('HPIO_WRONG_X0Y0', 'HPIOB_M')
    problems, stats = pkg.validate(r, tiles_sites=sites)
    assert stats['tiles_unmatched'] == 1
    assert any('is in tile HPIO_WRONG_X0Y0 per the flow dumps, not '
               'HPIO_RIGHT_X32Y1' in p for p in problems)


def test_validate_duplicate(dump):
    text = DUMP + _t('pkgpin', 'A2', 'IOB_X9Y9', 'HPIO_RIGHT_X32Y9',
                     '99', 'IO_L9P_T0_99') + '\n'
    problems, stats = pkg.validate(pkg.parse(dump('dup.txt', text)))
    assert stats['duplicates'] == 1
    assert any('pin A2 appears more than once' in p for p in problems)


# ---------------------------------------------------------------------------
# 3. The CSV: schema contract, natural order, exclusions


def test_build_csv(dump):
    r = pkg.parse(dump())
    assert pkg.build_csv(r) == CSV_EXPECTED


def test_build_csv_exclusions(dump, tmp_path):
    r = pkg.parse(dump())
    text = pkg.build_csv(r)
    # The unmapped pin (site "-") never reaches the CSV: both
    # nextpnr consumers would KeyError on it.
    assert not any(l.startswith('D3,') for l in text.splitlines())
    # A mapped site with a "-" tile is excluded too (arch-defs'
    # site-in-tile lookup would crash on it).
    notile = DUMP.replace(_t('pkgpin', 'B1', 'IOB_X1Y4',
                             'HPIO_RIGHT_X32Y2', '34',
                             'IO_L4P_T0_34'),
                          _t('pkgpin', 'B1', 'IOB_X1Y4', '-', '34',
                             'IO_L4P_T0_34'))
    p = tmp_path / 'notile.txt'
    p.write_text(notile)
    assert not any(l.startswith('B1,')
                   for l in pkg.build_csv(pkg.parse(str(p)))
                   .splitlines())
    # The duplicated pin is excluded too (arch-defs' uniqueness
    # assert): neither occurrence is exported.
    dups = DUMP + _t('pkgpin', 'A2', 'IOB_X9Y9', 'HPIO_RIGHT_X32Y9',
                     '99', 'IO_L9P_T0_99') + '\n'
    p = tmp_path / 'dup.txt'
    p.write_text(dups)
    assert not any(l.startswith('A2,')
                   for l in pkg.build_csv(pkg.parse(str(p)))
                   .splitlines())


def test_site_dash_exclusion_independent(tmp_path):
    """The review's mutation-gap fixture: every other fixture's
    unmapped pin carries "-" in BOTH site and tile, so the tile
    clause alone could mask a dropped site clause.  A "-"-site pin
    with a REAL tile pins the consumer-critical exclusion on its own
    -- a shape the TCL does not produce (its get_sites-empty branch
    emits both markers), but a hand-edited dump can, and the clause
    must not depend on the tile marker (both nextpnr trees would
    KeyError on the "-" site)."""
    text = DUMP.replace(_t('pkgcensus', PART, 7, 6, 1),
                        _t('pkgpin', 'G7', '-', 'HPIO_RIGHT_X32Y1',
                           '35', 'IO_L7P_T0_35') + '\n'
                        + _t('pkgcensus', PART, 8, 6, 2))
    p = tmp_path / 'g7.txt'
    p.write_text(text)
    r = pkg.parse(str(p))
    assert r['parse_problems'] == []
    assert 'G7' not in [row[0] for row in pkg.consumer_rows(r)]
    assert not any(l.startswith('G7,')
                   for l in pkg.build_csv(r).splitlines())
    problems, stats = pkg.validate(r)
    assert problems == []
    assert stats['unmapped'] == 2 and stats['mapped'] == 6


def test_natural_sort():
    # The digit-boundary trap: "A2" before "A10" before "AA21" (a
    # plain lexicographic sort interleaves them wrongly -- the
    # ordering the upstream files the spec verified use).
    assert pkg.pin_sort_key('A2') < pkg.pin_sort_key('A10')
    assert pkg.pin_sort_key('A10') < pkg.pin_sort_key('AA21')
    pins = ['AA21', 'A10', 'E5', 'A2', 'C3', 'B1']
    assert sorted(pins, key=pkg.pin_sort_key) == \
        ['A2', 'A10', 'AA21', 'B1', 'C3', 'E5']
    # Non-conforming names still sort deterministically.
    assert pkg.pin_sort_key('GND') == ('GND', 0)


def test_read_csv_round_trip(dump):
    # The CSV text <-> row mapping is lossless (no field contains a
    # comma -- the schema contract), and read_csv is the consumer /
    # xcheck view.
    r = pkg.parse(dump())
    text = pkg.build_csv(r)
    import tempfile
    with tempfile.NamedTemporaryFile('w', suffix='.csv',
                                     delete=False) as f:
        f.write(text)
        path = f.name
    rows = pkg.read_csv(path)
    os.unlink(path)
    expected = {pin: (bank, site, tile, fn) for pin, bank, site,
                tile, fn in pkg.consumer_rows(r)}
    assert rows == expected
    rebuilt = [pkg.CSV_HEADER] + [
        ','.join((pin,) + t) for pin, t in
        sorted(rows.items(), key=lambda kv: pkg.pin_sort_key(kv[0]))]
    assert '\n'.join(rebuilt) + '\n' == text


# ---------------------------------------------------------------------------
# 4. Consumer-contract tests: the readers' loops, verbatim


def _gatecat_load(csv_text, sites_by_name):
    """gatecat/nextpnr xilinx_device.py:497-505, verbatim: only pin +
    site are read, >= 3 comma fields required, the header is skipped
    by the literal sl[2] == "site" test, and sites_by_name[site] is
    an UNGUARDED lookup (KeyError on a site outside the tilegrid)."""
    class Site:
        def __init__(self):
            self.package_pin = None

    class Dev:
        def __init__(self):
            self.sites_by_name = {s: Site() for s in sites_by_name}

    d = Dev()
    for line in csv_text.splitlines():
        sl = line.strip().split(",")
        if len(sl) < 3:
            continue
        if sl[2] == "site":
            continue  # header
        d.sites_by_name[sl[2]].package_pin = sl[0]
    return d


def test_consumer_gatecat_loop(dump):
    r = pkg.parse(dump())
    text = pkg.build_csv(r)
    # The fixture tilegrid's sites (the consumer builds sites_by_name
    # from the tile grid): every exported row resolves.
    grid_sites = ['IOB_X1Y1', 'IOB_X1Y2', 'IOB_X1Y3', 'IOB_X1Y4',
                  'SYSMONE4_X0Y0', 'PS8_X0Y0']
    d = _gatecat_load(text, grid_sites)
    assert d.sites_by_name['IOB_X1Y1'].package_pin == 'A2'
    assert d.sites_by_name['IOB_X1Y4'].package_pin == 'B1'
    assert d.sites_by_name['PS8_X0Y0'].package_pin == 'E5'
    # The hard requirement, documented: a "-" site (an unmapped pin
    # leaked into the CSV) or any site outside the tilegrid raises
    # KeyError and aborts the import -- hence the exclusion.
    with pytest.raises(KeyError):
        _gatecat_load('pin,bank,site,tile,pin_function\n'
                      'D3,112,-,-,GTYTXN0_112\n', grid_sites)


def test_consumer_openxc7_loop(tmp_path):
    """openXC7/nextpnr himbaechel xilinx_device.py:535-554, verbatim:
    packages are discovered by scanning directories that start with
    the fabric name; the package identity is the name before the
    first "-"; first-seen wins across speed grades -- so publishing
    the same CSV into every grade directory is harmless and expected
    (the Q9 duplicate)."""
    class Package:
        def __init__(self, name):
            self.name = name
            self.pin_map = {}

    class Dev:
        def __init__(self):
            self.packages = {}

    root = tmp_path / 'db'
    for grade in ('1', '3'):
        d = root / f'xc7a50tcpg236-{grade}'
        d.mkdir(parents=True)
        (d / 'package_pins.csv').write_text(CSV_EXPECTED)
    d = Dev()
    fabricname = 'xc7a50t'
    prjxray_root = str(root)
    for entry in os.scandir(prjxray_root):
        if not entry.is_dir() or not entry.name.startswith(fabricname):
            continue
        device_postfix = entry.name[len(fabricname):]
        if len(device_postfix) == 0:
            continue
        package_name = device_postfix.split("-")[0]
        if package_name in d.packages:
            continue  # already seen in a different speed grade
        with open(prjxray_root + "/" + entry.name +
                  "/package_pins.csv") as ppf:
            p = Package(name=package_name)
            for line in ppf:
                sl = line.strip().split(",")
                if len(sl) < 3:
                    continue
                if sl[2] == "site":
                    continue  # header
                p.pin_map[sl[0]] = sl[2]
            d.packages[package_name] = p
    # Both grade directories dedup to one package.
    assert set(d.packages) == {'cpg236'}
    assert d.packages['cpg236'].pin_map['A2'] == 'IOB_X1Y1'


def test_consumer_archdefs_loop(dump, tmp_path):
    """f4pga-arch-defs prjxray_create_pinmap_csv.py:104-127,164-189:
    DictReader column names, the pin-uniqueness assert, the
    site-in-tile lookup (KeyError when the site is not in the tile
    named by the tile column), and the PSS* tile skip -- the consumer
    filters PS pins itself, the file keeps them."""
    path = tmp_path / 'package_pins.csv'
    path.write_text(pkg.build_csv(pkg.parse(dump())))
    # The channels DB view: site -> containing tile.
    site_instances = {'IOB_X1Y1': 'HPIO_RIGHT_X32Y1',
                      'IOB_X1Y2': 'HPIO_RIGHT_X32Y1',
                      'IOB_X1Y3': 'HPIO_RIGHT_X32Y2',
                      'IOB_X1Y4': 'HPIO_RIGHT_X32Y2',
                      'SYSMONE4_X0Y0': 'AMS_X24Y150',
                      'PS8_X0Y0': 'PSS_ALTO_X0Y0'}
    pin_to_iob = {}
    skipped = 0
    with open(path) as f:
        for line in csvmod.DictReader(f):
            if line['tile'].startswith('PSS'):
                skipped += 1
                continue
            assert line['pin'] not in pin_to_iob
            pin_to_iob[line['pin']] = line['site']
            # The unguarded site-in-tile lookup: KeyError otherwise.
            assert site_instances[line['site']] == line['tile']
    assert skipped == 1               # the PS row (E5)
    assert set(pin_to_iob) == {'A2', 'A10', 'AA21', 'B1', 'C3'}
    # A site outside the channels DB crashes the consumer.
    with pytest.raises(KeyError):
        site_instances['IOB_X9Y9']


def test_consumer_fasm2frames_loop(dump, tmp_path):
    """prjxray/utils/fasm2frames.py:133-152, faithful shapes:
    ``bank_to_tile = defaultdict(lambda: set())`` with
    ``bank_to_tile[pin["bank"]].add(pin["tile"])`` (set-add) and
    ``tile_to_bank = {}`` with ``tile_to_bank[pin["tile"]] =
    pin["bank"]`` (LAST-WINS assignment -- not a set).  The "-" bank
    of the SYSMONE4 normalization is a valid dict key (the old DB
    tolerated its empty string)."""
    path = tmp_path / 'package_pins.csv'
    path.write_text(pkg.build_csv(pkg.parse(dump())))
    bank_to_tile = collections.defaultdict(set)
    tile_to_bank = {}
    with open(path) as f:
        for pin in csvmod.DictReader(f):
            bank_to_tile[pin['bank']].add(pin['tile'])
            tile_to_bank[pin['tile']] = pin['bank']
    assert '-' in bank_to_tile
    assert bank_to_tile['-'] == {'AMS_X24Y150'}
    assert tile_to_bank['PSS_ALTO_X0Y0'] == '502'
    # Last-wins: HPIO_RIGHT_X32Y2 carries A10 (bank 35) and B1
    # (bank 34); the CSV's natural order puts B1 last.
    assert tile_to_bank['HPIO_RIGHT_X32Y2'] == '34'


# ---------------------------------------------------------------------------
# 5. Grouping helpers


def test_part_devices_and_groups(tmp_path):
    meta = tmp_path / 'meta'
    meta.mkdir()
    (meta / 'parts.txt').write_text(PARTS_TXT)
    # part_devices keeps the GIVEN order (the exporter re-sorts into
    # parts.txt order; missing parts get ("-","-") and group together
    # rather than crash).
    items = pkg.part_devices(['xcku3p-ffva676-3-i', PART,
                              'nosuchpart'], str(meta))
    assert items == [('xcku3p-ffva676-3-i', 'xcku3p', 'FFVA676'),
                     (PART, 'xcku3p', 'FFVA676'),
                     ('nosuchpart', '-', '-')]
    groups = pkg.group_by_device_package(items)
    assert groups == [('xcku3p', 'FFVA676',
                       ['xcku3p-ffva676-3-i', PART]),
                      ('-', '-', ['nosuchpart'])]
    # The canonical part per group: the first in the given (here:
    # parts.txt) order.
    canon = pkg.canonical_parts([PART, 'xcku3p-ffva676-3-i',
                                 'xcku5p-ffva676-1-i'], str(meta))
    assert canon == [PART, 'xcku5p-ffva676-1-i']


def test_unmapped_groups_and_classes(dump):
    r = pkg.parse(dump())
    assert pkg.unmapped_groups(r) == [('GTYTXN0', 'GT', ['D3'])]
    assert pkg.pin_class('GTYTXN0_112') == 'GT'
    assert pkg.pin_class('PS_MIO57_502') == 'PS'
    assert pkg.pin_class('IO_L1P_T0_35') == 'other'
    assert pkg.looks_gt('GTYE4_CHANNEL_X0Y1')
    assert pkg.looks_gt('BITSLICE_CONTROL_X0Y1')
    assert pkg.looks_gt('MGTREFCLK0N')
    assert not pkg.looks_gt('HPIO_RIGHT_X32Y1')
    assert pkg.site_prefix('IOB_X2Y120') == 'IOB'
    assert pkg.site_prefix('PS8_X0Y0') == 'PS8'
    assert pkg.site_prefix('SYSMONE4_X0Y0') == 'SYSMONE4'


# ---------------------------------------------------------------------------
# 6. The exporter CLI


def _tree(tmp_path, dumps=None, tiles=True, conn=None,
          tiles_tsv=TILES_TSV):
    build = tmp_path / 'build'
    meta = build / 'meta'
    (meta / 'packagepins').mkdir(parents=True)
    (meta / 'tiles').mkdir()
    (meta / 'parts.txt').write_text(PARTS_TXT)
    (meta / 'die_groups.json').write_text(json.dumps(DIE_GROUPS))
    if tiles:
        (meta / 'tiles' / 'xcku3p.tsv').write_text(tiles_tsv)
    if conn is not None:
        (meta / 'connectivity').mkdir()
        (meta / 'connectivity' / 'xcku3p.txt').write_text(conn)
    for name, text in (dumps or {}).items():
        (meta / 'packagepins' / name).write_text(text)
    return build


def _run(monkeypatch, build, args_extra):
    monkeypatch.setattr(exp, 'BUILD', str(build))
    monkeypatch.setattr(dieslib, 'META', str(build / 'meta'))
    outdir = str(build / 'db' / 'TestArch' / 'packagepins')
    report = str(build / 'logs' / 'packagepins_TestArch.md')
    sys.argv = (['export_packagepins.py', '--arch', 'TestArch',
                 '--out', outdir, '--report', report]
                + list(args_extra))
    exp.main()
    return outdir, report


def test_export_cli_dies(monkeypatch, tmp_path):
    # --dies expands to the canonical part of every (device, package)
    # group of the die; each group's CSV goes to every part of the
    # group (the speed-grade invariance, Q9).
    build = _tree(tmp_path, dumps={
        PART + '.txt': DUMP,
        'xcku5p-ffva676-1-i.txt': DUMP.replace(PART,
                                               'xcku5p-ffva676-1-i')
                                        .replace('\txcku3p\t',
                                                 '\txcku5p\t')})
    outdir, report = _run(monkeypatch, build, ['--dies', 'xcku3p'])
    names = sorted(f for f in os.listdir(outdir) if f.endswith('.csv'))
    assert names == ['xcku3p-ffva676-1-i.csv', 'xcku3p-ffva676-3-i.csv',
                     'xcku5p-ffva676-1-i.csv']
    # The two speed grades of one package: byte-identical CSVs.
    a = open(os.path.join(outdir, PART + '.csv')).read()
    b = open(os.path.join(
        outdir, 'xcku3p-ffva676-3-i.csv')).read()
    assert a == b == CSV_EXPECTED
    rep = open(report).read()
    assert '## Group xcku3p / FFVA676' in rep
    assert '## Group xcku5p / FFVA676' in rep
    assert 'Census: total 7, mapped 6, unmapped 1' in rep
    # The unmapped-pin evidence table (the G4-1 GT probe shape).
    assert 'GT GTYTXN0: 1 pin' in rep
    # The (site, tile) join against the tiles TSV (G4-2).
    assert '(site, tile) join: 6 of 6 mapped rows checked' in rep
    assert 'Files written: 3 of 3' in rep


def test_export_cli_parts(monkeypatch, tmp_path):
    # --parts: the explicit escape hatch; the group still expands to
    # its full parts.txt membership.
    build = _tree(tmp_path, dumps={PART + '.txt': DUMP})
    outdir, report = _run(monkeypatch, build,
                          ['--parts', PART])
    names = sorted(f for f in os.listdir(outdir) if f.endswith('.csv'))
    assert names == ['xcku3p-ffva676-1-i.csv', 'xcku3p-ffva676-3-i.csv']
    rep = open(report).read()
    assert 'xcku5p' not in rep.split('## Summary')[0]


def test_export_group_agreement(monkeypatch, tmp_path):
    # Two dumped parts of one group: field-level diffs reported, the
    # canonical (first) kept.
    other = DUMP.replace(_t('pkgpin', 'B1', 'IOB_X1Y4',
                            'HPIO_RIGHT_X32Y2', '34',
                            'IO_L4P_T0_34'),
                         _t('pkgpin', 'B1', 'IOB_X1Y4',
                            'HPIO_RIGHT_X32Y2', '35',
                            'IO_L4P_T0_34'))
    other = other.replace(PART, 'xcku3p-ffva676-3-i')
    build = _tree(tmp_path, dumps={PART + '.txt': DUMP,
                                   'xcku3p-ffva676-3-i.txt': other})
    outdir, report = _run(monkeypatch, build,
                          ['--parts', PART + ',xcku3p-ffva676-3-i'])
    rep = open(report).read()
    assert '1 disagreement(s)' in rep
    assert 'bank \'34\' != \'35\'' in rep
    # The canonical dump's value is what got exported.
    assert 'B1,34,' in open(os.path.join(outdir, PART + '.csv')).read()


def test_export_group_agreement_identity_missing(monkeypatch,
                                                 tmp_path):
    # Review finding 2: a secondary dump without the part identity
    # record -- parse tolerates the state by design, so the exporter
    # must degrade the agreement comparison to a reported note
    # instead of crashing on the None identity, and the secondary
    # dump's parse problems must reach the report.  The canonical CSV
    # still exports.
    lines = [l for l in DUMP.splitlines()
             if not l.startswith('part\t')]
    other = '\n'.join(lines) + '\n'
    other = other.replace(_t('pkgcensus', PART, 7, 6, 1),
                          _t('pkgcensus', 'xcku3p-ffva676-3-i',
                             7, 6, 1))
    build = _tree(tmp_path, dumps={PART + '.txt': DUMP,
                                   'xcku3p-ffva676-3-i.txt': other})
    outdir, report = _run(monkeypatch, build,
                          ['--parts', PART + ',xcku3p-ffva676-3-i'])
    rep = open(report).read()
    assert 'no part identity record' in rep
    assert 'agreement comparison skipped' in rep
    # The secondary dump's parse problems are surfaced with the
    # group's (prefixed by the part).
    assert 'xcku3p-ffva676-3-i:' in rep
    assert os.path.exists(os.path.join(outdir, PART + '.csv'))


def test_export_cache(monkeypatch, tmp_path):
    build = _tree(tmp_path, dumps={PART + '.txt': DUMP})
    outdir, report = _run(monkeypatch, build, ['--parts', PART])
    assert 'Files written: 2 of 2' in open(report).read()
    _run(monkeypatch, build, ['--parts', PART])
    assert 'Files written: 0 of 2 (cached: 2)' in open(report).read()
    d = json.load(open(os.path.join(outdir, '.digests')))
    assert PART + '.csv' in d['files']


def test_export_missing_dump(monkeypatch, tmp_path):
    build = _tree(tmp_path)
    monkeypatch.setattr(exp, 'BUILD', str(build))
    monkeypatch.setattr(dieslib, 'META', str(build / 'meta'))
    sys.argv = ['export_packagepins.py', '--arch', 'A', '--dies',
                'nodie', '--out', str(tmp_path / 'o'),
                '--raw-dir', str(build / 'meta' / 'packagepins')]
    with pytest.raises(SystemExit, match='no die nodie'):
        exp.main()
    sys.argv = ['export_packagepins.py', '--arch', 'A', '--parts',
                'nopart', '--out', str(tmp_path / 'o'),
                '--raw-dir', str(build / 'meta' / 'packagepins')]
    with pytest.raises(SystemExit, match='no package-pin dump'):
        exp.main()
    # Neither --dies nor --parts.
    sys.argv = ['export_packagepins.py', '--arch', 'A',
                '--out', str(tmp_path / 'o')]
    with pytest.raises(SystemExit, match='need --dies'):
        exp.main()


def test_export_hook_containment(monkeypatch, tmp_path):
    # The Stage 2 pkgpin hook records must appear in the export with
    # the same site (a hook row missing = extraction bug).
    build = _tree(tmp_path, dumps={PART + '.txt': DUMP}, conn=CONN_TXT)
    _outdir, report = _run(monkeypatch, build, ['--parts', PART])
    rep = open(report).read()
    assert 'containment: all 2 hook record(s)' in rep
    # A hook record for an unmapped pin is a containment failure.
    bad = CONN_TXT + _t('pkgpin', 'IOB_X1Y3', 'D3') + '\n'
    build = _tree(tmp_path / 'b2', dumps={PART + '.txt': DUMP},
                  conn=bad)
    _outdir, report = _run(monkeypatch, build, ['--parts', PART])
    rep = open(report).read()
    assert '1 of 3 hook record(s) missing' in rep
    # A connectivity dump run without --package-pins carries no hook
    # records: the wording covers both true cases (the dump does not
    # record whether the flag was passed) instead of the vacuous
    # "all 0 record(s) appear ...".
    nohooks = '\n'.join(l for l in CONN_TXT.splitlines()
                        if not l.startswith('pkgpin\t')) + '\n'
    build = _tree(tmp_path / 'b3', dumps={PART + '.txt': DUMP},
                  conn=nohooks)
    _outdir, report = _run(monkeypatch, build, ['--parts', PART])
    rep = open(report).read()
    assert 'carries no pkgpin hook records' in rep
    assert 'without --package-pins' in rep
    assert 'all 0' not in rep


def test_export_join_mismatch(monkeypatch, tmp_path):
    # A tiles TSV that displaces a site: the join fails loudly.
    tsv = TILES_TSV.replace('IOB_X1Y1:HPIOB_M,IOB_X1Y2:HPIOB_M 10 10',
                            'IOB_X1Y2:HPIOB_M 10 10').replace(
        'IOB_X1Y3:HPIOB_M,IOB_X1Y4:HPIOB_M 12 10',
        'IOB_X1Y1:HPIOB_M,IOB_X1Y3:HPIOB_M,IOB_X1Y4:HPIOB_M 12 10')
    build = _tree(tmp_path, dumps={PART + '.txt': DUMP}, tiles_tsv=tsv)
    _outdir, report = _run(monkeypatch, build, ['--parts', PART])
    rep = open(report).read()
    assert '1 unmatched' in rep
    assert 'is in tile' in rep and 'per the flow dumps' in rep


def test_export_no_join_no_registry(monkeypatch, tmp_path):
    # No tiles TSV: the join skips with a report note instead of
    # failing; no die registry either: the part-level note replaces
    # it.
    build = _tree(tmp_path, dumps={PART + '.txt': DUMP}, tiles=False)
    _outdir, report = _run(monkeypatch, build, ['--parts', PART])
    rep = open(report).read()
    assert 'the (site, tile) join (G4-2) was skipped' in rep
    (build / 'meta' / 'die_groups.json').unlink()
    _outdir, report = _run(monkeypatch, build, ['--parts', PART])
    rep = open(report).read()
    assert 'No die registry entry for the part' in rep


def test_export_parse_problems_banner(monkeypatch, tmp_path):
    # N-7 at the CLI level: a malformed dump line reaches the report.
    text = DUMP + 'pkgpin\tTRUNC\tIOB_X1Y1\tT\t35\n'
    build = _tree(tmp_path, dumps={PART + '.txt': text})
    _outdir, report = _run(monkeypatch, build, ['--parts', PART])
    rep = open(report).read()
    assert 'malformed dump line' in rep
    assert 'pkgpin record with 5 fields' in rep


# ---------------------------------------------------------------------------
# 7. xcheck --package-pins (G4-5 tooling, synthetic trees)


def _write_pp(d, name, lines):
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, name), 'w') as f:
        f.write('\n'.join(lines) + '\n')


def test_xcheck_package_pins(tmp_path):
    pxdb = tmp_path / 'pxdb'
    ours = tmp_path / 'ours'
    # A 7-series part: GT rows via IPAD/OPAD on BOTH sides, a monitor
    # pin, and a field diff.
    _write_pp(str(pxdb / 'artix7' / 'xc7a50tcpg236-1'),
              'package_pins.csv', [
                  'pin,bank,site,tile,pin_function',
                  'A2,216,OPAD_X0Y2,GTP_CHANNEL_1_X97Y121,'
                  'MGTPTXN1_216',
                  'A12,0,IPAD_X0Y0,MONITOR_BOT_X46Y79,VP_0',
                  'A14,16,IOB_X0Y138,LIOB33_X0Y137,IO_L6P_T0_16',
              ])
    _write_pp(str(ours), 'xc7a50tcpg236-1.csv', [
        'pin,bank,site,tile,pin_function',
        'A2,216,OPAD_X0Y2,GTP_CHANNEL_1_X97Y121,MGTPTXN1_216',
        'A12,0,IPAD_X0Y0,MONITOR_BOT_X46Y79,VP_0',
        # A field diff (Vivado-version drift shape).
        'A14,16,IOB_X0Y138,LIOB33_X0Y137,IO_L6P_T1_16',
        # An extra non-GT pin only in ours.
        'A15,16,IOB_X0Y137,LIOB33_X0Y137,IO_L6N_T0_VREF_16',
    ])
    devices = [('artix7', 'xc7a50tcpg236-1', None, None)]
    out = xc.report_package_pins(str(ours), str(pxdb))
    text = '\n'.join(out)
    assert '## Package pins' in text
    assert '### artix7' in text
    assert '| xc7a50tcpg236-1 | 2 | 0 | 0 | 1 | 1 |' in text
    assert 'IO_L6P_T0_16' in text and 'IO_L6P_T1_16' in text
    assert 'pins only in ours: `A15`' in text


def test_xcheck_package_pins_usplus(tmp_path, monkeypatch):
    # The old prjuray-db US+ quirks as fixtures: the empty-bank
    # SYSMONE4 row (ours: "-") and the silently dropped GT rows.
    monkeypatch.setattr(xc, 'ARCH', 'UltraScalePlus')
    pxdb = tmp_path / 'pxdb'
    ours = tmp_path / 'ours'
    _write_pp(str(pxdb / 'zynqusp' / 'xczu3eg-sfvc784-1-e'),
              'package_pins.csv', [
                  'pin,bank,site,tile,pin_function',
                  'A1,66,IOB_X2Y120,HPIO_RIGHT_X32Y120,'
                  'IO_L8N_T1L_N3_AD5N_66',
                  'R13,,SYSMONE4_X0Y0,AMS_X24Y150,VP',
              ])
    _write_pp(str(ours), 'xczu3eg-sfvc784-1-e.csv', [
        'pin,bank,site,tile,pin_function',
        'A1,66,IOB_X2Y120,HPIO_RIGHT_X32Y120,'
        'IO_L8N_T1L_N3_AD5N_66',
        'R13,-,SYSMONE4_X0Y0,AMS_X24Y150,VP',
        # A GT pin our Vivado maps and the old DB dropped.
        'D3,112,GTYE4_CHANNEL_X0Y1,GTYE4_CHANNEL_X0Y1,GTYTXN0_112',
    ])
    out = xc.report_package_pins(str(ours), str(pxdb))
    text = '\n'.join(out)
    assert '### zynqusp' in text
    # A1 matches; R13 differs only in the bank normalization ("" vs
    # "-") -> ok; D3 is a GT-class pin only in ours.
    assert '| xczu3eg-sfvc784-1-e | 2 | 0 | 1 | 0 | 0 |' in text
    assert 'Empty-bank normalizations: 1' in text
    assert 'GT-class pins only in ours' in text
    assert 'GTYE4_CHANNEL_X0Y1' in text


def test_xcheck_package_pins_empty(tmp_path):
    out = xc.report_package_pins(str(tmp_path / 'nope'),
                                 str(tmp_path))
    assert any('No *.csv' in line for line in out)


def test_xcheck_default_output_unchanged(tmp_path, monkeypatch):
    # main() without --package-pins produces the same bytes as before
    # the extension, deterministic across runs (the established
    # --connectivity / --site-types pattern).
    build = tmp_path / 'build'
    pxdb = tmp_path / 'pxdb'
    os.makedirs(str(pxdb / 'artix7' / 'xa7s15'))
    with open(str(pxdb / 'artix7' / 'xa7s15' / 'tilegrid.json'), 'w') \
            as f:
        json.dump({}, f)
    os.makedirs(str(build / 'meta'))
    with open(str(build / 'meta' / 'die_groups.json'), 'w') as f:
        json.dump([{'arch': 'artix7',
                    'devices': [{'device': 'xa7s15',
                                 'part': 'xa7s15-cpg236-1'}]}], f)
    (build / 'meta' / 'parts.txt').write_text(
        'xa7s15-cpg236-1 15 7 7 xa7s15\n')
    out = tmp_path / 'xcheck.md'
    base = ['xcheck_prjxray.py', '--prjxray-db', str(pxdb),
            '--out', str(out), '--build', str(build),
            '--tilegrid-only']
    monkeypatch.setenv('URAY_BUILD', str(build))
    monkeypatch.delitem(sys.modules, 'dies', raising=False)
    try:
        sys.argv = base
        xc.main()
        first = out.read_bytes()
        assert b'## Package pins' not in first
        sys.argv = base
        xc.main()
        assert out.read_bytes() == first
        # With the flag but no export directory: the stderr note
        # path, no crash, no section.
        sys.argv = base + ['--package-pins', str(tmp_path / 'none')]
        xc.main()
        assert b'## Package pins' not in out.read_bytes()
    finally:
        sys.modules.pop('dies', None)


# ---------------------------------------------------------------------------
# 7b. Part-name mapping (the G4-5 counterpart layer): the reference DB
# names the same silicon with the vendor part numbers (xc7s15cpga196-1)
# where our build tree carries the Vivado-canonical automotive ones
# (xa7s15cpga196-1I) -- SCHEMA_DECISION.md.  The mapping is
# registry-driven: the device comes from the die registry, the package
# must match exactly, the speed-grade digits key, the temp letter ranks
# (exact, then the reference's grade-less base name, then any).


def test_swap_family_prefix():
    assert xc.swap_family_prefix('xa7s15') == 'xc7s15'
    assert xc.swap_family_prefix('xc7s15') == 'xa7s15'
    assert xc.swap_family_prefix('xcku3p') == 'xaku3p'
    assert xc.swap_family_prefix('xazu1eg') == 'xczu1eg'
    # A device carrying neither prefix: no swap is ever guessed.
    assert xc.swap_family_prefix('xqvm720') is None


def test_parse_part_tail():
    # The two layouts of the checkouts: the Series7 concatenation and
    # the dashed US+ / old-prjuray-db form (the package vocabulary of
    # parts.txt: [a-z]{3,4}[0-9]{3,4}).
    assert xc.parse_part_tail('cpga196-1I') == ('cpga196', '1', 'I')
    assert xc.parse_part_tail('cpga196-1IL') == ('cpga196', '1', 'IL')
    assert xc.parse_part_tail('cpga196-2') == ('cpga196', '2', '')
    assert xc.parse_part_tail('-sfvc784-1-e') == ('sfvc784', '1', 'e')
    assert xc.parse_part_tail('-ffva676-1L-i') == ('ffva676', '1',
                                                   'Li')
    # Not a part tail: no package at the boundary, junk groups.
    assert xc.parse_part_tail('5cpga196') is None
    assert xc.parse_part_tail('cpga196-1-2-3') is None


# (our part, registry (device, arch), reference dirs, expected
# counterpart) -- the G2 blocker pair plus one family per Series7
# family and both US+ layouts (synthetic xa-side names where our
# registry has none yet).
MAP_PAIRS = [
    # spartan7 -- the G2 blocker: -1I has no exact temp match in the
    # reference's {-1, -1IL, -1Q, -2}, so the grade-less base -1 wins.
    ('xa7s15cpga196-1I', ('xa7s15', 'Series7'),
     {'xc7s15cpga196-1': 1, 'xc7s15cpga196-1IL': 1,
      'xc7s15cpga196-1Q': 1, 'xc7s15cpga196-2': 1},
     'xc7s15cpga196-1'),
    # An exact temp match beats the base name.
    ('xa7s15cpga196-1Q', ('xa7s15', 'Series7'),
     {'xc7s15cpga196-1': 1, 'xc7s15cpga196-1Q': 1},
     'xc7s15cpga196-1Q'),
    ('xa7s15csga225-2I', ('xa7s15', 'Series7'),
     {'xc7s15csga225-1': 1, 'xc7s15csga225-2': 1},
     'xc7s15csga225-2'),
    # artix7 / kintex7 / zynq7 / virtex7: the same rule over the other
    # four family dirs.
    ('xa7a50tcpg236-2I', ('xa7a50t', 'Series7'),
     {'xc7a50tcpg236-2': 1, 'xc7a50tcpg236-2L': 1,
      'xc7a50tcpg236-3': 1}, 'xc7a50tcpg236-2'),
    ('xa7k160tfbg484-3', ('xa7k160t', 'Series7'),
     {'xc7k160tfbg484-3': 1, 'xc7k160tfbg484-2L': 1},
     'xc7k160tfbg484-3'),
    ('xa7z020clg400-1I', ('xa7z020', 'Series7'),
     {'xc7z020clg400-1': 1, 'xc7z020clg400-3': 1},
     'xc7z020clg400-1'),
    ('xa7vx485tffg1761-2I', ('xa7vx485t', 'Series7'),
     {'xc7vx485tffg1761-2': 1}, 'xc7vx485tffg1761-2'),
    # kintexuplus (the dashed US+ layout): the grade qualifier L of
    # ours ranks under the reference's plain grade digit 1.
    ('xcku3p-ffva676-1L-i', ('xcku3p', 'UltraScalePlus'),
     {'xcku3p-ffva676-1-i': 1, 'xcku3p-ffva676-2-e': 1},
     'xcku3p-ffva676-1-i'),
    # zynquplus: the xa->xc swap against the old prjuray-db part dirs;
    # the different device (zu3eg) never matches.
    ('xazu1eg-sbva484-1-i', ('xazu1eg', 'UltraScalePlus'),
     {'xczu1eg-sbva484-1-e': 1, 'xczu3eg-sfvc784-1-e': 1},
     'xczu1eg-sbva484-1-e'),
]


def test_map_our_part_pairs(monkeypatch):
    for part, owner, pxparts, expect in MAP_PAIRS:
        monkeypatch.setattr(xc, 'ARCH', owner[1])
        ref, note = xc.map_our_part(part, pxparts, owner)
        assert ref == expect, (part, ref, expect)
        if expect is not None:
            assert part in note and ref in note


def test_map_our_part_negative(monkeypatch):
    monkeypatch.setattr(xc, 'ARCH', 'Series7')
    px = {'xc7s15cpga196-1': 1, 'xc7s15csga225-1': 1}
    owner = ('xa7s15', 'Series7')
    # A different package never matches (the conservatism requirement).
    assert xc.map_our_part('xa7s15cpga196-1I', {'xc7s15csga225-1': 1},
                           owner)[0] is None
    # A different device never matches (xc7s25 is not a candidate).
    assert xc.map_our_part('xa7s15cpga196-1I', {'xc7s25cpga196-1': 1},
                           owner)[0] is None
    # A different speed grade does not match (the digits key).
    assert xc.map_our_part('xa7s15cpga196-3I', px, owner)[0] is None
    # No registry owner: no mapping (exact-name matching only).
    assert xc.map_our_part('xa7s15cpga196-1I', px, None)[0] is None
    # A device of another arch does not map in this run.
    assert xc.map_our_part('xa7s15cpga196-1I', px,
                           ('xa7s15', 'UltraScalePlus'))[0] is None
    # A part name the registry device does not prefix.
    assert xc.map_our_part('xa7s99cpga196-1I', px, owner)[0] is None


def test_xcheck_package_pins_mapped(tmp_path, monkeypatch):
    # The G2 blocker end to end: our xa7s15 CSV against the reference's
    # xc7s15 part dir, driven by the registry owners.
    monkeypatch.setattr(xc, 'ARCH', 'Series7')
    pxdb = tmp_path / 'pxdb'
    ours = tmp_path / 'ours'
    rows = ['pin,bank,site,tile,pin_function',
            'A10,14,IOB_X0Y43,LIOB33_X0Y43,'
            'IO_L3N_T0_DQS_EMCCLK_14']
    _write_pp(str(pxdb / 'spartan7' / 'xc7s15cpga196-1'),
              'package_pins.csv', rows)
    _write_pp(str(ours), 'xa7s15cpga196-1I.csv', rows)
    owners = {'xa7s15cpga196-1I': ('xa7s15', 'Series7')}
    out = xc.report_package_pins(str(ours), str(pxdb), owners)
    text = '\n'.join(out)
    assert '| xa7s15cpga196-1I | 1 | 0 | 0 | 0 | 0 |' in text
    assert 'Counterpart mapping' in text
    assert 'xa7s15cpga196-1I -> xc7s15cpga196-1' in text
    assert 'device xa7s15 -> xc7s15' in text
    # The mapped part is no longer "without a counterpart".
    assert 'without a counterpart' not in text
    # Without the owners the mapping is off: the pre-mapping behaviour.
    out = xc.report_package_pins(str(ours), str(pxdb))
    assert 'without a counterpart' in '\n'.join(out)


def test_xcheck_package_pins_exact_wins(tmp_path, monkeypatch):
    # An exact part-directory name beats any mapped candidate.
    monkeypatch.setattr(xc, 'ARCH', 'Series7')
    pxdb = tmp_path / 'pxdb'
    ours = tmp_path / 'ours'
    _write_pp(str(pxdb / 'spartan7' / 'xc7s15cpga196-1'),
              'package_pins.csv', [
                  'pin,bank,site,tile,pin_function',
                  'A10,99,IOB_X0Y43,LIOB33_X0Y43,OTHER_14'])
    _write_pp(str(pxdb / 'spartan7' / 'xc7s15cpga196-1Q'),
              'package_pins.csv', [
                  'pin,bank,site,tile,pin_function',
                  'A10,14,IOB_X0Y43,LIOB33_X0Y43,'
                  'IO_L3N_T0_DQS_EMCCLK_14'])
    _write_pp(str(ours), 'xc7s15cpga196-1Q.csv', [
        'pin,bank,site,tile,pin_function',
        'A10,14,IOB_X0Y43,LIOB33_X0Y43,'
        'IO_L3N_T0_DQS_EMCCLK_14'])
    out = xc.report_package_pins(str(ours), str(pxdb),
                                 {'xc7s15cpga196-1Q':
                                  ('xc7s15', 'Series7')})
    text = '\n'.join(out)
    # Compared against the -1Q dir (ok), not the -1 dir (field diff).
    assert '| xc7s15cpga196-1Q | 1 | 0 | 0 | 0 | 0 |' in text
    assert 'Counterpart mapping' not in text


# ---------------------------------------------------------------------------
# 8. Real-data tests, skip-if-absent


def test_real_old_db_zynqusp():
    """The old prjuray-db US+ files: the Stage 4 precedent, verified
    against the flow's own reader / ordering / classification."""
    if not os.path.isdir(OLD_DB):
        pytest.skip('old prjuray-db zynqusp checkout absent')
    for part in ('xczu3eg-sfvc784-1-e', 'xczu3eg-sbva484-1-e'):
        path = os.path.join(OLD_DB, part, 'package_pins.csv')
        lines = open(path).read().splitlines()
        assert lines[0] == pkg.CSV_HEADER
        rows = [l.split(',') for l in lines[1:] if l]
        assert all(len(r) == 5 for r in rows)
        pins = [r[0] for r in rows]
        # The natural-order convention (the spec-verified ordering).
        assert pins == sorted(pins, key=pkg.pin_sort_key)
        # US+ specifics: PS rows included ...
        ps = [r for r in rows if r[2].startswith('PS8')]
        assert ps
        # ... SYSMONE4 rows with the EMPTY bank ...
        sysmone = [r for r in rows
                   if r[2].startswith('SYSMONE4')]
        assert sysmone and all(r[1] == '' for r in sysmone)
        # ... and no FABRIC-GT rows (the get_sites-empty skip; the
        # PS-MGT pins are processing-system pins, site PS8).
        assert not [r for r in rows
                    if r[2].startswith(('GTH', 'GTY', 'GTHE',
                                        'BITSLICE'))
                    or r[3].startswith(('GTH', 'GTY', 'GTHE',
                                        'BITSLICE'))]
        # Every site name parses under the flow's site pattern (real
        # US+ site names guard the regex: IOB / PS8 / SYSMONE4).
        for r in rows:
            assert pkg._SITE_XY.match(r[2]), r
        # The xcheck reader takes them as-is.
        assert len(pkg.read_csv(path)) == len(rows)


def test_real_openxc7_series7():
    """A prjxray-db Series7 file: the 7-series GT rows come via
    IPAD/OPAD sites (the old US+ DB has none -- the G4-1 probe
    question), and the reader / ordering hold."""
    path = os.path.join(OPENXC7_DB, 'artix7', 'xc7a50tcpg236-1',
                        'package_pins.csv')
    if not os.path.exists(path):
        pytest.skip('prjxray-db-openxc7 checkout absent')
    rows = pkg.read_csv(path)
    assert len(rows) == 120
    assert rows['A2'] == ('216', 'OPAD_X0Y2', 'GTP_CHANNEL_1_X97Y121',
                          'MGTPTXN1_216')
    assert pkg.looks_gt(rows['A2'][3])
    lines = open(path).read().splitlines()
    pins = [l.split(',')[0] for l in lines[1:] if l]
    assert pins == sorted(pins, key=pkg.pin_sort_key)


def test_real_published_db_pre_publish_state():
    """The published US+ database checkout (read-only): the Stage 4
    publish target.  Skip-if-absent.  While it holds no
    package_pins.csv, the root README's "Not done yet" bullet on
    package pins stays true -- the bullet names the *databases*, so it
    flips at publish time, not at code merge (generic/README.md,
    Package pins)."""
    if not os.path.isdir(PUB_DB):
        pytest.skip('published prjuray-db-ultrascaleplus absent')
    found = []
    for root, _dirs, files in os.walk(PUB_DB):
        found += [os.path.join(root, f) for f in files
                  if f == 'package_pins.csv']
    assert not found, (
        'package_pins.csv is published -- flip the root README '
        '"Not done yet" bullet now: ' + ', '.join(found[:4]))
    # The die directory the export_db.sh staging targets exists with
    # its tile grid (the xcku3p die of the KU3P/KU5P group).
    assert os.path.exists(os.path.join(PUB_DB, 'xcku3p',
                                       'tilegrid.json'))