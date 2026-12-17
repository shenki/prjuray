#!/usr/bin/env python3
# Copyright 2020-2026 F4PGA Authors
# SPDX-License-Identifier: Apache-2.0
"""The dump_packagepins.tcl <-> packagepins.parse() contract test.

Runs the real TCL under tclsh with stubbed Vivado commands (a fake
US+-style device: four IOB sites with pins, a SYSMONE4 site with the
empty BANK of the old DB's VP/VN rows, a PS8/PSS site, one pin whose
get_sites is empty -- the 005-pins skip case the old DB silently
dropped its GT lanes with, one pin whose get_sites returns two sites
(the object-model anomaly path), a list-valued BANK (the _dp_props
length-guard trigger) and a pin without PIN_FUNC (the per-object
fallback's "-" path)) and feeds its raw output through
packagepins.parse / validate / build_csv.  The pin collection is in
Vivado order, deliberately not natural -- the exporter's re-sort is
part of the contract.  This is the regression test for the TCL-side
format AND the Vivado call shapes: the stubs reject the query shapes
a hardware regression would produce (get_sites / get_tiles without
-of_objects, a get_package_pins call with arguments, ...), as in
tests/test_sitetypes_tcl.py.

Skipped when tclsh is not installed (it is not a Vivado requirement;
the Python-side tests cover the parser alone).
"""
import os
import shutil
import subprocess

import pytest

import packagepins as pkg

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TCL = os.path.join(REPO, 'generic', 'tcl', 'dump_packagepins.tcl')

PART = 'xcku3p-ffva676-1-i'

# The stub harness: minimal Vivado command stubs with the call shapes
# dump_packagepins.tcl uses (get_property over a collection or one
# object, get_package_pins bare, get_sites / get_tiles -of_objects,
# get_parts for the identity echo), then the real script is sourced
# with argv set to its tclargs.
STUB = r'''
proc create_project args {}
proc link_design args {}
proc set_param args {}

set ::PART xcku3p-ffva676-1-i
set P(DEVICE,$::PART) xcku3p
set P(PACKAGE,$::PART) FFVA676
set P(SPEED,$::PART) 1

# The pin collection, in Vivado order -- deliberately NOT natural
# (the exporter re-sorts; the dump must not pre-sort).
set ::DB(pins) {E5 A2 AA21 C3 D3 A10 B1 F7}

# The pin -> site direction.  D3 is unmapped (the 005-pins skip case,
# made visible); F7 is the object-model anomaly (two sites).
set ::DB(pinsite,A2) IOB_X1Y1
set ::DB(pinsite,AA21) IOB_X1Y2
set ::DB(pinsite,A10) IOB_X1Y3
set ::DB(pinsite,B1) IOB_X1Y4
set ::DB(pinsite,C3) SYSMONE4_X0Y0
set ::DB(pinsite,E5) PS8_X0Y0
set ::DB(pinsite,D3) {}
set ::DB(pinsite,F7) {IOB_X1Y1 IOB_X1Y2}

# The site -> tile containment.
set ::DB(sitetile,IOB_X1Y1) HPIO_RIGHT_X32Y1
set ::DB(sitetile,IOB_X1Y2) HPIO_RIGHT_X32Y1
set ::DB(sitetile,IOB_X1Y3) HPIO_RIGHT_X32Y2
set ::DB(sitetile,IOB_X1Y4) HPIO_RIGHT_X32Y2
set ::DB(sitetile,SYSMONE4_X0Y0) AMS_X24Y150
set ::DB(sitetile,PS8_X0Y0) PSS_ALTO_X0Y0

foreach p $::DB(pins) {
    set P(BANK,$p) 35
    set P(PIN_FUNC,$p) IO_L0P_T0_35
}
set P(PIN_FUNC,A2) IO_L1P_T0_35
set P(PIN_FUNC,AA21) IO_L2P_T0_35
set P(PIN_FUNC,A10) IO_L3P_T0_35
set P(PIN_FUNC,F7) IO_L5P_T0_35
# C3: the SYSMONE4 path -- an empty BANK result (the old DB's row
# "R13,,SYSMONE4_X0Y0,..." carried an empty bank field).
set P(BANK,C3) {}
set P(PIN_FUNC,C3) VP
# D3: the unmapped GT-style pin.
set P(BANK,D3) 112
set P(PIN_FUNC,D3) GTYTXN0_112
# E5: a list-valued BANK -- the batched query comes back with a
# mis-sized list, the trigger of the _dp_props length guard's
# per-object fallback (the anomaly passes through verbatim).
set P(BANK,E5) {502 503}
set P(PIN_FUNC,E5) PS_MIO57_502
set P(BANK,B1) 34
# B1 has NO PIN_FUNC: the batched query errors, the per-object
# fallback's catch gives "-" (the property-missing path).
unset P(PIN_FUNC,B1)

proc get_property {prop objs} {
    if {[llength $objs] == 1} {
        # A single-object query returns the value as-is (Vivado
        # semantics), empty and list-valued ones included.
        if {![info exists ::P($prop,$objs)]} {
            error "no property $prop on $objs"
        }
        return $::P($prop,$objs)
    }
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
            # A list-valued property flattens into the returned
            # list -- a batch over N objects can come back with more
            # than N elements, the trigger of the length guard.
            eval lappend res $v
        } else {
            lappend res $v
        }
    }
    return $res
}

proc get_package_pins args {
    # The dump iterates the whole collection bare (005-pins:23).
    if {[llength $args]} {
        error "unexpected get_package_pins arguments: $args"
    }
    return $::DB(pins)
}

proc get_parts args {
    if {[llength $args] != 1 || [lindex $args 0] ne $::PART} {
        error "get_parts called for something other than $::PART"
    }
    return $::PART
}

proc get_sites args {
    # The per-pin direction (005-pins:24 / dump_bonded.tcl:13); the
    # stub rejects the shapes a hardware regression would produce.
    set i [lsearch $args -of_objects]
    if {$i < 0} {
        error "get_sites called without -of_objects"
    }
    set pin [lindex $args [expr {$i + 1}]]
    if {[info exists ::DB(pinsite,$pin)]} {
        return $::DB(pinsite,$pin)
    }
    return {}
}

proc get_tiles args {
    set i [lsearch $args -of_objects]
    if {$i < 0} {
        error "get_tiles called without -of_objects"
    }
    set site [lindex $args [expr {$i + 1}]]
    if {[info exists ::DB(sitetile,$site)]} {
        return $::DB(sitetile,$site)
    }
    return {}
}

source [lindex $argv 2]
'''


def run_tcl(tmp_path, out_name, tcl=TCL):
    """Run the real TCL under tclsh with the stub harness; return the
    completed process and the output path.  tclsh puts its arguments
    into argv, which is exactly the TCL's tclargs interface (argv 2 is
    the path of the script under test, read by the harness)."""
    out = tmp_path / out_name
    harness = tmp_path / (out_name + '.harness.tcl')
    harness.write_text(STUB)
    return subprocess.run(['tclsh', str(harness), PART, str(out),
                           tcl],
                          capture_output=True, text=True,
                          check=False), out


@pytest.mark.skipif(shutil.which('tclsh') is None,
                    reason='tclsh not installed')
def test_tcl_output_parses(tmp_path):
    proc, out = run_tcl(tmp_path, 'pp.txt')
    assert proc.returncode == 0, proc.stderr
    # The two-site anomaly is reported, never silent.
    assert 'maps to 2 sites, keeping IOB_X1Y1' in proc.stderr
    text = out.read_text()
    lines = text.splitlines()
    # The record contract: TAB-separated, one pkgpin per pin in
    # collection order, the identity echo first, the census last.
    assert '\t' in text
    assert len(lines) == 10
    assert lines[0].split('\t') == ['part', PART, 'xcku3p',
                                    'FFVA676', '1']
    assert lines[-1].split('\t') == ['pkgcensus', PART, '8', '7', '1']
    for line in lines:
        assert ' ' not in line.replace('502 503', ''), line
    r = pkg.parse(str(out), expect_part=PART)
    assert r['parse_problems'] == []
    assert r['part'] == dict(part=PART, device='xcku3p',
                             package='FFVA676', speed='1')
    assert r['census'] == dict(total=8, mapped=7, unmapped=1)
    # The unmapped path: the 005-pins skip case, recorded with "-"
    # site/tile instead of dropped.
    assert r['pins']['D3'] == dict(site='-', tile='-', bank='112',
                                   pin_function='GTYTXN0_112')
    # The SYSMONE4 path: the empty BANK normalized to "-".
    assert r['pins']['C3'] == dict(site='SYSMONE4_X0Y0',
                                   tile='AMS_X24Y150', bank='-',
                                   pin_function='VP')
    # The per-object fallback's "-" for the missing PIN_FUNC.
    assert r['pins']['B1']['pin_function'] == '-'
    # The list-valued BANK anomaly passes through verbatim (the
    # validator flags it -- below).
    assert r['pins']['E5']['bank'] == '502 503'
    # The two-site anomaly: the first site kept.
    assert r['pins']['F7']['site'] == 'IOB_X1Y1'
    assert r['pins']['F7']['tile'] == 'HPIO_RIGHT_X32Y1'
    # End to end through the CSV builder: the mapped pins only (D3
    # excluded), re-sorted into natural order despite the Vivado
    # collection order.
    csv_text = pkg.build_csv(r)
    assert csv_text.splitlines()[0] == pkg.CSV_HEADER
    assert [l.split(',')[0] for l in
            csv_text.splitlines()[1:]] == \
        ['A2', 'A10', 'AA21', 'B1', 'C3', 'E5', 'F7']
    # The validator catches the list-valued BANK anomaly.
    problems, stats = pkg.validate(r)
    assert any("bank '502 503' is not an integer" in p
               for p in problems)
    assert stats['unmapped'] == 1 and stats['empty_bank'] == 1


@pytest.mark.skipif(shutil.which('tclsh') is None,
                    reason='tclsh not installed')
def test_tcl_delimiter_mutation(tmp_path):
    # Mutation check: reintroduce the delimiter bug (space instead of
    # tab join) in a COPY of the TCL -- the records stop being TSV and
    # the parser sees nothing; the repo file itself is untouched.
    src = open(TCL).read()
    assert '[join $fields "\\t"]' in src
    mutated = tmp_path / 'dump_packagepins_mutant.tcl'
    mutated.write_text(src.replace('[join $fields "\\t"]',
                                   '[join $fields " "]'))
    proc, out = run_tcl(tmp_path, 'mut.txt', tcl=str(mutated))
    assert proc.returncode == 0, proc.stderr
    text = out.read_text()
    assert '\t' not in text
    r = pkg.parse(str(out))
    assert r['pins'] == {} and r['census'] is None
    assert len(r['parse_problems']) >= 10  # every line, unknown kind
    # Restored: the repo TCL still carries the tab join.
    assert '[join $fields "\\t"]' in open(TCL).read()