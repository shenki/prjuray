# Copyright 2020-2026 F4PGA Authors
# SPDX-License-Identifier: Apache-2.0
#
# Dump the BEL / site-type definitions of a part: for every site type
# (and every alternate site type, dumped as its own type by switching one
# instance with set_property MANUAL_ROUTING -- the dump_types.tcl pattern,
# including its catch failure path) up to max-instances instances, the
# site pins (with direction), the site PIPs, the BELs (TYPE, IS_ROUTING)
# and the BEL CONFIG.* properties (default + VALUES).  Site structure is
# type-invariant, so generic/python/sitetypes.py reduces the instances to
# the prototype it exports as site_type_<TYPE>.json (prjxray-db schema +
# the additive bels field).
#
#   vivado -mode batch -source dump_sitetypes.tcl \
#       -tclargs <part> <out.txt> [max-instances]
#
# max-instances samples up to N instances per type (default 2: the
# invariance gate G3-1 needs at least 2).  Site dumps are cheap: no tile
# walk, no per-pip wire queries (get_sites covers the device).
#
# Output: one TSV record per line, TAB separated (generic/python/
# sitetypes.py parse() splits on tabs -- keep both sides in sync; the
# tclsh stub harness in tests/test_sitetypes_tcl.py checks the
# contract).  "-" marks a missing value; names never contain whitespace
# or tabs:
#   sitetype     <type> <alternate types|-> <device-instance-count>
#                [<switch-failures>]
#                (device-instance-count: every site of the type in the
#                device, not the dumped sample; -1: an alternate-type
#                dump whose MANUAL_ROUTING switch failed on every
#                sampled instance -- reported, no site_type file for
#                that type; switch-failures: sampled instances whose
#                set_property MANUAL_ROUTING was rejected while others
#                dumped -- the partial-failure path, spec Q13)
#   sitetypeinst <type> <instance-site>
#   sitepin      <type> <instance> <pin> <direction>
#   sitepip      <type> <instance> <bel> <from_pin> <to_pin>
#                (bel from the SITE_PIP NAME <site>/<bel>:<pin>)
#   bel          <type> <instance> <bel> <beltype> <is_routing>
#   belpin       <type> <instance> <bel> <pin>
#                (get_bel_pins of the BEL; validates the site-pip
#                endpoints, spec 4.2)
#   belcfg       <type> <instance> <bel> <cfgname> <default> <values>
#                (whitespace inside default / VALUES collapsed to ",")
#
# A partially failed alternate dump (some sampled instances switchable,
# some not) is carried in the sitetype record and reported on stderr.

set part [lindex $argv 0]
set out [lindex $argv 1]
set max_inst [lindex $argv 2]
if {$max_inst eq ""} { set max_inst 2 }

create_project -in_memory -part $part
link_design -part $part
set_param messaging.disableStorage 1

# get_property over a list of objects (one call per property), falling
# back to one query per object when values break the returned list, and
# to "-" for properties a Vivado version does not have (the
# dump_connectivity.tcl _dc_props helper).
proc _ds_props {prop objs} {
    if {[llength $objs] == 0} { return [list] }
    if {![catch {get_property $prop $objs} vals]
            && [llength $vals] == [llength $objs]} {
        return $vals
    }
    set vals [list]
    foreach o $objs {
        if {[catch {get_property $prop $o} v]} { set v "-" }
        lappend vals $v
    }
    return $vals
}

# Up to max objects of a type: the first, then evenly spaced ones (the
# dump_connectivity.tcl _dc_sample helper).
proc _ds_sample {objs n} {
    set m [llength $objs]
    if {$m <= $n} { return $objs }
    set res [list]
    for {set i 0} {$i < $n} {incr i} {
        lappend res [lindex $objs [expr {int($i * $m / $n)}]]
    }
    return $res
}

# Emit one record: the fields as a list, joined with tabs (the TSV
# separator sitetypes.parse() splits on -- keep both sides in sync).
proc _ds_emit {fp fields} {
    puts $fp [join $fields "\t"]
}

# Flatten a BEL CONFIG value / VALUES / ALTERNATE_SITE_TYPES result to
# one comma-joined TSV field: get_property command substitutions can
# hand back a (possibly braced) list, and a one-element list's join
# returns the element brace-stripped, so join + map handles every shape
# (braced list, bare list, plain string).  Enumerated values never
# contain whitespace themselves -- the raw separator is the space.
proc _ds_flat {v} {
    return [string map [list " " "," "\t" ","] [join $v ","]]
}

set fp [open $out w]

# Pass 1: walk the device once, group the sites by their SITE_TYPE and
# note the ALTERNATE_SITE_TYPES of every instance (the dump_types.tcl
# :26-31 pattern, over the whole device instead of the tile examples).
# Both properties are batched over the full get_sites collection (the
# _ds_props helper), not queried per site -- xcku3p has >10^5 sites.
set sites_by_type [dict create]
set alts_seen [dict create]      ;# type -> {alternate type atoms}
set alt_instances [dict create]  ;# alternate type -> {sites carrying it}
set all_sites [get_sites]
foreach s $all_sites st [_ds_props SITE_TYPE $all_sites] \
        alt [_ds_props ALTERNATE_SITE_TYPES $all_sites] {
    dict lappend sites_by_type $st $s
    foreach a [split [_ds_flat $alt] ,] {
        # Atoms, so the summary dedups per type, not per comma-joined
        # string; the empty branch is the dominant case (most site
        # types have no alternates).
        if {$a ne ""} {
            dict lappend alts_seen $st $a
            dict lappend alt_instances $a $s
        }
    }
}

# Pass 2: every type -- primaries plus alternates, each dumped as its own
# type (alternate types are distinct SITE_TYPE values, spec Q12) -- from
# up to max-instances sampled instances.
set all_types [lsort -unique \
    [concat [dict keys $sites_by_type] [dict keys $alt_instances]]]
set done 0
foreach st $all_types {
    if {[dict exists $sites_by_type $st]} {
        set sites [dict get $sites_by_type $st]
        set alts {}
        if {[dict exists $alts_seen $st]} {
            # Dedup per atom, preserving first-seen order.
            set seen [dict create]
            foreach a [dict get $alts_seen $st] { dict set seen $a 1 }
            set alts [dict keys $seen]
        }
    } else {
        # Alternate-only type: it has no primaries of its own, and an
        # alternate does not carry its own ALTERNATE_SITE_TYPES list
        # (the property belongs to the site's current type), so alts
        # stays empty -- the asymmetry with the primary branch is
        # intended (spec Q12).
        set sites [dict get $alt_instances $st]
        set alts {}
    }
    set n_dumped 0
    set n_failed 0
    foreach s [_ds_sample $sites $max_inst] {
        set switched 0
        if {[get_property SITE_TYPE $s] ne $st} {
            if {[catch {set_property MANUAL_ROUTING $st $s} e]} {
                puts stderr "dump_sitetypes: cannot switch $s to $st: $e"
                incr n_failed
                continue
            }
            set switched 1
        }
        _ds_emit $fp [list sitetypeinst $st $s]
        incr n_dumped
        # Site pins (direction; no node -- structural only, the timing
        # boundary of spec 2.4).
        set pins [get_site_pins -quiet -of_objects $s]
        foreach sp $pins nm [_ds_props NAME $pins] \
                dir [_ds_props DIRECTION $pins] {
            _ds_emit $fp [list sitepin $st $s $nm $dir]
        }
        # Site PIPs; NAME is <site>/<bel>:<pin> (the SITE_PIP NAME
        # splitting of dump_connectivity.tcl:167-173).
        set pips [get_site_pips -quiet -of_objects $s]
        foreach spl $pips nm [_ds_props NAME $pips] \
                fromp [_ds_props FROM_PIN $pips] \
                top [_ds_props TO_PIN $pips] {
            set n [split $nm /]
            if {[llength $n] > 1} {
                set bel [lindex [split [lindex $n 1] {:}] 0]
            } else {
                set bel "-"
            }
            _ds_emit $fp [list sitepip $st $s $bel $fromp $top]
        }
        # BELs, including the routing BELs (the dump_types.tcl:44 query,
        # so the G3-2 census against the nbels of that dump matches).
        set bels [get_bels -quiet -include_routing_bels -of_objects $s]
        foreach b $bels bt [_ds_props TYPE $bels] \
                ir [_ds_props IS_ROUTING $bels] {
            set bn [lindex [split $b /] end]
            _ds_emit $fp [list bel $st $s $bn $bt $ir]
            # BEL pins (get_bel_pins -of_objects -- the dump_features.tcl
            # :444 / 007-timing runme.tcl:91 query); the pin name is the
            # last NAME component.  sitetypes.validate_type checks the
            # site-pip endpoints against this inventory (spec 4.2).
            foreach bp [get_bel_pins -quiet -of_objects $b] {
                _ds_emit $fp [list belpin $st $s $bn \
                    [lindex [split $bp /] end]]
            }
            foreach p [list_property $b CONFIG.*] {
                if {[string match *.VALUES $p] || [string match *.DEFAULT $p]} {
                    continue
                }
                set name [string range $p 7 end]
                # A property may have no VALUES / DEFAULT entry (the
                # dump_types.tcl queries assume they exist; catch keeps
                # the dump alive, "-" for the missing one).
                if {[catch {get_property $p.DEFAULT $b} def]} {
                    set def "-"
                }
                if {[catch {get_property $p.VALUES $b} vals]} {
                    set vals "-"
                }
                _ds_emit $fp [list belcfg $st $s $bn $name [_ds_flat $def] \
                    [_ds_flat $vals]]
            }
        }
        if {$switched} { catch {reset_property MANUAL_ROUTING $s} }
    }
    # Summary record (after the dump: the failure paths need the dump
    # outcome).  Spec Q13: a failed alternate type stays visible, it is
    # never silently dropped -- fully failed as count -1, partially via
    # the switch-failures field.
    if {$n_dumped == 0} {
        _ds_emit $fp [list sitetype $st - -1 $n_failed]
    } else {
        set alttxt [expr {[llength $alts] ? [join $alts ","] : "-"}]
        _ds_emit $fp [list sitetype $st $alttxt [llength $sites] \
            $n_failed]
    }
    if {$n_failed > 0} {
        # One string: puts takes at most channelId + string.
        puts stderr "dump_sitetypes: $st: $n_failed of up to $max_inst instances could not be switched"
    }
    incr done
    if {$done % 10 == 0} {
        puts stderr "dump_sitetypes: $done site types dumped"
    }
}

close $fp