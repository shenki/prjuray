#!/usr/bin/env python3
# Copyright 2020-2026 F4PGA Authors
# SPDX-License-Identifier: Apache-2.0
"""The dump_sitetypes.tcl <-> sitetypes.parse() contract test.

Runs the real TCL under tclsh with stubbed Vivado commands (a fake
device: four SLICEM instances -- two with the SLICEL alternate, two
without any alternate (the dominant real-world case) -- a partially
failing SLICEL switch, an alternate-only type that always fails, site
pins with a missing DIRECTION property, site pips mixing a BEL-pin pair
and a site-pin end, BELs with IS_ROUTING 0/1, their BEL pins
(get_bel_pins) and BEL CONFIG.* records incl. the .VALUES/.DEFAULT
pseudo-properties) and feeds its raw output through sitetypes.parse /
reduce_types / build_sitetypes_json.  This is the regression test for
the TCL-side format AND the Vivado call shapes: the stubs reject the
query shapes a hardware regression would produce (get_bels without
-include_routing_bels, a MANUAL_ROUTING switch of a site left in
another type, ...), as in tests/test_connectivity_tcl.py.

Skipped when tclsh is not installed (it is not a Vivado requirement;
the Python-side tests cover the parser alone).
"""
import os
import shutil
import subprocess

import pytest

import sitetypes as stl

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TCL = os.path.join(REPO, 'generic', 'tcl', 'dump_sitetypes.tcl')

# The stub harness: minimal Vivado command stubs with the call shapes
# dump_sitetypes.tcl uses (get_property over a collection or one object
# incl. the dotted CONFIG.*.DEFAULT / .VALUES form, get_site_pins /
# get_site_pips / get_bels / get_bel_pins, list_property, set_property
# MANUAL_ROUTING with a rejected-site list, reset_property), then the
# real script is sourced with argv set to its tclargs.  argv: <part>
# <out> <max> <script> [rejected-site...].
STUB = r'''
proc create_project args {}
proc link_design args {}
proc set_param args {}

set ::DB(sites) {SLICE_X0Y0 SLICE_X1Y0 SLICE_X40Y0 SLICE_X41Y0 \
                 BUFCE_X0Y0}
set ::FAIL [lrange $argv 4 end]

foreach s {SLICE_X0Y0 SLICE_X1Y0 SLICE_X40Y0 SLICE_X41Y0} {
    set ::PRIMARY($s) SLICEM
    set P(SITE_TYPE,$s) SLICEM
    # X40Y0 carries NO alternate (the dominant real-world case: the
    # empty ALTERNATE_SITE_TYPES branch); X41Y0 carries TWO (a
    # list-valued property: the batched get_property returns a
    # mis-sized list, exercising the _ds_props length guard's
    # per-object fallback, and the per-atom alts dedup end to end).
    if {$s eq "SLICE_X0Y0" || $s eq "SLICE_X1Y0"} {
        set P(ALTERNATE_SITE_TYPES,$s) SLICEL
    } elseif {$s eq "SLICE_X41Y0"} {
        set P(ALTERNATE_SITE_TYPES,$s) {SLICEL SLICEM}
    } else {
        set P(ALTERNATE_SITE_TYPES,$s) {}
    }
}
set ::PRIMARY(BUFCE_X0Y0) BUFGCE
set P(SITE_TYPE,BUFCE_X0Y0) BUFGCE
set P(ALTERNATE_SITE_TYPES,BUFCE_X0Y0) RAMBFIFO18

# Site pins; SLICE_X1Y0/CLK has a NAME but no DIRECTION property (the
# "-" fallback path of the batched get_property helper).
foreach sp {SLICE_X0Y0/A SLICE_X0Y0/O SLICE_X0Y0/CLK
            SLICE_X1Y0/A SLICE_X1Y0/O SLICE_X1Y0/CLK
            SLICE_X40Y0/A SLICE_X40Y0/O SLICE_X40Y0/CLK
            SLICE_X41Y0/A SLICE_X41Y0/O SLICE_X41Y0/CLK
            BUFCE_X0Y0/I BUFCE_X0Y0/O} {
    set pin [lindex [split $sp /] 1]
    set P(NAME,$sp) $pin
    if {$sp ne "SLICE_X1Y0/CLK"} {
        set P(DIRECTION,$sp) [expr {$pin eq "O" ? "OUT" : "IN"}]
    }
}

# Site PIPs: NAME is <site>/<bel>:<pin>; the A6LUT pip ends on BEL pins
# (A1 is not a site pin), the CLKINV pip starts on the site pin CLK.
foreach s {SLICE_X0Y0 SLICE_X1Y0 SLICE_X40Y0 SLICE_X41Y0 BUFCE_X0Y0} {
    set ::DB(sipips,$s) {}
}
set ::DB(sipips,SLICE_X0Y0) [list SLICE_X0Y0/SP1 SLICE_X0Y0/SP2]
set P(NAME,SLICE_X0Y0/SP1) SLICE_X0Y0/A6LUT:A1
set P(FROM_PIN,SLICE_X0Y0/SP1) A1
set P(TO_PIN,SLICE_X0Y0/SP1) O6
set P(NAME,SLICE_X0Y0/SP2) SLICE_X0Y0/CLKINV:CLK
set P(FROM_PIN,SLICE_X0Y0/SP2) CLK
set P(TO_PIN,SLICE_X0Y0/SP2) CLK_B

# BELs (get_bels -include_routing_bels), their CONFIG.* properties and
# their pins (get_bel_pins; NAME <site>/<bel>/<pin>, the pin name the
# last component).
foreach s {SLICE_X0Y0 SLICE_X1Y0 SLICE_X40Y0 SLICE_X41Y0} {
    set ::DB(bels,$s) [list $s/FDRE $s/A6LUT $s/CLKINV]
    set ::DB(belpins,$s/FDRE) [list $s/FDRE/D $s/FDRE/C]
    set ::DB(belpins,$s/A6LUT) [list $s/A6LUT/A1 $s/A6LUT/O6]
    set ::DB(belpins,$s/CLKINV) [list $s/CLKINV/CLK $s/CLKINV/CLK_B]
    foreach b [list $s/FDRE $s/A6LUT $s/CLKINV] {
        set kind [lindex [split $b /] end]
        set P(TYPE,$b) [expr {$kind eq "CLKINV" ? "CLK_INV" : \
            ($kind eq "A6LUT" ? "LUT_OR_MEM6" : "FDRE")}]
        set P(IS_ROUTING,$b) [expr {$kind eq "CLKINV" ? 1 : 0}]
    }
}
set ::DB(bels,BUFCE_X0Y0) [list BUFCE_X0Y0/BUFGCE]
set ::DB(belpins,BUFCE_X0Y0/BUFGCE) [list BUFCE_X0Y0/BUFGCE/I \
                                     BUFCE_X0Y0/BUFGCE/O]
set P(TYPE,BUFCE_X0Y0/BUFGCE) BUFGCE
set P(IS_ROUTING,BUFCE_X0Y0/BUFGCE) 1
# Enumerated + unenumerated CONFIG properties; list_property also
# returns the .VALUES / .DEFAULT pseudo-properties (as Vivado does for
# enumerated ones), so the TCL's skip is exercised.  The VALUES list
# carries a space the TCL must flatten to a comma (no-whitespace
# contract).
set ::DB(cfgs,SLICE_X0Y0/FDRE) {CONFIG.IS_C_INVERTED \
    CONFIG.IS_C_INVERTED.VALUES CONFIG.IS_C_INVERTED.DEFAULT \
    CONFIG.SRX_PROHIBIT}
set P(CONFIG.IS_C_INVERTED.DEFAULT,SLICE_X0Y0/FDRE) 0
set P(CONFIG.IS_C_INVERTED.VALUES,SLICE_X0Y0/FDRE) {0 1}
set P(CONFIG.SRX_PROHIBIT.DEFAULT,SLICE_X0Y0/FDRE) 0

proc get_property {prop objs} {
    set res [list]
    foreach o $objs {
        if {![info exists ::P($prop,$o)]} {
            error "no property $prop on $o"
        }
        set v $::P($prop,$o)
        if {$v eq ""} {
            # An empty value stays one empty element.
            lappend res ""
        } elseif {[llength $v] > 1} {
            # A list-valued property (a two-alternate
            # ALTERNATE_SITE_TYPES) flattens into the returned list --
            # a batch over N objects can come back with more than N
            # elements, the trigger of the _ds_props length guard.
            eval lappend res $v
        } else {
            lappend res $v
        }
    }
    return $res
}

proc get_sites args { return $::DB(sites) }

proc get_site_pins args {
    set i [lsearch $args -of_objects]
    return $::DB(spins,[lindex $args [expr {$i + 1}]])
}

proc get_site_pips args {
    set i [lsearch $args -of_objects]
    return $::DB(sipips,[lindex $args [expr {$i + 1}]])
}

proc get_bels args {
    # The census parity with dump_types.tcl:44 depends on this flag;
    # dropping it from the TCL must fail the run, not silently empty
    # the routing BELs.
    if {[lsearch $args -include_routing_bels] < 0} {
        error "get_bels called without -include_routing_bels"
    }
    set i [lsearch $args -of_objects]
    return $::DB(bels,[lindex $args [expr {$i + 1}]])
}

proc get_bel_pins args {
    set i [lsearch $args -of_objects]
    set obj [lindex $args [expr {$i + 1}]]
    if {[info exists ::DB(belpins,$obj)]} {
        return $::DB(belpins,$obj)
    }
    return {}
}

proc list_property {obj pattern} {
    if {[info exists ::DB(cfgs,$obj)]} { return $::DB(cfgs,$obj) }
    return {}
}

proc set_property {prop val obj} {
    if {$prop ne "MANUAL_ROUTING"} {
        error "unexpected property $prop"
    }
    if {[lsearch $::FAIL $obj] >= 0} {
        error "MANUAL_ROUTING switch to $val rejected for $obj"
    }
    # Hardware semantics (dump_types.tcl always resets): the switch
    # needs the site in its default state and a type it can take
    # (primary or alternate).  A site left switched by a missing
    # reset_property breaks the next type's dump -- rejected here so
    # the mutation is caught.
    if {$::P(SITE_TYPE,$obj) ne $::PRIMARY($obj)
            && $::P(SITE_TYPE,$obj) ne $val} {
        error "site $obj is in $::P(SITE_TYPE,$obj)," \
            " reset it before switching to $val"
    }
    set allowed $::PRIMARY($obj)
    if {[info exists ::P(ALTERNATE_SITE_TYPES,$obj)]} {
        append allowed " $::P(ALTERNATE_SITE_TYPES,$obj)"
    }
    if {[lsearch $allowed $val] < 0} {
        error "$val is neither the primary nor an alternate of $obj"
    }
    set ::P(SITE_TYPE,$obj) $val
}

proc reset_property {prop obj} {
    set ::P(SITE_TYPE,$obj) $::PRIMARY($obj)
}

# Site pin lists (after the property table, before the script runs).
set ::DB(spins,SLICE_X0Y0) [list SLICE_X0Y0/A SLICE_X0Y0/O \
                            SLICE_X0Y0/CLK]
set ::DB(spins,SLICE_X1Y0) [list SLICE_X1Y0/A SLICE_X1Y0/O \
                            SLICE_X1Y0/CLK]
set ::DB(spins,SLICE_X40Y0) [list SLICE_X40Y0/A SLICE_X40Y0/O \
                            SLICE_X40Y0/CLK]
set ::DB(spins,SLICE_X41Y0) [list SLICE_X41Y0/A SLICE_X41Y0/O \
                            SLICE_X41Y0/CLK]
set ::DB(spins,BUFCE_X0Y0) [list BUFCE_X0Y0/I BUFCE_X0Y0/O]

source [lindex $argv 3]

# Every site must be back in its primary type: a missing
# reset_property leaks the switched state into the next dump.
foreach s $::DB(sites) {
    if {$::P(SITE_TYPE,$s) ne $::PRIMARY($s)} {
        error "site $s left in $::P(SITE_TYPE,$s)" \
            " (reset_property missing?)"
    }
}
'''

# spins per site (the stub has no per-pin list property; define here).
_STUB = STUB

SITES = ['SLICE_X0Y0', 'SLICE_X1Y0', 'SLICE_X40Y0', 'SLICE_X41Y0',
         'BUFCE_X0Y0']


def run_tcl(tmp_path, out_name, tcl=TCL, fails=(), instances='2'):
    """Run the real TCL under tclsh with the stub harness; return the
    completed process and the output path.  tclsh puts its arguments
    into argv, which is exactly the TCL's tclargs interface (argv 3 is
    the path of the script under test, read by the harness)."""
    out = tmp_path / out_name
    harness = tmp_path / (out_name + '.harness.tcl')
    harness.write_text(_STUB)
    argv = ['xcu3p-sfvc784-1-e', str(out), instances, tcl] + list(fails)
    return subprocess.run(['tclsh', str(harness)] + argv,
                          capture_output=True, text=True, check=False), out


@pytest.mark.skipif(shutil.which('tclsh') is None,
                    reason='tclsh not installed')
def test_tcl_output_parses(tmp_path):
    # One SLICEL switch rejected (partial failure path), the
    # alternate-only RAMBFIFO18 always rejected; all four SLICEM
    # instances dumped (max-instances 4).
    proc, out = run_tcl(tmp_path, 'st.txt', instances='4',
                        fails=('SLICE_X1Y0', 'BUFCE_X0Y0'))
    assert proc.returncode == 0, proc.stderr
    assert 'could not be switched' in proc.stderr
    text = out.read_text()
    # Blocker-1 regression: real tabs, and no stray whitespace inside a
    # field (the VALUES list "0 1" must come out flattened to "0,1").
    assert '\t' in text
    assert 'IS_C_INVERTED\t0\t0,1' in text
    for line in text.splitlines():
        assert ' ' not in line, line
    r = stl.parse(str(out))
    # Every record kind the TCL emits is present and typed.
    assert set(r['sitetypes']) == {'SLICEM', 'SLICEL', 'BUFGCE',
                                   'RAMBFIFO18'}
    # The summary record: primary type with its alts and the partial
    # switch-failure count, alternate-only type with "-", count = the
    # device instances of the type.  SLICEM's alts show the per-atom
    # dedup end to end: X41Y0's list-valued ALTERNATE_SITE_TYPES
    # {SLICEL SLICEM} (the _ds_props length-guard fallback case) merges
    # with the plain SLICEL of X0Y0/X1Y0 to the atom set {SLICEL,
    # SLICEM} -- no duplicate, no mis-aligned batch.
    assert r['sitetypes']['SLICEM'] == dict(alts=['SLICEL', 'SLICEM'],
                                            count=4, failed=False,
                                            failed_instances=0)
    assert r['sitetypes']['SLICEL'] == dict(alts=[], count=3,
                                            failed=False,
                                            failed_instances=1)
    assert r['sitetypes']['BUFGCE'] == dict(alts=['RAMBFIFO18'],
                                            count=1, failed=False,
                                            failed_instances=0)
    assert r['sitetypes']['RAMBFIFO18']['failed'] is True
    # The instances belong to their type via sitetypeinst; the SLICEL
    # dump has the two switchable instances (X41Y0 is the multi-alts
    # site, dumped under its second alternate after the fallback).
    assert list(r['instances']['SLICEM']) == SITES[:4]
    assert list(r['instances']['SLICEL']) == ['SLICE_X0Y0',
                                              'SLICE_X41Y0']
    # The "-" fallback for the missing DIRECTION property.
    assert r['sitepins'][('SLICEM', 'SLICE_X1Y0', 'CLK')] == '-'
    assert r['sitepins'][('SLICEM', 'SLICE_X0Y0', 'CLK')] == 'IN'
    # The site-pip NAME splitting: BEL extracted from <site>/<bel>:<pin>,
    # mixing a BEL-pin pair and a site-pin end.
    assert ('SLICEM', 'SLICE_X0Y0', 'A6LUT', 'A1', 'O6') in r['sitepips']
    assert ('SLICEM', 'SLICE_X0Y0', 'CLKINV', 'CLK', 'CLK_B') \
        in r['sitepips']
    # BELs with their type and the IS_ROUTING string flag, and the BEL
    # pins (get_bel_pins) that validate the site-pip endpoints.
    assert r['bels'][('SLICEM', 'SLICE_X0Y0', 'CLKINV')] == dict(
        type='CLK_INV', is_routing='1')
    assert ('SLICEM', 'SLICE_X0Y0', 'CLKINV', 'CLK') in r['belpins']
    assert ('SLICEM', 'SLICE_X0Y0', 'A6LUT', 'A1') in r['belpins']
    # belcfg: enumerated (VALUES flattened) and unenumerated ("-");
    # the .VALUES / .DEFAULT pseudo-properties are skipped, never
    # emitted as cfg records.
    assert ('SLICEM', 'SLICE_X0Y0', 'FDRE', 'IS_C_INVERTED', '0',
            '0,1') in r['belcfg']
    assert ('SLICEM', 'SLICE_X0Y0', 'FDRE', 'SRX_PROHIBIT', '0',
            '-') in r['belcfg']
    cfgnames = {c[3] for c in r['belcfg']
                if c[0] == 'SLICEM' and c[2] == 'FDRE'}
    assert cfgnames == {'IS_C_INVERTED', 'SRX_PROHIBIT'}

    # Through the reducer and the JSON builder: the alternate type came
    # out of the MANUAL_ROUTING switch, the site pips reduce to the
    # "<BEL>:<from>" keys with string flags, and the endpoint validation
    # resolves every end against the BEL-pin inventory.
    types, dis = stl.reduce_types(r)
    assert 'SLICEL' in types and 'RAMBFIFO18' not in types
    sj = stl.build_sitetypes_json('SLICEM', types['SLICEM'])
    assert sj['type'] == 'SLICEM'
    assert sj['site_pips']['CLKINV:CLK'] == dict(from_pin='CLK',
                                                 to_pin='CLK_B')
    assert sj['bels']['CLKINV']['is_routing'] == '1'
    # The X41Y0 fixture alt list {SLICEL SLICEM} (self-alt, synthetic)
    # reached the exported file deduped and sorted.
    assert sj['alternate_types'] == ['SLICEL', 'SLICEM']
    problems, stats = stl.validate_type('SLICEM', types['SLICEM'])
    assert problems == []
    assert stats['bel_pin_ends'] == 4 and stats['site_pin_ends'] == 0
    # The switched instance really dumped under the alternate type.
    assert ('SLICEL', 'SLICE_X0Y0', 'A') in r['sitepins']


@pytest.mark.skipif(shutil.which('tclsh') is None,
                    reason='tclsh not installed')
def test_tcl_switch_failure_path(tmp_path):
    # Every SLICEL switch rejected: the alternate type stays visible as
    # a sitetype record with count -1 (spec Q13) and reduce_types drops
    # it; an otherwise identical dump still exports the primary types.
    proc, out = run_tcl(
        tmp_path, 'st2.txt', instances='2',
        fails=('SLICE_X0Y0', 'SLICE_X1Y0', 'BUFCE_X0Y0'))
    assert proc.returncode == 0, proc.stderr
    r = stl.parse(str(out))
    assert r['sitetypes']['SLICEL'] == dict(alts=[], count=None,
                                            failed=True,
                                            failed_instances=2)
    assert r['sitetypes']['RAMBFIFO18']['failed'] is True
    types, _ = stl.reduce_types(r)
    assert set(types) == {'SLICEM', 'BUFGCE'}
    assert 'SLICE_X0Y0' not in r['instances'].get('SLICEL', [])


@pytest.mark.skipif(shutil.which('tclsh') is None,
                    reason='tclsh not installed')
def test_tcl_sample_even_spacing(tmp_path):
    # _ds_sample's m > n branch: 4 SLICEM instances, max 2 -- the first
    # and the evenly spaced one (index int(1 * 4 / 2) == 2).
    proc, out = run_tcl(tmp_path, 'st3.txt', instances='2')
    assert proc.returncode == 0, proc.stderr
    r = stl.parse(str(out))
    assert list(r['instances']['SLICEM']) == ['SLICE_X0Y0',
                                              'SLICE_X40Y0']
    # The empty-ALTERNATE_SITE_TYPES sites are never switched: no
    # record of them under any alternate type.
    assert 'SLICE_X40Y0' not in r['instances'].get('SLICEL', [])


@pytest.mark.skipif(shutil.which('tclsh') is None,
                    reason='tclsh not installed')
def test_tcl_delimiter_mutation(tmp_path):
    # Mutation check: reintroduce the delimiter bug (space instead of
    # tab join) in a COPY of the TCL -- the records stop being TSV and
    # the parser sees nothing; the repo file itself is untouched.
    src = open(TCL).read()
    assert '[join $fields "\\t"]' in src
    mutated = tmp_path / 'dump_sitetypes_mutant.tcl'
    mutated.write_text(src.replace('[join $fields "\\t"]',
                                   '[join $fields " "]'))
    proc, out = run_tcl(tmp_path, 'mut.txt', tcl=str(mutated),
                        instances='4',
                        fails=('SLICE_X1Y0', 'BUFCE_X0Y0'))
    assert proc.returncode == 0, proc.stderr
    text = out.read_text()
    assert '\t' not in text
    r = stl.parse(str(out))
    assert r['sitetypes'] == {} and r['sitepips'] == []
    # Restored: the repo TCL still carries the tab join.
    assert '[join $fields "\\t"]' in open(TCL).read()