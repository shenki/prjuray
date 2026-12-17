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
Two pin states must both be caught by the batched leaf-driver test:
fresh state (the pin has no net object at all) and built state (its
macro-internal net has no leaf OUT pin).  Cascade pins float
deliberately in the generator (experiments: zero flagged nets from
cascade floats) and must stay untouched; CARRYIN is non-cascade under
the CASCADE_PINS regexp and is tied like any other non-cascade pin.

Covered: (a) floating non-cascade INs (both states) are connected to
the constant net and counted ("dspfloat N" in the log); (b) cascade
floats untouched; (c) a clean design is silent (no "dspfloat N" line,
no connects; the per-run "dspfloat-scan" timing line is present);
(d) empty-net pins (fresh state) are caught via the set-difference
path; (e) SCALE: 50 DSP48E2 cells x the full 267-pin IN set (~13.4k
pins, over the 8000-name chunk size so the chunks= field must show
chunking active), every non-cascade IN driven -- the stub counts every
Vivado invocation and the chunked scan stays at its fixed bounded-chunk
cost (<= 25), while the per-pin mutant costs ~3 per pin and fails here
(the small cases cannot see it); (e1) PRISTINE: DSP pins but no nets
at all -- the nets-empty guards skip class (b) and every floating pin
is tied, with the nets=0 anomaly named in the timing line; (e2) NETS
WITHOUT LEAF OUT PINS -- the empty-driven-set path ties the IN pins of
the driverless nets.  A floating non-cascade OUT pin (d0/P[0], no
net) in case_tie/case_clean/case_scale pins the scan's DIRECTION == IN
filter: a mutant dropping the filter ties it (mutation T4 fails).
Mutation checks: deleting the scan fails the small cases; the per-pin
mutant fails the scale case; removing an empty-collection guard trips
the stub's Vivado strictness (17-161) in e1/e2.

Stub evolution for the batched scan: get_property grows collection
list-mode (values paired by index with the input collection; the
raw-single-value fidelity for single-object calls -- det.tcl matched
the cascade regexp on bus pin names like ACIN[0] -- stays), get_nets
-of_objects returns the union over a pin collection (drivers included,
so leaf OUT pins map back to their nets), get_pins -of_objects on a
net object returns the pins on that net, and every stub command
counts its invocation.  Vivado strictness is emulated: a command
whose object argument is an empty list raises "Common 17-161 Invalid
option value '' specified for 'object'" -- the exact failure the
first batched scan hit on the real designs (an empty bulk result
reached get_property), so an empty-collection regression in the proc
fails the tests instead of passing silently.

Skipped when tclsh is not installed (as in tests/test_connectivity_tcl.py).
"""
import os
import re
import shutil
import subprocess

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TCL = os.path.join(REPO, 'generic', 'tcl', 'netlist.tcl')

# The stub harness: minimal Vivado command stubs (get_cells / get_pins /
# get_nets / get_property) with the call shapes the batched
# nl_fix_dsp_float uses -- including the -leaf semantics (a net's
# macro-internal driver is not a leaf pin: nets without a leaf OUT pin
# are "floating" per the tested detector) -- then the real netlist.tcl
# is sourced, nl_tie_gnd is replaced by a recorder, and the case named
# in argv runs.  argv: <netlist.tcl> <case> <logpath>.
STUB = r'''
# Vivado strictness (the re-smoke failure): an empty object argument
# is rejected with 17-161.  The proc's guards must keep every call
# non-empty; a dropped guard trips here instead of passing silently.
proc die17161 {} {
    set msg {ERROR: [Common 17-161] Invalid option value ''}
    append msg " specified for 'object'"
    error $msg
}

proc get_cells args {
    incr ::CALLS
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
    incr ::CALLS
    set i [lsearch $args -of_objects]
    if {$i < 0} { return [list] }
    set objs [lindex $args [expr {$i + 1}]]
    if {![llength $objs]} { die17161 }
    set dir ""
    set j [lsearch $args -filter]
    if {$j >= 0} {
        set f [lindex $args [expr {$j + 1}]]
        if {[regexp {DIRECTION == (\w+)} $f - d]} { set dir $d }
    }
    set leaf [expr {[lsearch $args -leaf] >= 0}]
    set res [list]
    foreach o $objs {
        if {$leaf} {
            # A net: its leaf OUT pins (empty when the only driver is
            # macro-internal; det.tcl showed get_pins -of_objects ""
            # returns empty -- but the strict stub rejects "" outright,
            # which is what Vivado does).
            if {[info exists ::NETOUT($o)]} {
                foreach p $::NETOUT($o) {
                    if {$dir eq "" || $::PDIR($p) eq $dir} { lappend res $p }
                }
            }
            continue
        }
        if {[info exists ::CPINS($o)]} {
            # A cell: its pins.
            foreach p $::CPINS($o) {
                if {$dir eq "" || $::PDIR($p) eq $dir} { lappend res $p }
            }
        } else {
            # A net object: the pins on it (loads + leaf drivers).
            foreach p [array names ::PINNET] {
                if {$::PINNET($p) eq $o \
                        && ($dir eq "" || $::PDIR($p) eq $dir)} {
                    lappend res $p
                }
            }
        }
    }
    return [lsort -unique $res]
}

proc get_nets args {
    incr ::CALLS
    set i [lsearch $args -of_objects]
    if {$i >= 0} {
        set objs [lindex $args [expr {$i + 1}]]
        if {![llength $objs]} { die17161 }
        # The union over the pin collection (PINNET covers load pins
        # and driver pins alike, so leaf OUT pins map back to nets).
        set res [list]
        foreach o $objs {
            if {[info exists ::PINNET($o)]} { lappend res $::PINNET($o) }
        }
        return [lsort -unique $res]
    }
    return [list]
}

proc get_property {prop objs} {
    incr ::CALLS
    if {![llength $objs]} { die17161 }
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
    # brackets and break that regexp.  Collections go back as lists,
    # paired by index with the input.)
    if {[llength $res] == 1} { return [lindex $res 0] }
    return $res
}

# The real script, then the tie path replaced by a recorder (the
# constants themselves are proven-reachable; this test is about which
# pins the detector finds and how many queries it costs).
source [lindex $argv 0]
proc nl_tie_gnd {pins} {
    global TIED
    lappend TIED {*}$pins
}

set LOGPATH [lindex $argv 2]
set nl_logfp [open $LOGPATH w]
set TIED [list]
set ::CALLS 0

proc log_has {substr} {
    global LOGPATH
    set lf [open $LOGPATH r]
    set txt [read $lf]
    close $lf
    return [string match "*$substr*" $txt]
}

# (a) Floating non-cascade INs get connected to nl_const0 and counted:
# d0/ALUMODE[0] has no net object (fresh state: the set-difference of
# the batched scan), d0/A[0]'s net is macro-internal (no leaf OUT pin,
# built state: the net-without-driver branch), d0/A[1] is driven;
# the cascade floats (d0/ACIN[*]) and the OUT pins are not scanned --
# d0/P[0] is a FLOATING NON-CASCADE OUT pin (no net): the scan's
# DIRECTION == IN filter is the only thing keeping it out, so a
# mutant that drops the filter ties it and the set/log assertions
# below fail (mutation T4); d0/ACOUT[0] is a cascade OUT (skipped by
# the regexp either way); the LUT6's unconnected input is out of
# scope (DSP48E2 only).  PINNET covers the driver pin too (g0/G on
# kdrv): the batched scan maps leaf OUT pins back to their nets.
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
    array set ::PINNET {{d0/A[0]} kint {d0/A[1]} kdrv {d0/ACIN[1]} kcasc
                        {g0/G} kdrv}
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
    if {![log_has "dspfloat-scan"]} { error "tie: log lacks the scan line" }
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
    array set ::PINNET {{d0/PCIN[3]} kcasc {d0/A[0]} kdrv {g0/G} kdrv}
    array set ::NETOUT {kcasc {} kdrv {g0/G}}
    nl_fix_dsp_float
    if {[llength $TIED]} { error "cascade: tied $TIED" }
    # The count line ("dspfloat N", nonzero-only) must be absent; the
    # per-run timing line is present.
    if {[log_has "dspfloat "]} { error "cascade: logged a count line" }
    if {![log_has "dspfloat-scan"]} { error "cascade: no scan line" }
    puts OK
}

# (c) A clean design is silent: every non-cascade IN driven (shared
# driver net), one cascade floating, the floating non-cascade OUT pin
# d0/P[0] out of scan (an IN-filter mutant ties it -> the assertion
# below fails), the LUT6's dangling input out of scope -> no connects,
# no count line; the timing line carries ms + nets.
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
    array set ::PINNET {{d0/A[0]} kdrv {d0/A[1]} kdrv {d0/ALUMODE[0]} kdrv
                        {g0/G} kdrv}
    array set ::NETOUT {kdrv {g0/G}}
    nl_fix_dsp_float
    if {[llength $TIED]} { error "clean: tied $TIED" }
    if {[log_has "dspfloat "]} { error "clean: logged a count line" }
    if {![regexp {dspfloat-scan \d+ ms nets=\d+ chunks=\d+} [log_txt]]} {
        error "clean: scan line malformed"
    }
    puts OK
}

# (d) Empty-net pins (fresh state) are caught by the set-difference
# branch; CARRYIN is non-cascade under the CASCADE_PINS regexp (the
# same one count_float.py used) and is tied like any other pin.
proc case_empty {} {
    global TIED
    array set ::CREF {d0 DSP48E2 f0 LUT6}
    array set ::CPINS {d0 {d0/ALUMODE[0] d0/CARRYIN d0/A[1]} f0 {f0/I0}}
    array set ::PDIR {
        {d0/ALUMODE[0]} IN {d0/CARRYIN} IN {d0/A[1]} IN
        {f0/I0} IN         {g0/G} OUT
    }
    array set ::PINNET {{d0/A[1]} kdrv {g0/G} kdrv}
    array set ::NETOUT {kdrv {g0/G}}
    nl_fix_dsp_float
    set want [lsort [list {d0/ALUMODE[0]} {d0/CARRYIN}]]
    if {[lsort $TIED] ne $want} {
        error "empty: got [lsort $TIED] want $want"
    }
    if {![log_has "dspfloat 2"]} { error "empty: log lacks 'dspfloat 2'" }
    puts OK
}

proc log_txt {} {
    global LOGPATH
    set lf [open $LOGPATH r]
    set txt [read $lf]
    close $lf
    return $txt
}

# (e) Scale: 50 DSP48E2 cells x the full IN pin set (169 non-cascade +
# 98 cascade = 267 pins each, ~13.4k pins), every non-cascade IN driven
# on one shared net plus a floating non-cascade OUT pin per cell (the
# IN-filter mutant ties those too).  The stub counts every Vivado
# invocation: the chunked scan costs a fixed bounded-chunk budget
# regardless of the pin count (asserted <= 25; 50 cells put 8,450
# non-cascade names over the 8000-name chunk size, so the timing
# line's chunks= field must show >= 2 -- a chunk-removal mutant
# collapses it to 1 and fails here; the per-pin mutant costs ~3 calls
# per pin and fails on the count).  The small cases cannot see either.
proc case_scale {} {
    global TIED CALLS
    set noncasc {}
    foreach {pre n} {A 30 B 18 C 48 D 27 OPMODE 9 ALUMODE 4 INMODE 5 \
                     CARRYINSEL 3} {
        for {set i 0} {$i < $n} {incr i} { lappend noncasc $pre\[$i\] }
    }
    foreach p {CLK CARRYIN CEA1 CEA2 CEAD CEALUMODE CEB1 CEB2 CEC
               CECARRYIN CECTRL CED CEINMODE CEM CEP RSTA RSTALLCARRYIN
               RSTALUMODE RSTB RSTC RSTCTRL RSTD RSTINMODE RSTM RSTP} {
        lappend noncasc $p
    }
    set casc {}
    foreach {pre n} {ACIN 30 BCIN 18 PCIN 48} {
        for {set i 0} {$i < $n} {incr i} { lappend casc $pre\[$i\] }
    }
    lappend casc CARRYCASCIN MULTSIGNIN
    # Driver cell o0 (LUT6): the only leaf OUT on the shared net kdrv.
    array set ::CREF {o0 LUT6}
    array set ::CPINS {o0 {o0/I0 o0/O}}
    array set ::PDIR {{o0/I0} IN {o0/O} OUT}
    array set ::PINNET {{o0/O} kdrv}
    array set ::NETOUT {kdrv {o0/O}}
    for {set i 0} {$i < 50} {incr i} {
        set d d$i
        set ::CREF($d) DSP48E2
        set cp {}
        foreach p $noncasc {
            set pin $d/$p
            lappend cp $pin
            set ::PDIR($pin) IN
            set ::PINNET($pin) kdrv
        }
        foreach p $casc {
            set pin $d/$p
            lappend cp $pin
            set ::PDIR($pin) IN
        }
        # A floating non-cascade OUT pin (no net): out of scan.
        set ::PDIR($d/P\[0\]) OUT
        lappend cp $d/P\[0\]
        set ::CPINS($d) $cp
    }
    set ::CALLS 0
    nl_fix_dsp_float
    if {[llength $TIED]} { error "scale: tied $TIED (IN filter?)" }
    if {$::CALLS > 25} {
        error "scale: $::CALLS Vivado invocations (> 25): per-pin scan?"
    }
    if {[log_has "dspfloat "]} { error "scale: logged a count line" }
    if {![regexp {dspfloat-scan (\d+) ms nets=(\d+) chunks=(\d+)} \
            [log_txt] - ms nn k]} {
        error "scale: scan line malformed"
    }
    if {$k < 2} { error "scale: chunking not active (chunks=$k)" }
    puts "scale calls=$::CALLS chunks=$k OK"
}

# (e1) Pristine state: DSP cells with pins but NO nets at all -- the
# bulk get_nets comes back empty, the nets-empty guards must skip
# class (b) without calling any command with an empty object argument
# (the strict stub raises 17-161 on those), every non-cascade pin is
# floating (fresh state) and gets tied, and the timing line names the
# anomaly (nets=0 with DSPs present).
proc case_pristine {} {
    global TIED
    array set ::CREF {d0 DSP48E2}
    array set ::CPINS {d0 {d0/A[0] d0/A[1] d0/ALUMODE[0] d0/ACIN[0]}}
    array set ::PDIR {
        {d0/A[0]} IN {d0/A[1]} IN {d0/ALUMODE[0]} IN {d0/ACIN[0]} IN
    }
    # No PINNET, no NETOUT: pristine, nothing is on a net.
    nl_fix_dsp_float
    set want [lsort [list {d0/A[0]} {d0/A[1]} {d0/ALUMODE[0]}]]
    if {[lsort $TIED] ne $want} {
        error "pristine: got [lsort $TIED] want $want"
    }
    if {![log_has "dspfloat 3"]} { error "pristine: log lacks 'dspfloat 3'" }
    if {![regexp {dspfloat-scan \d+ ms nets=0 chunks=\d+ with \d+ DSPs} \
            [log_txt]]} {
        error "pristine: anomaly line malformed"
    }
    puts OK
}

# (e2) Nets exist but have no leaf OUT pins at all: the driven set is
# empty (the leafout->nets query must be skipped, not called with an
# empty object), so every net is driverless and the floating pins of
# those nets get tied (the built-state class, bulk path).
proc case_nodriver {} {
    global TIED
    array set ::CREF {d0 DSP48E2}
    array set ::CPINS {d0 {d0/A[0] d0/A[1]}}
    array set ::PDIR {{d0/A[0]} IN {d0/A[1]} IN}
    array set ::PINNET {{d0/A[0]} kint {d0/A[1]} kint}
    array set ::NETOUT {kint {}}
    nl_fix_dsp_float
    set want [lsort [list {d0/A[0]} {d0/A[1]}]]
    if {[lsort $TIED] ne $want} {
        error "nodriver: got [lsort $TIED] want $want"
    }
    if {![log_has "dspfloat 2"]} { error "nodriver: log lacks 'dspfloat 2'" }
    if {![regexp {dspfloat-scan \d+ ms nets=1 chunks=\d+} \
            [log_txt]]} {
        error "nodriver: scan line malformed"
    }
    puts OK
}

switch -- [lindex $argv 1] {
    tie       { case_tie }
    cascade   { case_cascade }
    clean     { case_clean }
    empty     { case_empty }
    scale     { case_scale }
    pristine  { case_pristine }
    nodriver  { case_nodriver }
    default   { error "unknown case [lindex $argv 1]" }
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
    """(c) A clean design: no connects, no count line (the common path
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


@pytest.mark.skipif(shutil.which('tclsh') is None,
                    reason='tclsh not installed')
def test_safety_net_scale_query_count(tmp_path):
    """(e) ~13.4k IN pins over 50 DSP48E2 cells (over the 8000-name
    chunk size): the chunked scan stays at its fixed bounded-chunk
    cost (<= 25 Vivado invocations, chunks >= 2 asserted in the case);
    the per-pin mutant (~3 calls per pin) and a chunk-removal mutant
    fail here."""
    proc = run_case(tmp_path, 'scale')
    assert proc.returncode == 0, proc.stderr
    assert 'OK' in proc.stdout
    m = re.search(r'scale calls=(\d+)', proc.stdout)
    assert m and int(m.group(1)) <= 25


@pytest.mark.skipif(shutil.which('tclsh') is None,
                    reason='tclsh not installed')
def test_safety_net_pristine_state(tmp_path):
    """(e1) DSP pins but no nets at all: the nets-empty guards skip
    without tripping the stub's 17-161 strictness, every non-cascade
    pin is tied, and the timing line names the nets=0-with-DSPs
    anomaly."""
    proc = run_case(tmp_path, 'pristine')
    assert proc.returncode == 0, proc.stderr
    assert 'OK' in proc.stdout


@pytest.mark.skipif(shutil.which('tclsh') is None,
                    reason='tclsh not installed')
def test_safety_net_nets_without_drivers(tmp_path):
    """(e2) Nets with no leaf OUT pins at all: the empty driven-set
    path ties the IN pins of the driverless nets (built-state class,
    bulk path)."""
    proc = run_case(tmp_path, 'nodriver')
    assert proc.returncode == 0, proc.stderr
    assert 'OK' in proc.stdout


@pytest.mark.skipif(shutil.which('tclsh') is None,
                    reason='tclsh not installed')
def test_safety_net_timing_line(tmp_path):
    """The per-run dspfloat-scan timing line (the F2 measurement the
    pilots collect): ms + nets + chunks fields on a clean run, and no
    dspfloat count line (nonzero-only)."""
    proc = run_case(tmp_path, 'clean')
    assert proc.returncode == 0, proc.stderr
    log = (tmp_path / 'dspfloat_clean.log').read_text()
    assert re.search(r'dspfloat-scan \d+ ms nets=\d+ chunks=\d+', log)
    assert not re.search(r'^dspfloat \d+', log, re.M)