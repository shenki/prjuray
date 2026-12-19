# Copyright 2020-2026 F4PGA Authors
# SPDX-License-Identifier: Apache-2.0
#
# Bitstream option fuzzing: one small routed design, many bitstreams written
# with random BITSTREAM.* option values.  Used to document the configuration
# registers (and any frame bits the options change).
#   vivado -mode batch -source regfuzz.tcl -tclargs <part> <count> <seed> [mode] [shard]
# Writes r<N>.bit and r<N>.opts ("<property> <value>" lines, all options).
# mode: "random" (default) writes <count> runs with a random 40% subset of
#   options changed; "isolate" writes one run per (option, value!=default)
#   pair with everything else at its default -- clean single-option
#   attribution for optionbits.py (count is unused).  Optional shard "i/n"
#   (1-based i) splits the pair list round-robin across n parallel runs.
set part [lindex $argv 0]
set count [lindex $argv 1]
expr {srand([lindex $argv 2])}
set mode [lindex $argv 3]
if {$mode eq ""} { set mode random }
set shard [lindex $argv 4]
create_project -in_memory -part $part
link_design -part $part
create_cell -reference FDRE f0
create_cell -reference LUT1 l0
set_property INIT 2'h1 [get_cells l0]
create_cell -reference GND g0
create_cell -reference VCC v0
create_net gn; create_net vn; create_net q0; create_net d0
connect_net -net gn -objects [list [get_pins g0/G] [get_pins f0/C] [get_pins f0/R]]
connect_net -net vn -objects [list [get_pins v0/P] [get_pins f0/CE]]
connect_net -net q0 -objects [list [get_pins f0/Q] [get_pins l0/I0]]
connect_net -net d0 -objects [list [get_pins l0/O] [get_pins f0/D]]
place_design
route_design
foreach d [get_drc_checks] { catch {set_property SEVERITY Warning $d} }

# Options and their legal values.
set design [current_design]
set opts [dict create]
foreach p [list_property $design BITSTREAM.*] {
    if {[catch {set vals [list_property_value $p $design]}]} continue
    if {[llength $vals] < 2} continue
    # Options that change the file format rather than the configuration.
    if {[regexp {EXTMASTERCCLK_EN|ENCRYPT|KEY|HKEY|AUTHENTICATION|RSA|STARTKEY|COMPRESS|READBACK|DEBUGBITSTREAM|PERFRAMECRC|BITSTREAM.GENERAL.PERSIST|SEU|RS_PINS|ENCRYPTKEYSELECT|EFUSE|OBFUSCATE} $p]} continue
    dict set opts $p $vals
}
set fp [open options.txt w]
dict for {p vals} $opts { puts $fp "$p [join $vals |]" }
close $fp

set defaults [dict create]
dict for {p vals} $opts { dict set defaults $p [get_property $p $design] }

# Reset semantics (live-experimented, 2026-12-19): get_property reads
# '' for a never-set property, set_property with an empty value errors,
# and reset_property EMPTIES the property -- bitgen then writes with the
# tool's true defaults without updating the design.  The old reset loop
# (set-to-captured-default) therefore failed silently for every option
# (captures were empty) and each pair-set option stuck at its value for
# the session (observed: BPI_1ST_READ_CYCLE stuck at 4 in 151 of 154
# isolation runs).  reset_property-all is the correct isolation reset;
# with empty captured defaults every value of every option becomes a
# pair (the default-value run acts as the negative control).

# Combination guards bitgen rejects, shared by both modes.
proc apply_guards {design opts} {
    if {[dict exists $opts BITSTREAM.STARTUP.STARTUPCLK] && [get_property BITSTREAM.STARTUP.STARTUPCLK $design] eq "USERCLK"} {
        set_property BITSTREAM.STARTUP.STARTUPCLK CCLK $design
    }
    if {[dict exists $opts BITSTREAM.CONFIG.SPI_BUSWIDTH] && [get_property BITSTREAM.CONFIG.SPI_BUSWIDTH $design] eq "NONE"} {
        catch {reset_property BITSTREAM.CONFIG.SPI_32BIT_ADDR $design}
    }
}

# Filesystem-safe name for an option or value.
proc sanitize {s} { string map {. _ / _ - _} $s }

if {$mode eq "isolate"} {
    set si 0
    set sn 1
    if {$shard ne ""} {
        if {![regexp {^([0-9]+)/([0-9]+)$} $shard -> si sn] || $sn < 1} {
            puts "error: bad shard '$shard' (want i/n, 1<=i<=n, n>=1)"
            exit 1
        }
        incr si -1
    }
    set pairs [list]
    dict for {p vals} $opts {
        set d [dict get $defaults $p]
        foreach v $vals {
            if {$v ne $d} { lappend pairs [list $p $v] }
        }
    }
    set pairs [lsort $pairs]
    set i 0
    foreach pr $pairs {
        if {$i % $sn == $si} {
            lassign $pr p v
            # Empty every option: bitgen writes true defaults, and the
            # pair below is the ONLY deviation.
            dict for {q w} $defaults { catch {reset_property $q $design} }
            catch {set_property $p $v $design}
            apply_guards $design $opts
            set base r_[sanitize $p]_[sanitize $v]
            set fp [open $base.opts w]
            dict for {q vals2} $opts { puts $fp "$q [get_property $q $design]" }
            close $fp
            if {[catch {write_bitstream -force $base.bit} e]} {
                file delete -force $base.opts
            }
        }
        incr i
    }
} else {
    for {set i 0} {$i < $count} {incr i} {
        # Empty every option, then randomise a random subset.
        dict for {p v} $defaults { catch {reset_property $p $design} }
        dict for {p vals} $opts {
            if {rand() < 0.4} {
                set v [lindex $vals [expr {int(rand() * [llength $vals])}]]
                catch {set_property $p $v $design}
            }
        }
        # Combinations bitgen rejects.
        apply_guards $design $opts
        set fp [open r$i.opts w]
        dict for {p vals} $opts { puts $fp "$p [get_property $p $design]" }
        close $fp
        if {[catch {write_bitstream -force r$i.bit} e]} {
            file delete -force r$i.opts
        }
    }
}
