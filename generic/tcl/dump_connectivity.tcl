# Copyright 2020-2026 F4PGA Authors
# SPDX-License-Identifier: Apache-2.0
#
# Dump the connectivity of a part: for sampled tiles of every tile type,
# the wires, the tile PIPs (their UG912 attributes and their src/dst wires
# from the object model), the sites, the site pins (with their node), the
# site PIPs, the package pins (optional) and the nodes that wire the tiles
# together (the inter-tile connectivity source of tileconn.json).
#
#   vivado -mode batch -source dump_connectivity.tcl \
#       -tclargs <part> <out.txt> [type-regex] [max-instances] [package-pins]
#
# type-regex is a Tcl regexp (e.g. '^(INT|CLE|RCLK|BRAM|DSP)'), matched
# against the tile TYPE; max-instances samples up to N tiles per type.
#
# Output: one TSV record per line, TAB separated (generic/python/
# connectivity.py parse() splits on tabs -- keep both sides in sync; the
# tclsh stub harness in tests/test_connectivity_tcl.py checks the
# contract).  "-" marks a missing value; wire / site / pip names never
# contain whitespace or tabs:
#   tile    <tile> <type> <grid_x> <grid_y> <int_x> <int_y>
#   wire    <tile> <wire> <speed_index> <num_uphill_pips> <num_downhill>
#   pip     <tile> <name-without-tile-prefix> <src|-> <dst|-> <is_dir>
#           <is_pseudo> <can_invert> <is_fixed_inv> <is_buf_2_0>
#           <is_buf_2_1> <speed_index> <full pip name>
#   site    <tile> <site> <sitetype> <alternate types|->
#   sitepin <site> <pin> <direction> <node|->
#   sitepip <site> <bel> <from_pin> <to_pin>
#   pkgpin  <site> <package pin>            (only with "package-pins")
#   node    <node> <tile>/<wire> [<tile>/<wire> ...]
#
# get_nodes is expected to work with the in-memory project and
# link_design but no netlist (the fuzzer's jobtiles.tcl used design_mode
# PinPlanning + open_io_design instead); the pilot run confirms it.

set part [lindex $argv 0]
set out [lindex $argv 1]
set type_re [lindex $argv 2]
set max_inst [lindex $argv 3]
set dump_pkg [lindex $argv 4]
if {$type_re eq ""} { set type_re .* }
if {$max_inst eq ""} { set max_inst 1 }

create_project -in_memory -part $part
link_design -part $part
set_param messaging.disableStorage 1

# get_property over a list of objects (one call per property), falling
# back to one query per object when values break the returned list, and
# to "-" for properties a Vivado version does not have.
proc _dc_props {prop objs} {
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

# Short name of an object ("TILE/WIRE" -> "WIRE").
proc _dc_short {tile obj} {
    set n [string length $tile]
    if {[string range $obj 0 $n] eq "$tile/"} {
        return [string range $obj [expr {$n + 1}] end]
    }
    return $obj
}

# Up to max tiles of a type: the first, then evenly spaced ones.
proc _dc_sample {tiles n} {
    set m [llength $tiles]
    if {$m <= $n} { return $tiles }
    set res [list]
    for {set i 0} {$i < $n} {incr i} {
        lappend res [lindex $tiles [expr {int($i * $m / $n)}]]
    }
    return $res
}

# Emit one record: the fields as a list, joined with tabs (the TSV
# separator connectivity.parse() splits on -- keep both sides in sync).
proc _dc_emit {fp fields} {
    puts $fp [join $fields "\t"]
}

# One node record: every wire of the node, as TILE/WIRE names.  Nodes of
# the sampled tiles only (jobnodes.tcl dumps the whole device); GND/VCC
# nodes are dumped as well -- the exporter filters them by name.
proc _dc_node {fp nodes_var node} {
    upvar 1 $nodes_var nodes
    if {[dict exists $nodes $node]} { return }
    dict set nodes $node 1
    set wires [get_wires -quiet -of_objects $node]
    _dc_emit $fp [linsert $wires 0 node $node]
}

set fp [open $out w]
set seen_nodes [dict create]
set done 0

set tiles_by_type [dict create]
foreach tile [get_tiles] {
    set tt [get_property TYPE $tile]
    if {[regexp -- $type_re $tt]} {
        dict lappend tiles_by_type $tt $tile
    }
}

dict for {tt tiles} $tiles_by_type {
    foreach tile [_dc_sample $tiles $max_inst] {
        _dc_emit $fp [list tile $tile \
            [get_property TYPE $tile] \
            [get_property GRID_POINT_X $tile] \
            [get_property GRID_POINT_Y $tile] \
            [get_property INT_TILE_X $tile] \
            [get_property INT_TILE_Y $tile]]

        # Wires (with the optional timing / diagnostics properties).
        set wires [get_wires -quiet -of_objects $tile]
        foreach w $wires si [_dc_props SPEED_INDEX $wires] \
                up [_dc_props NUM_UPHILL_PIPS $wires] \
                down [_dc_props NUM_DOWNHILL_PIPS $wires] {
            _dc_emit $fp [list wire $tile [_dc_short $tile $w] \
                $si $up $down]
        }

        # Tile PIPs.  The src/dst wires come from the object model
        # (get_wires -uphill / -downhill), not from the NAME separators;
        # one Vivado call per pip end is the known hot spot (the chunked
        # run_fuzzer.py split is the mitigation if a die is too slow).
        set pips [get_pips -quiet -of_objects $tile]
        foreach p $pips dir [_dc_props IS_DIRECTIONAL $pips] \
                ps [_dc_props IS_PSEUDO $pips] \
                ci [_dc_props CAN_INVERT $pips] \
                fi [_dc_props IS_FIXED_INVERSION $pips] \
                b20 [_dc_props IS_BUFFERED_2_0 $pips] \
                b21 [_dc_props IS_BUFFERED_2_1 $pips] \
                si [_dc_props SPEED_INDEX $pips] {
            set up [get_wires -quiet -uphill -of_objects $p]
            set dn [get_wires -quiet -downhill -of_objects $p]
            if {$up eq ""} { set up "-" } else { set up [_dc_short $tile [lindex $up 0]] }
            if {$dn eq ""} { set dn "-" } else { set dn [_dc_short $tile [lindex $dn 0]] }
            _dc_emit $fp [list pip $tile [_dc_short $tile $p] \
                $up $dn $dir $ps $ci $fi $b20 $b21 $si $p]
        }

        # Sites, their pins (with node membership) and site PIPs (Stage 3
        # hook), and optionally the package pins (Stage 4 hook).
        set sites [get_sites -quiet -of_objects $tile]
        foreach s $sites st [_dc_props SITE_TYPE $sites] \
                alt [_dc_props ALTERNATE_SITE_TYPES $sites] {
            if {$alt eq ""} { set alt "-" }
            _dc_emit $fp [list site $tile $s $st $alt]
            foreach sp [get_site_pins -quiet -of_objects $s] {
                set nd [get_nodes -quiet -of_objects $sp]
                if {$nd eq ""} { set nd "-" }
                _dc_emit $fp [list sitepin $s \
                    [get_property NAME $sp] \
                    [get_property DIRECTION $sp] $nd]
            }
            foreach spl [get_site_pips -quiet -of_objects $s] {
                # NAME is <site>/<bel>:<...>
                set n [split [get_property NAME $spl] /]
                if {[llength $n] > 1} {
                    set bel [lindex [split [lindex $n 1] {:}] 0]
                } else {
                    set bel "-"
                }
                _dc_emit $fp [list sitepip $s $bel \
                    [get_property FROM_PIN $spl] \
                    [get_property TO_PIN $spl]]
            }
            if {$dump_pkg eq "package-pins"} {
                foreach pp [get_package_pins -quiet -of_objects $s] {
                    _dc_emit $fp [list pkgpin $s $pp]
                }
            }
        }

        # Nodes of the tile's wires, expanded once each.
        foreach w $wires {
            foreach nd [get_nodes -quiet -of_objects $w] {
                _dc_node $fp seen_nodes $nd
            }
        }

        incr done
        if {$done % 100 == 0} {
            puts stderr "dump_connectivity: $done tiles dumped"
        }
    }
}

close $fp