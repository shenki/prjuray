#!/usr/bin/env python3
# Copyright 2020-2026 F4PGA Authors
# SPDX-License-Identifier: Apache-2.0
"""The dump_connectivity.tcl <-> connectivity.parse() contract test.

Runs the real TCL under tclsh with stubbed Vivado commands (a fake
device: two CLEM instances and one INT tile, a cross-tile node at delta
(10, 0), a same-tile node, site-pin -> node resolution, a missing pip
end) and feeds its raw output through connectivity.parse /
reduce_types / nodes_to_tileconn.  This is the regression test for the
TCL-side format: the delimiter (tabs), dict lappend for the per-type
tile lists, the by-reference node dedup dict and the regexp type filter
all failed silently or crashed once each before this harness existed.

Skipped when tclsh is not installed (it is not a Vivado requirement;
the Python-side tests cover the parser alone).
"""
import os
import shutil
import subprocess

import pytest

import connectivity as conn

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TCL = os.path.join(REPO, 'generic', 'tcl', 'dump_connectivity.tcl')

# The stub harness: minimal Vivado command stubs with the call shapes
# dump_connectivity.tcl uses (get_property over a collection or one
# object, get_wires -of_objects / -uphill / -downhill, get_nodes ...),
# then the real script is sourced with argv set to its tclargs.
STUB = r'''
proc create_project args {}
proc link_design args {}
proc set_param args {}

set ::DB(tiles) {CLEM_X0Y0 CLEM_X10Y0 INT_X0Y0}

# Properties keyed "PROP(<prop>,<object>)"; objects are the names the TCL
# iterates collections into (tiles, TILE/WIRE, TILE/PIP, sites, SITE/PIN).
set P(TYPE,CLEM_X0Y0) CLEM
set P(TYPE,CLEM_X10Y0) CLEM
set P(TYPE,INT_X0Y0) INT
foreach t {CLEM_X0Y0 CLEM_X10Y0 INT_X0Y0} {
    set P(GRID_POINT_X,$t) [expr {$t eq "CLEM_X10Y0" ? 20 : 10}]
    set P(GRID_POINT_Y,$t) [expr {$t eq "INT_X0Y0" ? 99 : 100}]
    set P(INT_TILE_X,$t) 10
    set P(INT_TILE_Y,$t) [expr {$t eq "INT_X0Y0" ? 99 : 100}]
}
foreach w {CLEM_X0Y0/A1 CLEM_X0Y0/AX CLEM_X0Y0/AFF CLEM_X0Y0/BYPTHRU
           CLEM_X10Y0/A1 CLEM_X10Y0/AX CLEM_X10Y0/AFF CLEM_X10Y0/BYPTHRU
           INT_X0Y0/H0 INT_X0Y0/H1} {
    set P(SPEED_INDEX,$w) 12
    set P(NUM_UPHILL_PIPS,$w) 1
    set P(NUM_DOWNHILL_PIPS,$w) 2
}
foreach p {CLEM_X0Y0/CLEM.A1->>AFF CLEM_X0Y0/CLEM.A1<<->>AX
           CLEM_X10Y0/CLEM.A1->>AFF CLEM_X10Y0/CLEM.A1<<->>AX
           INT_X0Y0/INT.H0->>H1} {
    set P(IS_DIRECTIONAL,$p) 1
    set P(IS_PSEUDO,$p) 0
    set P(CAN_INVERT,$p) 0
    set P(IS_FIXED_INVERSION,$p) 0
    set P(IS_BUFFERED_2_1,$p) 1
    set P(SPEED_INDEX,$p) 7
}
# The bidirectional pip is flagged bidirectional in both instances.
foreach p {CLEM_X0Y0/CLEM.A1<<->>AX CLEM_X10Y0/CLEM.A1<<->>AX} {
    set P(IS_DIRECTIONAL,$p) 0
}
# N4 (the Q1 property-availability path): IS_BUFFERED_2_0 is missing on
# this one pip -- the TCL's per-object fallback must emit "-" for it.
foreach p {CLEM_X0Y0/CLEM.A1->>AFF CLEM_X0Y0/CLEM.A1<<->>AX
           CLEM_X10Y0/CLEM.A1<<->>AX INT_X0Y0/INT.H0->>H1} {
    set P(IS_BUFFERED_2_0,$p) 0
}
set P(SITE_TYPE,SLICE_X2Y1) SLICEL
set P(ALTERNATE_SITE_TYPES,SLICE_X2Y1) {}
set P(SITE_TYPE,SLICE_X3Y1) SLICEM
set P(ALTERNATE_SITE_TYPES,SLICE_X3Y1) SLICEL
set P(SITE_TYPE,SLICE_X42Y1) SLICEL
set P(ALTERNATE_SITE_TYPES,SLICE_X42Y1) {}
set P(SITE_TYPE,SLICE_X43Y1) SLICEM
set P(ALTERNATE_SITE_TYPES,SLICE_X43Y1) SLICEL
foreach sp {SLICE_X2Y1/A SLICE_X2Y1/O SLICE_X3Y1/A
            SLICE_X42Y1/A SLICE_X42Y1/O SLICE_X43Y1/A} {
    set pin [lindex [split $sp /] 1]
    set P(NAME,$sp) $pin
    set P(DIRECTION,$sp) [expr {$pin eq "O" ? "OUT" : "IN"}]
}
set P(NAME,SLICE_X2Y1/SP1) SLICE_X2Y1/FDRE:D
set P(FROM_PIN,SLICE_X2Y1/SP1) D
set P(TO_PIN,SLICE_X2Y1/SP1) A

proc get_property {prop objs} {
    set res [list]
    foreach o $objs {
        if {![info exists ::P($prop,$o)]} {
            error "no property $prop on $o"
        }
        lappend res $::P($prop,$o)
    }
    return $res
}

proc get_tiles args { return $::DB(tiles) }

proc get_wires args {
    set i [lsearch $args -of_objects]
    set obj ""
    if {$i >= 0} { set obj [lindex $args [expr {$i + 1}]] }
    if {[lsearch $args -uphill] >= 0} {
        if {[info exists ::DB(up,$obj)]} { return $::DB(up,$obj) }
        return {}
    }
    if {[lsearch $args -downhill] >= 0} {
        if {[info exists ::DB(down,$obj)]} { return $::DB(down,$obj) }
        return {}
    }
    if {[info exists ::DB(nwires,$obj)]} { return $::DB(nwires,$obj) }
    if {[info exists ::DB(twires,$obj)]} { return $::DB(twires,$obj) }
    return {}
}

proc get_pips args {
    set i [lsearch $args -of_objects]
    return $::DB(pips,[lindex $args [expr {$i + 1}]])
}

proc get_sites args {
    set i [lsearch $args -of_objects]
    return $::DB(sites,[lindex $args [expr {$i + 1}]])
}

proc get_site_pins args {
    set i [lsearch $args -of_objects]
    return $::DB(spins,[lindex $args [expr {$i + 1}]])
}

proc get_site_pips args {
    set i [lsearch $args -of_objects]
    set obj [lindex $args [expr {$i + 1}]]
    set key sipips,$obj
    if {[info exists ::DB($key)]} { return $::DB($key) }
    return {}
}

proc get_package_pins args {
    set i [lsearch $args -of_objects]
    set obj [lindex $args [expr {$i + 1}]]
    set key pkg,$obj
    if {[info exists ::DB($key)]} { return $::DB($key) }
    return {}
}

proc get_nodes args {
    set i [lsearch $args -of_objects]
    set obj [lindex $args [expr {$i + 1}]]
    if {[info exists ::DB(nodeof,$obj)]} { return $::DB(nodeof,$obj) }
    if {[info exists ::DB(wnodes,$obj)]} { return $::DB(wnodes,$obj) }
    return {}
}

# Fake device: wires, pips (with their object-model ends), sites, pins.
set ::DB(twires,CLEM_X0Y0) {CLEM_X0Y0/A1 CLEM_X0Y0/AX CLEM_X0Y0/AFF
                            CLEM_X0Y0/BYPTHRU}
set ::DB(twires,CLEM_X10Y0) {CLEM_X10Y0/A1 CLEM_X10Y0/AX CLEM_X10Y0/AFF
                             CLEM_X10Y0/BYPTHRU}
set ::DB(twires,INT_X0Y0) {INT_X0Y0/H0 INT_X0Y0/H1}
set ::DB(pips,CLEM_X0Y0) {CLEM_X0Y0/CLEM.A1->>AFF CLEM_X0Y0/CLEM.A1<<->>AX}
set ::DB(pips,CLEM_X10Y0) {CLEM_X10Y0/CLEM.A1->>AFF CLEM_X10Y0/CLEM.A1<<->>AX}
set ::DB(pips,INT_X0Y0) {INT_X0Y0/INT.H0->>H1}
set ::DB(up,CLEM_X0Y0/CLEM.A1->>AFF) {CLEM_X0Y0/A1 CLEM_X0Y0/AX}
# N4 (multi-wire pip end): the two-wire uphill above must come out as
# the single first wire via the TCL's lindex guard -- a space in the
# field would break the no-whitespace contract the test asserts.
set ::DB(down,CLEM_X0Y0/CLEM.A1->>AFF) {CLEM_X0Y0/AFF}
set ::DB(up,CLEM_X0Y0/CLEM.A1<<->>AX) {CLEM_X0Y0/A1}
set ::DB(down,CLEM_X0Y0/CLEM.A1<<->>AX) {CLEM_X0Y0/AX}
set ::DB(up,CLEM_X10Y0/CLEM.A1->>AFF) {CLEM_X10Y0/A1}
set ::DB(down,CLEM_X10Y0/CLEM.A1->>AFF) {CLEM_X10Y0/AFF}
set ::DB(up,CLEM_X10Y0/CLEM.A1<<->>AX) {CLEM_X10Y0/A1}
set ::DB(down,CLEM_X10Y0/CLEM.A1<<->>AX) {CLEM_X10Y0/AX}
set ::DB(up,INT_X0Y0/INT.H0->>H1) {INT_X0Y0/H0}
# INT.H0->>H1 has no downhill wire: the "-" end-of-pip path.
set ::DB(sites,CLEM_X0Y0) {SLICE_X2Y1 SLICE_X3Y1}
set ::DB(sites,CLEM_X10Y0) {SLICE_X42Y1 SLICE_X43Y1}
set ::DB(sites,INT_X0Y0) {}
set ::DB(spins,SLICE_X2Y1) {SLICE_X2Y1/A SLICE_X2Y1/O}
set ::DB(spins,SLICE_X3Y1) {SLICE_X3Y1/A}
set ::DB(spins,SLICE_X42Y1) {SLICE_X42Y1/A SLICE_X42Y1/O}
set ::DB(spins,SLICE_X43Y1) {SLICE_X43Y1/A}
set ::DB(sipips,SLICE_X2Y1) {SLICE_X2Y1/SP1}
set ::DB(pkg,SLICE_X2Y1) {A1}
set ::DB(nodeof,SLICE_X2Y1/A) {CLEM_X0Y0/A1}
set ::DB(nodeof,SLICE_X2Y1/O) {}
set ::DB(nodeof,SLICE_X3Y1/A) {CLEM_X0Y0/A1}
set ::DB(nodeof,SLICE_X42Y1/A) {CLEM_X0Y0/A1}
set ::DB(nodeof,SLICE_X42Y1/O) {}
set ::DB(nodeof,SLICE_X43Y1/A) {CLEM_X0Y0/A1}
set ::DB(wnodes,CLEM_X0Y0/A1) {CLEM_X0Y0/A1}
set ::DB(wnodes,CLEM_X10Y0/A1) {CLEM_X0Y0/A1}
set ::DB(wnodes,CLEM_X0Y0/AFF) {CLEM_X0Y0/SHORT}
set ::DB(wnodes,CLEM_X0Y0/BYPTHRU) {CLEM_X0Y0/SHORT}
set ::DB(wnodes,INT_X0Y0/H0) {INT_X0Y0/NI}
set ::DB(nwires,CLEM_X0Y0/A1) {CLEM_X0Y0/A1 CLEM_X10Y0/A1}
set ::DB(nwires,CLEM_X0Y0/SHORT) {CLEM_X0Y0/AFF CLEM_X0Y0/BYPTHRU}
set ::DB(nwires,INT_X0Y0/NI) {INT_X0Y0/H0}

# tclargs: <part> <out> <type-regex> <max-instances> [package-pins] and
# the path of the script under test (argv 5).
source [lindex $argv 5]
'''


def run_tcl(tmp_path, out_name, regex='.*', instances='2'):
    """Run the real TCL under tclsh with the stub harness; return the
    completed process and the output path.  tclsh puts its arguments
    into argv, which is exactly the TCL's tclargs interface (argv 5 is
    the path of the script under test, read by the harness)."""
    out = tmp_path / out_name
    harness = tmp_path / (out_name + '.harness.tcl')
    harness.write_text(STUB)
    argv = ['xcu2p-sfvc784-1-e', str(out), regex, instances,
            'package-pins', TCL]
    return subprocess.run(['tclsh', str(harness)] + argv,
                          capture_output=True, text=True, check=False), out


@pytest.mark.skipif(shutil.which('tclsh') is None,
                    reason='tclsh not installed')
def test_tcl_output_parses(tmp_path):
    proc, out = run_tcl(tmp_path, 'conn.txt')
    assert proc.returncode == 0, proc.stderr
    text = out.read_text()
    # Blocker-1 regression: real tabs, and no stray whitespace inside a
    # field (names never contain spaces).
    assert '\t' in text
    for line in text.splitlines():
        assert ' ' not in line, line
    r = conn.parse(str(out))
    # Every record kind the TCL emits is present and typed.
    assert r['tiles'].keys() == {'CLEM_X0Y0', 'CLEM_X10Y0', 'INT_X0Y0'}
    assert r['tiles']['CLEM_X10Y0'] == dict(type='CLEM', grid_x=20,
                                            grid_y=100, int_x=10,
                                            int_y=100)
    assert len(r['wires']) == 10
    assert ('CLEM_X0Y0', 'A1') in r['wires']
    pips = r['pips']
    assert ('CLEM_X0Y0', 'CLEM.A1->>AFF') in pips
    bidir = pips[('CLEM_X0Y0', 'CLEM.A1<<->>AX')]
    assert bidir['name_bidir'] is True and bidir['is_dir'] == '0'
    # the "-" pip end (no downhill wire) parses to None
    intpip = pips[('INT_X0Y0', 'INT.H0->>H1')]
    assert intpip['src'] == 'H0' and intpip['dst'] is None
    # N4: the missing-property fallback ("-" for IS_BUFFERED_2_0 on the
    # one pip that lacks it) and the multi-wire-end lindex guard.
    assert pips[('CLEM_X10Y0', 'CLEM.A1->>AFF')]['buf20'] == '-'
    assert pips[('CLEM_X0Y0', 'CLEM.A1->>AFF')]['buf20'] == '0'
    assert pips[('CLEM_X0Y0', 'CLEM.A1->>AFF')]['src'] == 'A1'
    assert r['sites']['SLICE_X3Y1'] == dict(tile='CLEM_X0Y0',
                                            type='SLICEM',
                                            alts=['SLICEL'])
    assert r['sitepins'][('SLICE_X2Y1', 'A')] == dict(
        dir='IN', node='CLEM_X0Y0/A1')
    assert r['sitepins'][('SLICE_X2Y1', 'O')]['node'] is None
    assert ('SLICE_X2Y1', 'FDRE', 'D', 'A') in r['sitepips']
    assert ('SLICE_X2Y1', 'A1') in r['pkgpins']
    assert r['nodes']['CLEM_X0Y0/A1'] == ['CLEM_X0Y0/A1',
                                          'CLEM_X10Y0/A1']
    assert r['nodes']['CLEM_X0Y0/SHORT'] == ['CLEM_X0Y0/AFF',
                                             'CLEM_X0Y0/BYPTHRU']
    # Blocker-2 regression: both CLEM instances dumped (dict lappend).
    assert sum(1 for t in r['tiles']
               if r['tiles'][t]['type'] == 'CLEM') == 2

    # Through the reducer and the exporters.
    types, dis = conn.reduce_types(r)
    proto = types['CLEM']
    assert proto['pips']['CLEM.A1->>AFF']['src'] == 'A1'
    assert {(s['prefix'], s['name']) for s in proto['sites']} == \
        {('SLICE', 'X0Y0'), ('SLICE', 'X1Y0')}
    tj, unres = conn.build_tiletype_json('CLEM', proto)
    assert unres == []
    for p in tj['pips'].values():
        assert p['src_wire'] in tj['wires']
        assert p['dst_wire'] in tj['wires']
    # The cross-tile node becomes a tileconn entry at its grid delta
    # (long-hop kept), the same-tile node does not.
    entries, stats = conn.nodes_to_tileconn(r['nodes'], r['tiles'])
    keys = {(tuple(e['tile_types']), tuple(e['grid_deltas'])) for e in
            entries}
    assert (('CLEM', 'CLEM'), (10, 0)) in keys
    assert (('CLEM', 'CLEM'), (0, 0)) not in keys
    assert stats['pairs long-hop emitted'] == 1
    assert stats['same-tile wire pairs'] == 1
    # The INT type keeps its unresolved pip out of the JSON.
    tj_i, unres_i = conn.build_tiletype_json('INT', types['INT'])
    assert unres_i == ['INT.H0->>H1']


@pytest.mark.skipif(shutil.which('tclsh') is None,
                    reason='tclsh not installed')
def test_tcl_type_regex_is_regexp(tmp_path):
    # Major-5 regression: the documented --regex '^(INT|CLE|...)' syntax
    # is a Tcl regexp, not a glob.
    proc, out = run_tcl(tmp_path, 'int.txt', regex='^(INT)$',
                        instances='1')
    assert proc.returncode == 0, proc.stderr
    r = conn.parse(str(out))
    assert list(r['tiles'].items()) == [('INT_X0Y0', {
        'type': 'INT', 'grid_x': 10, 'grid_y': 99, 'int_x': 10,
        'int_y': 99})]
    assert not any(t.startswith('CLEM') for t in r['tiles'])
    assert r['sites'] == {}