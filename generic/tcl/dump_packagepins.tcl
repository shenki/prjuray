# Copyright 2020-2026 F4PGA Authors
# SPDX-License-Identifier: Apache-2.0
#
# Dump the package pins of a part: for every package pin, the site and
# tile it maps to and the IO bank / pin function (the object-model path
# of fuzzers/005-pins/generate.tcl -- get_sites / get_tiles / BANK /
# PIN_FUNC -- over the in-memory project of the newer dumps, the query
# dump_bonded.tcl already proves on US+ parts).  Pins the object model
# does not map to a site (the 005-pins skip case: the old prjuray-db
# US+ files silently dropped their fabric-GT lanes this way) are
# recorded with a "-" site/tile -- visible instead of dropped; the
# exporter keeps them out of the CSV (both nextpnr consumers would
# crash on a "-" site) and reports them.
#
#   vivado -mode batch -source dump_packagepins.tcl \
#       -tclargs <part> <out.txt>
#
# One run per (device, package): the speed / temperature grade does not
# change the dump (prjxray-db publishes byte-identical package_pins.csv
# files across the grades of a package), so the canonical part of a
# group suffices and its CSV is published into every grade directory.
# Pin dumps are cheap: one device load and ~10^3 object queries, no pip
# walk, no per-site queries beyond the pin -> site direction.
#
# Output: one TSV record per line, TAB separated (generic/python/
# packagepins.py parse() splits on tabs -- keep both sides in sync; the
# tclsh stub harness in tests/test_packagepins_tcl.py checks the
# contract).  "-" marks a missing value; names never contain whitespace
# or tabs:
#   part      <part> <device> <package> <speed>
#             (identity echo: get_property DEVICE / PACKAGE / SPEED)
#   pkgpin    <pin> <site|-> <tile|-> <bank> <pin_function>
#             one per package pin, in Vivado collection order (the
#             exporter re-sorts into the natural pin order); site/tile
#             "-" for pins without a site mapping, bank "-" for an
#             empty BANK result (the old DB's SYSMONE4 rows carried an
#             empty bank field) or a failed property query
#   pkgcensus <part> <total> <mapped> <unmapped>
#             (llength [get_package_pins] ground truth; mapped +
#             unmapped == total)

set part [lindex $argv 0]
set out [lindex $argv 1]

create_project -in_memory -part $part
link_design -part $part
set_param messaging.disableStorage 1

# get_property over a list of objects (one call per property), falling
# back to one query per object when values break the returned list, and
# to "-" for properties a Vivado version does not have (the
# dump_sitetypes.tcl _ds_props helper, batched over the whole pin
# collection -- 005-pins queries the two properties per pin instead).
proc _dp_props {prop objs} {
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

# Emit one record: the fields as a list, joined with tabs (the TSV
# separator packagepins.parse() splits on -- keep both sides in sync).
proc _dp_emit {fp fields} {
    puts $fp [join $fields "\t"]
}

# The flow's missing-value contract: an empty query result is "-".
proc _dp_or_dash {v} {
    if {$v eq ""} { return "-" }
    return $v
}

set fp [open $out w]
_dp_emit $fp [list part $part \
    [get_property DEVICE [get_parts $part]] \
    [get_property PACKAGE [get_parts $part]] \
    [get_property SPEED [get_parts $part]]]

set pins [get_package_pins]
set banks [_dp_props BANK $pins]
set funcs [_dp_props PIN_FUNC $pins]
set n_total [llength $pins]
set n_mapped 0
foreach pin $pins bank $banks func $funcs {
    # The pin -> site direction, per pin (005-pins:24 / dump_bonded.tcl:
    # 13; ~10^3 cheap queries).  A package pin maps to at most one site:
    # more is an object-model anomaly -- keep the first, say so (the
    # record contract is one pkgpin per pin).
    set site [get_sites -quiet -of_objects $pin]
    if {[llength $site] > 1} {
        puts stderr "dump_packagepins: $pin maps to [llength $site] sites, keeping [lindex $site 0]"
        set site [lindex $site 0]
    }
    if {[llength $site] == 0} {
        # The 005-pins skip case, made visible: the exporter excludes
        # the pin from the CSV (consumer contract) and reports it --
        # the old DB's silent GT-lane drop must not be replicated.
        _dp_emit $fp [list pkgpin $pin - - [_dp_or_dash $bank] \
            [_dp_or_dash $func]]
        continue
    }
    set tile [get_tiles -of_objects $site]
    if {$tile eq ""} {
        puts stderr "dump_packagepins: $pin: site $site has no tile"
    }
    _dp_emit $fp [list pkgpin $pin $site [_dp_or_dash $tile] \
        [_dp_or_dash $bank] [_dp_or_dash $func]]
    incr n_mapped
}
_dp_emit $fp [list pkgcensus $part $n_total $n_mapped \
    [expr {$n_total - $n_mapped}]]
close $fp
puts stderr "dump_packagepins: $part: $n_total pins, $n_mapped mapped"