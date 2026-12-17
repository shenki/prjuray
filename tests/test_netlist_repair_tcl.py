#!/usr/bin/env python3
# Copyright 2020-2026 F4PGA Authors
# SPDX-License-Identifier: Apache-2.0
"""The netlist.tcl DSP48E2 float safety net (nl_fix_dsp_float) contract
test, without Vivado.

Runs the real TCL under tclsh with stubbed Vivado commands over a fake
netlist shaped by the single-DSP experiments of the DSP48E2 pilot (the
experiment facts are encoded here): a floating non-cascade IN pin of a
macro leaves a NET OF THE MACRO ITSELF (parent = the DSP cell,
DRIVER_COUNT=1, ROUTE_STATUS=CONFLICTS after routing) -- so the
DRIVER_COUNT==0 / ROUTE_STATUS==NODRIVER filters find nothing and
nl_fix_dangling never fires -- yet DRC RTSTAT-4 kills write_bitstream.
Two pin states must both be caught by the leaf-driver test:
fresh state (the pin has no net object at all) and built state (its
macro-internal net has no leaf OUT pin).  Cascade pins float
deliberately in the generator (experiments: zero flagged nets from
cascade floats) and must stay untouched; CARRYIN is non-cascade under
the CASCADE_PINS regexp and is tied like any other non-cascade pin.

Covered: (a) floating non-cascade INs (both states) are connected to
the constant net and counted ("dspfloat N" in the log); (b) cascade
floats untouched; (c) a clean design is silent (no log line, no
connects); (d) empty-net pins (fresh state) are caught.  A floating
non-cascade OUT pin (d0/P[0], no net) in case_tie/case_clean pins the
scan's DIRECTION == IN filter: a mutant dropping the filter ties it
(mutation T4 fails).  Mutation check: deleting the scan (reverting
netlist.tcl) fails all four.

Skipped when tclsh is not installed (as in tests/test_connectivity_tcl.py).
"""
import os
import shutil
import subprocess

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TCL = os.path.join(REPO, 'generic', 'tcl', 'netlist.tcl')

# The stub harness: minimal Vivado command stubs (get_cells / get_pins /
# get_nets / get_property) with the call shapes nl_fix_dsp_float uses --
# including the -leaf semantics (a net's macro-internal driver is not a
# leaf pin: nets without a leaf OUT pin are "floating" per the tested
# detector) -- then the real netlist.tcl is sourced, nl_tie_gnd is
# replaced by a recorder, and the case named in argv runs.  argv:
# <netlist.tcl> <case> <logpath>.
STUB = r'''
proc get_cells args {
    set want ""
    set j [lsearch $args -filter]
    if {$j >= 0 && [regexp {REF_NAME == (\w+)} \
            [lindex $args [expr {$j + 1}]] - r]} {
        set want $r
    }
    set res [list]
    foreach c [lsort [array names ::CREF]] {
        if {$want eq "" || $::CREF($c) eq $want} { lappend res $c }
    }
    return $res
}

proc get_pins args {
    set i [lsearch $args -of_objects]
    if {$i < 0} { return [list] }
    set objs [lindex $args [expr {$i + 1}]]
    set dir ""
    set j [lsearch $args -filter]
    if {$j >= 0} {
        set f [lindex $args [expr {$j + 1}]]
        if {[regexp {DIRECTION == (\w+)} $f - d]} { set dir $d }
    }
    set res [list]
    foreach o $objs {
        if {[lsearch $args -leaf] >= 0} {
            # A net: its leaf OUT pins (empty when the only driver is
            # macro-internal, and for the empty net object: det.tcl
            # showed get_pins -of_objects "" returns empty).
            if {[info exists ::NETOUT($o)]} {
                foreach p $::NETOUT($o) {
                    if {$dir eq "" || $::PDIR($p) eq $dir} { lappend res $p }
                }
            }
            continue
        }
        if {[info exists ::CPINS($o)]} {
            foreach p $::CPINS($o) {
                if {$dir eq "" || $::PDIR($p) eq $dir} { lappend res $p }
            }
        }
    }
    return [lsort -unique $res]
}

proc get_nets args {
    set i [lsearch $args -of_objects]
    if {$i >= 0} {
        set p [lindex $args [expr {$i + 1}]]
        if {[info exists ::PINNET($p)]} { return $::PINNET($p) }
        return [list]
    }
    return [list]
}

proc get_property {prop objs} {
    set res [list]
    foreach o $objs {
        if {$prop eq "REF_PIN_NAME"} {
            lappend res [lindex [split $o /] end]
            continue
        }
        if {$prop eq "NAME"} { lappend res $o; continue }
        if {[info exists ::CREF($o)] && $prop eq "REF_NAME"} {
            lappend res $::CREF($o)
            continue
        }
        error "no property $prop on $o"
    }
    # (A single value goes back raw: Vivado's get_property returns the
    # value as-is -- the det run matched the cascade regexp on bus pin
    # names like ACIN[0] -- while a list return would brace-quote the
    # brackets and break that regexp.)
    if {[llength $res] == 1} { return [lindex $res 0] }
    return $res
}

# The real script, then the tie path replaced by a recorder (the
# constants themselves are proven-reachable; this test is about which
# pins the detector finds).
source [lindex $argv 0]
proc nl_tie_gnd {pins} {
    global TIED
    lappend TIED {*}$pins
}

set LOGPATH [lindex $argv 2]
set nl_logfp [open $LOGPATH w]
set TIED [list]

proc log_has {substr} {
    global LOGPATH
    set lf [open $LOGPATH r]
    set txt [read $lf]
    close $lf
    return [string match "*$substr*" $txt]
}

# (a) Floating non-cascade INs get connected to nl_const0 and counted:
# d0/ALUMODE[0] has no net object (fresh state), d0/A[0]'s net is
# macro-internal (no leaf OUT pin, built state), d0/A[1] is driven;
# the cascade floats (d0/ACIN[*]) and the OUT pins are not scanned --
# d0/P[0] is a FLOATING NON-CASCADE OUT pin (no net): the scan's
# DIRECTION == IN filter is the only thing keeping it out, so a
# mutant that drops the filter ties it and the set/log assertions
# below fail (mutation T4); d0/ACOUT[0] is a cascade OUT (skipped by
# the regexp either way); the LUT6's unconnected input is out of
# scope (DSP48E2 only).
proc case_tie {} {
    global TIED
    array set ::CREF {d0 DSP48E2 f0 LUT6}
    array set ::CPINS {
        d0 {d0/ALUMODE[0] d0/A[0] d0/A[1] d0/ACIN[0] d0/ACIN[1]
            d0/ACOUT[0] d0/P[0]}
        f0 {f0/I0}
    }
    array set ::PDIR {
        {d0/ALUMODE[0]} IN {d0/A[0]} IN     {d0/A[1]} IN
        {d0/ACIN[0]} IN    {d0/ACIN[1]} IN  {d0/ACOUT[0]} OUT
        {d0/P[0]} OUT      {f0/I0} IN       {g0/G} OUT
    }
    array set ::PINNET {{d0/A[0]} kint {d0/A[1]} kdrv {d0/ACIN[1]} kcasc}
    array set ::NETOUT {kint {} kdrv {g0/G} kcasc {}}
    nl_fix_dsp_float
    set want [lsort [list {d0/ALUMODE[0]} {d0/A[0]}]]
    if {[lsort $TIED] ne $want} {
        error "tie: got [lsort $TIED] want $want"
    }
    if {[lsearch -exact $TIED {d0/P[0]}] >= 0} {
        error "tie: tied the OUT pin d0/P[0] (IN filter dropped?)"
    }
    if {![log_has "dspfloat 2"]} { error "tie: log lacks 'dspfloat 2'" }
    puts OK
}

# (b) Cascade floats untouched: no-net and macro-internal-net cascade
# INs are not tied, and a driven non-cascade pin stays driven.
proc case_cascade {} {
    global TIED
    array set ::CREF {d0 DSP48E2}
    array set ::CPINS {
        d0 {d0/ACIN[0] d0/PCIN[3] d0/CARRYCASCIN d0/MULTSIGNIN d0/A[0]}
    }
    array set ::PDIR {
        {d0/ACIN[0]} IN     {d0/PCIN[3]} IN    {d0/CARRYCASCIN} IN
        {d0/MULTSIGNIN} IN  {d0/A[0]} IN       {g0/G} OUT
    }
    array set ::PINNET {{d0/PCIN[3]} kcasc {d0/A[0]} kdrv}
    array set ::NETOUT {kcasc {} kdrv {g0/G}}
    nl_fix_dsp_float
    if {[llength $TIED]} { error "cascade: tied $TIED" }
    if {[log_has "dspfloat"]} { error "cascade: logged a dspfloat line" }
    puts OK
}

# (c) A clean design is silent: every non-cascade IN driven (shared
# driver net), one cascade floating, the floating non-cascade OUT pin
# d0/P[0] out of scan (an IN-filter mutant ties it -> the assertion
# below fails), the LUT6's dangling input out of scope -> no connects,
# no log line.
proc case_clean {} {
    global TIED
    array set ::CREF {d0 DSP48E2 f0 LUT6}
    array set ::CPINS {
        d0 {d0/A[0] d0/A[1] d0/ALUMODE[0] d0/ACIN[0] d0/P[0]}
        f0 {f0/I0}
    }
    array set ::PDIR {
        {d0/A[0]} IN  {d0/A[1]} IN  {d0/ALUMODE[0]} IN
        {d0/ACIN[0]} IN {d0/P[0]} OUT {f0/I0} IN {g0/G} OUT
    }
    array set ::PINNET {{d0/A[0]} kdrv {d0/A[1]} kdrv {d0/ALUMODE[0]} kdrv}
    array set ::NETOUT {kdrv {g0/G}}
    nl_fix_dsp_float
    if {[llength $TIED]} { error "clean: tied $TIED" }
    if {[log_has "dspfloat"]} { error "clean: logged" }
    puts OK
}

# (d) Empty-net pins (fresh state) are caught; CARRYIN is non-cascade
# under the CASCADE_PINS regexp (the same one count_float.py used) and
# is tied like any other non-cascade pin.
proc case_empty {} {
    global TIED
    array set ::CREF {d0 DSP48E2 f0 LUT6}
    array set ::CPINS {d0 {d0/ALUMODE[0] d0/CARRYIN d0/A[1]} f0 {f0/I0}}
    array set ::PDIR {
        {d0/ALUMODE[0]} IN {d0/CARRYIN} IN {d0/A[1]} IN
        {f0/I0} IN         {g0/G} OUT
    }
    array set ::PINNET {{d0/A[1]} kdrv}
    array set ::NETOUT {kdrv {g0/G}}
    nl_fix_dsp_float
    set want [lsort [list {d0/ALUMODE[0]} {d0/CARRYIN}]]
    if {[lsort $TIED] ne $want} {
        error "empty: got [lsort $TIED] want $want"
    }
    if {![log_has "dspfloat 2"]} { error "empty: log lacks 'dspfloat 2'" }
    puts OK
}

switch -- [lindex $argv 1] {
    tie     { case_tie }
    cascade { case_cascade }
    clean   { case_clean }
    empty   { case_empty }
    default { error "unknown case [lindex $argv 1]" }
}
'''


def run_case(tmp_path, case):
    """Run one case of the real netlist.tcl under tclsh with the stub
    harness; tclsh exits non-zero (error on stderr) on a mismatch."""
    harness = tmp_path / ('dspfloat_%s.harness.tcl' % case)
    harness.write_text(STUB)
    log = tmp_path / ('dspfloat_%s.log' % case)
    return subprocess.run(['tclsh', str(harness), TCL, case, str(log)],
                          capture_output=True, text=True, check=False)


@pytest.mark.skipif(shutil.which('tclsh') is None,
                    reason='tclsh not installed')
def test_safety_net_ties_and_counts(tmp_path):
    """(a) Floating non-cascade INs -- no-net (fresh) and macro-internal
    net (built) -- are tied to the constant net and counted."""
    proc = run_case(tmp_path, 'tie')
    assert proc.returncode == 0, proc.stderr
    assert 'OK' in proc.stdout


@pytest.mark.skipif(shutil.which('tclsh') is None,
                    reason='tclsh not installed')
def test_safety_net_cascade_untouched(tmp_path):
    """(b) Cascade floats (experiments: zero RTSTAT-4 contribution) are
    not tied and not logged."""
    proc = run_case(tmp_path, 'cascade')
    assert proc.returncode == 0, proc.stderr
    assert 'OK' in proc.stdout


@pytest.mark.skipif(shutil.which('tclsh') is None,
                    reason='tclsh not installed')
def test_safety_net_clean_design_silent(tmp_path):
    """(c) A clean design: no connects, no log line (the common path
    must cost nothing but the scan)."""
    proc = run_case(tmp_path, 'clean')
    assert proc.returncode == 0, proc.stderr
    assert 'OK' in proc.stdout


@pytest.mark.skipif(shutil.which('tclsh') is None,
                    reason='tclsh not installed')
def test_safety_net_empty_net_pins(tmp_path):
    """(d) Fresh-state pins with no net object are caught; CARRYIN is
    non-cascade and tied."""
    proc = run_case(tmp_path, 'empty')
    assert proc.returncode == 0, proc.stderr
    assert 'OK' in proc.stdout