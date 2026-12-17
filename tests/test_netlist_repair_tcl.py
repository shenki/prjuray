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

Object-token stub: the s3 retry proved pin NAME strings do not resolve
for -of_objects on these pins in this Vivado (a chunked name-string
get_nets came back empty for ~190k names and the unguarded scan then
tied 189,787 connected pins).  The stub therefore hands out opaque
"@<name>" object tokens from get_cells/get_pins/get_nets; a raw name
passed to -of_objects does NOT resolve (contributes nothing), so an
object->name regression in the proc fails the tests instead of passing
silently.  get_property also rejects an empty object argument with the
real Vivado error ("Common 17-161 ... 'object'"), so a dropped
empty-collection guard trips it too.  The stub logs every -of_objects
call as "cmd of=<n> obj=<m>"; the scale case asserts obj == on every
call (full object markers).

Covered: (a) floating non-cascade INs (both states) tied and counted
("dspfloat N"); (b) cascade floats untouched; (c) a clean design is
silent (no count line; the per-run "dspfloat-scan <ms> ms nets=<n>
cands=<k>" timing line is present); (d) empty-net pins (fresh state)
caught via the set-difference path; (e) SCALE: 50 DSP48E2 cells x the
full 267-pin IN set (~13.4k pins), clean -- invocation count stays
bounded (<= 25) while the per-pin mutant costs ~3 per pin and fails
here; (e1) PRISTINE: pins but no nets -- guards skip cleanly,
everything non-cascade tied, anomaly named in the timing line; (e2)
NETS WITHOUT LEAF OUT PINS -- the empty driven-set path ties the
driverless nets' IN pins; (e3) SUSPECT: the nets query comes back
empty despite pins existing (stub knob, the s3 regression) -- the
sanity cap (F > max(4096, N/4)) refuses the tie and logs
"dspfloat-suspect F of N"; (e4) CONSTANT-TIED pins whose constant nets
carry NO leaf-visible driver (the s6 pilot discovery: a GND/VCC cell's
driver pin is not returned by get_pins -leaf, so constant nets look
driverless) -- including one RENAMED constant net that only the
COLLECTION-form TYPE query can exclude (probe4 v2: in real Vivado the
NAME-STRING form raises 17-161, which the stub now mirrors) -- the
name/TYPE exclusion keeps them out of the floating classification: no
suspect/count lines, no re-ties, cands=0; (e4b) the name-idiom belt:
when the TYPE query fails (stub knob -- the probe4-v2 failure shape),
ground stays empty and the nl_const0/nl_const1 name idiom alone still
excludes; (e5) BULK UNDER-REPORT (probe4 v2): the stub's driver->nets
bulk mapping drops a driven net (the unresolved in-Vivado mechanism)
-- the per-net leaf-OUT verification must catch it, so only the
genuinely driverless net's pins are tied/counted, and cands counts
PRE-verification.  A floating non-cascade OUT pin
(d0/P[0], no net) in case_tie/case_clean/case_scale pins the query's
DIRECTION == IN filter: a mutant dropping it ties the OUT pin.

Mutation checks: deleting the scan fails the small cases; the per-pin
mutant fails the scale count; removing the sanity cap fails e3;
removing the constant-net exclusion fails e4/e4b; reverting the TYPE
query to the NAME-STRING form fails e4 (the stub raises on names like
real Vivado); removing the per-net verification fails e5; the
object->name mutant fails the scale marker assertion (and the tie-set
assertions of the small cases); removing an empty-collection guard
trips the stub's 17-161 strictness in e1/e3.

Skipped when tclsh is not installed (as in tests/test_connectivity_tcl.py).
"""
import os
import re
import shutil
import subprocess

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TCL = os.path.join(REPO, 'generic', 'tcl', 'netlist.tcl')

# The stub harness: Vivado command stubs over a name-keyed fake DB with
# opaque "@name" object tokens at the command boundary, then the real
# netlist.tcl is sourced, nl_tie_gnd is replaced by a recorder (it
# records the underlying names), and the case named in argv runs.
# argv: <netlist.tcl> <case> <logpath>.
STUB = r'''
# Vivado strictness (the s2/s4 failure): an empty object argument is
# rejected with 17-161.  The proc's guards must keep every call
# non-empty; a dropped guard trips here instead of passing silently.
proc die17161 {} {
    set msg {ERROR: [Common 17-161] Invalid option value ''}
    append msg " specified for 'object'"
    error $msg
}

# -of_objects call log: "cmd of=<n> obj=<m>" -- the scale case
# asserts m == n on every call (objects only).
set ::CLOG [list]
proc logof {cmd objs} {
    set n [llength $objs]
    set k 0
    foreach o $objs {
        if {[string match "@*" $o]} { incr k }
    }
    lappend ::CLOG "$cmd of=$n obj=$k"
}

# e3 knob: 1 makes the nets query come back empty despite pins
# existing -- the s3-retry malfunction shape.
set ::EMPTYNETS 0

# e4b knob: 1 makes every get_property TYPE call fail -- the
# probe4-v2 failure shape (there the NAME-STRING form raised 17-161
# and the proc's catch left ground empty); the name-idiom exclusion
# is the belt that must still hold.
set ::TYPEFAIL 0

# e5 knob: net names the driver->nets bulk mapping omits although
# they ARE driven (probe4 v2: ~46% of the driven nets were missing
# from dseen while per-net queries on exactly those nets found their
# drivers).  Emulates the unresolved in-Vivado under-report; the proc
# must verify candidates per net before flagging.
set ::GNDROP {}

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
        if {$want eq "" || $::CREF($c) eq $want} { lappend res "@$c" }
    }
    return $res
}

# One filter clause at a time: DIRECTION == X, REF_PIN_NAME !~ <re>
# (the in-query cascade filter) or REF_PIN_NAME == <v>; a conjunction
# must satisfy every present clause.
proc pinmatch {pin f} {
    set rp [lindex [split $pin /] end]
    if {$f eq ""} { return 1 }
    if {[regexp {DIRECTION == (\w+)} $f - d]} {
        if {![info exists ::PDIR($pin)] || $::PDIR($pin) ne $d} {
            return 0
        }
    }
    if {[regexp {REF_PIN_NAME !~ (.+)} $f - re]} {
        if {[regexp $re $rp]} { return 0 }
    }
    if {[regexp {REF_PIN_NAME == (\S+)} $f - v]} {
        if {$v ne $rp} { return 0 }
    }
    return 1
}

proc get_pins args {
    incr ::CALLS
    set i [lsearch $args -of_objects]
    if {$i < 0} { return [list] }
    set objs [lindex $args [expr {$i + 1}]]
    if {![llength $objs]} { die17161 }
    logof get_pins $objs
    set leaf [expr {[lsearch $args -leaf] >= 0}]
    set f ""
    set j [lsearch $args -filter]
    if {$j >= 0} { set f [lindex $args [expr {$j + 1}]] }
    set res [list]
    foreach o $objs {
        if {![string match "@*" $o]} {
            # A raw name does not resolve for these objects in this
            # Vivado (the s3-retry evidence): it contributes nothing.
            continue
        }
        set n [string range $o 1 end]
        if {$leaf} {
            # A net: its leaf OUT pins (empty when the only driver is
            # macro-internal).
            if {[info exists ::NETOUT($n)]} {
                foreach p $::NETOUT($n) {
                    if {[pinmatch $p $f]} { lappend res "@$p" }
                }
            }
            continue
        }
        if {[info exists ::CPINS($n)]} {
            # A cell: its pins.
            foreach p $::CPINS($n) {
                if {[pinmatch $p $f]} { lappend res "@$p" }
            }
        } else {
            # A net object: the pins on it (loads + leaf drivers).
            foreach p [array names ::PINNET] {
                if {$::PINNET($p) eq $n && [pinmatch $p $f]} {
                    lappend res "@$p"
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
        logof get_nets $objs
        if {$::EMPTYNETS} { return [list] }
        # The union over the pin tokens (PINNET covers load pins and
        # driver pins alike, so leaf OUT pins map back to nets); raw
        # names do not resolve.
        set res [list]
        foreach o $objs {
            if {![string match "@*" $o]} continue
            set n [string range $o 1 end]
            if {[info exists ::PINNET($n)]} { lappend res "@$::PINNET($n)" }
        }
        set res [lsort -unique $res]
        # e5 emulation: the driver->nets bulk mapping (recognised:
        # every object a leaf driver pin -- the proc's only such call
        # is the dseen source) under-reports: ::GNDROP names driven
        # nets it omits.  The proc must verify per net before
        # flagging.
        if {[llength ::GNDROP] && [llength $objs]} {
            set alldrv 1
            foreach o $objs {
                set n [string range $o 1 end]
                set isdrv 0
                foreach k [array names ::NETOUT] {
                    if {[lsearch -exact $::NETOUT($k) $n] >= 0} {
                        set isdrv 1
                        break
                    }
                }
                if {!$isdrv} { set alldrv 0; break }
            }
            if {$alldrv} {
                set keep [list]
                foreach r $res {
                    set rn [string range $r 1 end]
                    if {[lsearch -exact $::GNDROP $rn] < 0} {
                        lappend keep $r
                    }
                }
                set res $keep
            }
        }
        return $res
    }
    return [list]
}

proc get_property {prop objs} {
    incr ::CALLS
    if {![llength $objs]} { die17161 }
    # probe4 v2: get_property TYPE takes the net COLLECTION; the
    # NAME-STRING form fails in this Vivado (17-161) -- mirrored here
    # so a name-form regression trips the stub instead of passing
    # silently (a stub that accepted both forms left the dead-code
    # defect untested).
    if {$prop eq "TYPE" && [llength $objs]} {
        foreach o $objs {
            if {![string match "@*" $o]} {
                set msg {ERROR: [Common 17-161] Invalid option value}
                append msg " '$o' specified for 'object'"
                error $msg
            }
        }
    }
    set res [list]
    foreach o $objs {
        if {[string match "@*" $o]} { set o [string range $o 1 end] }
        if {$prop eq "REF_PIN_NAME"} {
            lappend res [lindex [split $o /] end]
            continue
        }
        if {$prop eq "NAME"} { lappend res $o; continue }
        if {$prop eq "TYPE"} {
            # Constant nets carry GROUND/POWER (e4, the pilot's
            # constant-net discovery); everything else defaults to
            # SIGNAL.  ::TYPEFAIL forces the probe4-v2 failure shape
            # (e4b: the name-idiom belt case).
            if {$::TYPEFAIL} { die17161 }
            if {[info exists ::NETTYPE($o)]} {
                lappend res $::NETTYPE($o)
            } else {
                lappend res SIGNAL
            }
            continue
        }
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

# The real script, then the tie path replaced by a recorder: it stores
# the underlying names (the token bijection keeps the assertions in
# name form; this test is about WHICH pins the detector finds).
source [lindex $argv 0]
proc nl_tie_gnd {pins} {
    global TIED
    foreach p $pins {
        if {[string match "@*" $p]} { set p [string range $p 1 end] }
        lappend TIED $p
    }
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

proc log_txt {} {
    global LOGPATH
    set lf [open $LOGPATH r]
    set txt [read $lf]
    close $lf
    return $txt
}

# The scale/suspect DB: $count DSP48E2 cells with the full IN pin set
# (169 non-cascade + 98 cascade = 267 pins), the non-cascade INs driven
# on one shared net kdrv (leaf driver o0/O), the cascades and one
# non-cascade OUT pin (P[0], no net) floating.
proc build_dsps {count} {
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
    array set ::CREF {o0 LUT6}
    array set ::CPINS {o0 {o0/I0 o0/O}}
    array set ::PDIR {{o0/I0} IN {o0/O} OUT}
    array set ::PINNET {{o0/O} kdrv}
    array set ::NETOUT {kdrv {o0/O}}
    for {set i 0} {$i < $count} {incr i} {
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
        set ::PDIR($d/P\[0\]) OUT
        lappend cp $d/P\[0\]
        set ::CPINS($d) $cp
    }
}

# (a) Floating non-cascade INs get connected to nl_const0 and counted:
# d0/ALUMODE[0] has no net object (fresh state: the set-difference of
# the scan), d0/A[0]'s net is macro-internal (no leaf OUT pin, built
# state: the net-without-driver branch), d0/A[1] is driven; the cascade
# floats (d0/ACIN[*]) and the OUT pins are not scanned -- d0/P[0] is a
# FLOATING NON-CASCADE OUT pin (no net): the query's DIRECTION == IN
# filter is the only thing keeping it out, so a mutant that drops the
# filter ties it and the assertions below fail (mutation T4).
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
    if {![regexp {dspfloat-scan \d+ ms nets=\d+ cands=\d+} [log_txt]]} {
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

# (e) Scale: 50 DSP48E2 cells x the full IN pin set (~13.4k pins),
# clean.  The stub counts every Vivado invocation: the object-based
# scan costs a constant query budget regardless of the pin count
# (asserted <= 25); the per-pin mutant costs ~3 calls per pin and
# fails here -- the small cases cannot see that.  Every -of_objects
# call must carry full object markers (obj == on): the name-string
# form is the s3-retry failure shape, and the stub resolves only
# objects (names contribute nothing -> nets=0 -> a suspect line, which
# is asserted absent too).
proc case_scale {} {
    global TIED CALLS
    build_dsps 50
    set ::CALLS 0
    nl_fix_dsp_float
    if {[llength $TIED]} { error "scale: tied $TIED (IN filter?)" }
    if {$::CALLS > 25} {
        error "scale: $::CALLS Vivado invocations (> 25): per-pin scan?"
    }
    if {[log_has "dspfloat "]} { error "scale: logged a count line" }
    if {[log_has "dspfloat-suspect"]} { error "scale: suspect logged" }
    if {![regexp {dspfloat-scan \d+ ms nets=\d+ cands=\d+} [log_txt]]} {
        error "scale: scan line malformed"
    }
    foreach e $::CLOG {
        set m [regexp {of=(\d+) obj=(\d+)} $e - n k]
        if {!$m || $n ne $k} {
            error "scale: non-object -of_objects args: $e"
        }
    }
    puts "scale calls=$::CALLS OK"
}

# (e1) Pristine state: DSP cells with pins but NO nets at all -- the
# bulk nets query comes back empty, the nets-empty guards must skip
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
    if {![regexp {dspfloat-scan \d+ ms nets=0 cands=\d+ with \d+ DSPs} \
            [log_txt]]} {
        error "pristine: anomaly line malformed"
    }
    puts OK
}

# (e2) Nets exist but have no leaf OUT pins at all: the driven set is
# empty (the leafout->nets query must be skipped, not called with an
# empty object), so every net is driverless and the floating pins of
# those nets get tied (the built-state class).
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
    if {![regexp {dspfloat-scan \d+ ms nets=1 cands=1} [log_txt]]} {
        error "nodriver: scan line malformed"
    }
    puts OK
}

# (e3) Malfunctioning-scan simulation -- the s3-retry regression: the
# nets query comes back empty despite DSP pins existing (stub knob).
# Every non-cascade pin would "float" (N = 5070 > 4096, so F = N
# exceeds the cap): the sanity cap must refuse the tie, log
# "dspfloat-suspect F of N", and keep the run contract (anomaly-
# marked timing line, no count line).
proc case_suspect {} {
    global TIED
    set ::EMPTYNETS 1
    build_dsps 30
    nl_fix_dsp_float
    if {[llength $TIED]} {
        error "suspect: tied [llength $TIED] pins (cap missing?)"
    }
    if {![regexp {dspfloat-suspect \d+ of \d+} [log_txt]]} {
        error "suspect: no suspect line"
    }
    if {[log_has "dspfloat "]} { error "suspect: logged a count line" }
    if {![regexp {dspfloat-scan \d+ ms nets=0 cands=\d+ with \d+ DSPs} \
            [log_txt]]} {
        error "suspect: anomaly line malformed"
    }
    puts OK
}

# (e4) Constant-tied pins: the stub's constant nets carry NO leaf OUT
# driver -- the real-Vivado discovery (a GND/VCC cell's driver pin is
# not returned by get_pins -leaf, so constant nets look "driverless"
# to the leaf test; the s6 scan flagged ~36.5k tied pins this way).
# kconst2 is the RENAMED/merged constant net (probe4 v2: any rename
# or merge defeats the name idiom) -- only the COLLECTION-form TYPE
# query excludes it (the stub's NAME-STRING form raises 17-161 like
# real Vivado).  The exclusion (name idiom + GROUND/POWER TYPE) must
# keep them out of the floating classification: no suspect line, no
# count line, no re-ties, no candidates (cands=0).  Mutants:
# reverting the TYPE query to the name form fails here (kconst2
# ties), as does removing the constant-net exclusion.
proc case_constnets {} {
    global TIED
    array set ::CREF {d0 DSP48E2}
    array set ::CPINS {
        d0 {d0/A[0] d0/A[1] d0/A[2] d0/ALUMODE[0] d0/ACIN[0]}
    }
    array set ::PDIR {
        {d0/A[0]} IN {d0/A[1]} IN {d0/A[2]} IN {d0/ALUMODE[0]} IN
        {d0/ACIN[0]} IN
    }
    array set ::PINNET {{d0/A[0]} nl_const0 {d0/A[1]} nl_const1
                        {d0/A[2]} kconst2 {d0/ALUMODE[0]} nl_const0}
    # No NETOUT entries: the constant nets' driver pins are not
    # leaf-visible (the pilot's discovery).
    array set ::NETTYPE {nl_const0 GROUND nl_const1 POWER kconst2 GROUND}
    nl_fix_dsp_float
    if {[llength $TIED]} {
        error "constnets: tied $TIED (constant-net exclusion missing?)"
    }
    if {[log_has "dspfloat "]} { error "constnets: logged a count line" }
    if {[log_has "dspfloat-suspect"]} { error "constnets: suspect logged" }
    if {![regexp {dspfloat-scan \d+ ms nets=3 cands=0} [log_txt]]} {
        error "constnets: scan line malformed"
    }
    puts OK
}

# (e4b) The name-idiom belt (the probe4-v2 failure shape): when the
# TYPE query fails (stub knob -- in real Vivado the NAME-STRING form
# raised 17-161), ground stays empty and the nl_const0/nl_const1
# name idiom alone must still exclude: no tie, no candidates.  A
# mutant removing the name idiom fails here (the collection form
# cannot be exercised while the query fails).
proc case_constbelt {} {
    global TIED
    array set ::CREF {d0 DSP48E2}
    array set ::CPINS {
        d0 {d0/A[0] d0/A[1] d0/ALUMODE[0] d0/ACIN[0]}
    }
    array set ::PDIR {
        {d0/A[0]} IN {d0/A[1]} IN {d0/ALUMODE[0]} IN {d0/ACIN[0]} IN
    }
    array set ::PINNET {{d0/A[0]} nl_const0 {d0/A[1]} nl_const1
                        {d0/ALUMODE[0]} nl_const0}
    # No NETTYPE, no NETOUT: with the query failing, only the name
    # idiom can do the excluding.
    set ::TYPEFAIL 1
    nl_fix_dsp_float
    if {[llength $TIED]} {
        error "constbelt: tied $TIED (name-idiom exclusion missing?)"
    }
    if {[log_has "dspfloat "]} { error "constbelt: logged a count line" }
    if {[log_has "dspfloat-suspect"]} { error "constbelt: suspect logged" }
    if {![regexp {dspfloat-scan \d+ ms nets=2 cands=0} [log_txt]]} {
        error "constbelt: scan line malformed"
    }
    puts OK
}

# (e5) Bulk under-report emulation (probe4 v2): k2 IS driven (its
# leaf OUT pin exists and the per-net query finds it) but the stub's
# driver->nets bulk mapping drops it from dseen -- the unresolved
# in-Vivado mechanism, emulated with the GNDROP knob.  The per-net
# leaf-OUT verification must catch it: only the genuinely driverless
# net (kint) contributes its IN pins; cands counts PRE-verification
# (k2 + kint).  Removing the verification ties k2's pins and fails
# here.
proc case_bulkunder {} {
    global TIED
    array set ::CREF {d0 DSP48E2 f0 LUT6 g0 LUT6}
    array set ::CPINS {
        d0 {d0/A[0] d0/A[1] d0/A[2]} f0 {f0/I0} g0 {g0/I0}
    }
    array set ::PDIR {
        {d0/A[0]} IN {d0/A[1]} IN {d0/A[2]} IN {f0/I0} IN
        {g0/I0} IN {f0/O} OUT {g0/O} OUT
    }
    array set ::PINNET {{d0/A[0]} k1 {d0/A[1]} k2 {d0/A[2]} kint
                        {f0/I0} k1 {g0/I0} k2 {f0/O} k1 {g0/O} k2}
    array set ::NETOUT {k1 {f0/O} k2 {g0/O} kint {}}
    set ::GNDROP {k2}
    nl_fix_dsp_float
    set want [lsort [list {d0/A[2]}]]
    if {[lsort $TIED] ne $want} {
        error "bulkunder: got [lsort $TIED] want $want (verification missing?)"
    }
    if {![log_has "dspfloat 1"]} { error "bulkunder: log lacks 'dspfloat 1'" }
    if {[log_has "dspfloat-suspect"]} { error "bulkunder: suspect logged" }
    if {![regexp {dspfloat-scan \d+ ms nets=3 cands=2} [log_txt]]} {
        error "bulkunder: scan line malformed"
    }
    puts OK
}

switch -- [lindex $argv 1] {
    tie        { case_tie }
    cascade    { case_cascade }
    clean      { case_clean }
    empty      { case_empty }
    scale      { case_scale }
    pristine   { case_pristine }
    nodriver   { case_nodriver }
    suspect    { case_suspect }
    constnets  { case_constnets }
    constbelt  { case_constbelt }
    bulkunder  { case_bulkunder }
    default    { error "unknown case [lindex $argv 1]" }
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
    """(e) ~13.4k IN pins over 50 DSP48E2 cells: the object-based scan
    stays at its constant query budget (<= 25 Vivado invocations,
    asserted in the case) and every -of_objects call carries full
    object markers; the per-pin mutant (~3 calls per pin) and an
    object->name regression fail here."""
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
    path ties the IN pins of the driverless nets (built-state class)."""
    proc = run_case(tmp_path, 'nodriver')
    assert proc.returncode == 0, proc.stderr
    assert 'OK' in proc.stdout


@pytest.mark.skipif(shutil.which('tclsh') is None,
                    reason='tclsh not installed')
def test_safety_net_suspect_cap(tmp_path):
    """(e3) The s3-retry regression (nets query empty despite pins):
    the sanity cap refuses the tie (F = N > max(4096, N/4)) and logs
    dspfloat-suspect instead of corrupting a healthy netlist."""
    proc = run_case(tmp_path, 'suspect')
    assert proc.returncode == 0, proc.stderr
    assert 'OK' in proc.stdout


@pytest.mark.skipif(shutil.which('tclsh') is None,
                    reason='tclsh not installed')
def test_safety_net_constant_nets_not_floating(tmp_path):
    """(e4) Constant-tied pins whose constant nets carry no
    leaf-visible driver (the s6 pilot discovery: GND/VCC driver pins
    are not returned by -leaf) must not classify as floating -- no
    suspect/count lines, no re-ties, cands=0.  Includes a RENAMED
    constant net that only the COLLECTION-form TYPE query excludes
    (the stub's NAME-STRING form raises 17-161 like real Vivado)."""
    proc = run_case(tmp_path, 'constnets')
    assert proc.returncode == 0, proc.stderr
    assert 'OK' in proc.stdout


@pytest.mark.skipif(shutil.which('tclsh') is None,
                    reason='tclsh not installed')
def test_safety_net_type_failure_name_idiom_belt(tmp_path):
    """(e4b) The probe4-v2 failure shape: when the TYPE query fails,
    ground stays empty and the nl_const0/nl_const1 name idiom alone
    must still exclude the constant nets (no tie, no candidates)."""
    proc = run_case(tmp_path, 'constbelt')
    assert proc.returncode == 0, proc.stderr
    assert 'OK' in proc.stdout


@pytest.mark.skipif(shutil.which('tclsh') is None,
                    reason='tclsh not installed')
def test_safety_net_bulk_underreport_verified(tmp_path):
    """(e5) The probe4-v2 bulk under-report: the driver->nets mapping
    drops a driven net although per-net queries find its driver; the
    per-net leaf-OUT verification must catch it -- only the genuinely
    driverless net's pins are tied/counted, and cands counts
    pre-verification."""
    proc = run_case(tmp_path, 'bulkunder')
    assert proc.returncode == 0, proc.stderr
    assert 'OK' in proc.stdout


@pytest.mark.skipif(shutil.which('tclsh') is None,
                    reason='tclsh not installed')
def test_safety_net_timing_line(tmp_path):
    """The per-run dspfloat-scan timing line (the F2 measurement the
    pilots collect): ms + nets + cands fields on a clean run, and no
    dspfloat count line (nonzero-only)."""
    proc = run_case(tmp_path, 'clean')
    assert proc.returncode == 0, proc.stderr
    log = (tmp_path / 'dspfloat_clean.log').read_text()
    assert re.search(r'dspfloat-scan \d+ ms nets=\d+ cands=\d+', log)
    assert not re.search(r'^dspfloat \d+', log, re.M)