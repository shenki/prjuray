#!/usr/bin/env python3
# Copyright 2020-2026 F4PGA Authors
# SPDX-License-Identifier: Apache-2.0
"""The regfuzz.tcl per-option isolation mode contract test, without
Vivado.

Runs the real TCL under tclsh with stubbed Vivado commands over a fake
BITSTREAM.* option world (five options, including one the script's own
format-changing exclusion regex must drop and one single-value option the
llength filter must drop).  The isolation mode writes one run per
(option, value != default) pair with every other option restored to its
default -- the clean single-option attribution input for optionbits.py.

Covered: (a) isolate writes exactly one .bit/.opts pair per non-default
(option, value), names sanitized (dots/slashes/dashes -> underscores),
each .opts carrying every option and each .bit's recorded state showing
at most one deviation from the defaults (defaults restored between runs,
no bleed-over); (b) the two combination guards fire in isolate mode
exactly as in random mode: STARTUPCLK=USERCLK is forced back to CCLK
(the recorded state shows CCLK), and SPI_BUSWIDTH=NONE leaves
SPI_32BIT_ADDR reset to its default; (c) sharding: i/n splits the sorted
pair list round-robin (1-based i), the three shards of 2/3-style runs are
pairwise disjoint and their union is the full pair set; (d) a malformed
shard exits non-zero with the error message; (e) a failed write_bitstream
deletes that run's .opts and leaves the other runs intact; (f) random
mode is unchanged by the refactor: <count> runs, "<property> <value>"
.opts lines, and the seeded RNG makes two fresh runs byte-identical.

Mutation checks: dropping the per-run default-restore loop bleeds state
into the next run (case a fails); dropping the shard filter makes every
shard write every pair (case c fails); dropping the guards leaves
USERCLK recorded (case b fails); dropping the .opts deletion on write
failure leaves the orphan (case e fails); dropping sanitize leaves dots
in filenames (case a's name assertions fail).

Skipped when tclsh is not installed (as in tests/test_netlist_repair_tcl.py).
"""
import os
import shutil
import subprocess

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TCL = os.path.join(REPO, 'generic', 'tcl', 'regfuzz.tcl')

# Pairs the script should isolate for the fake world (sorted):
#   SPI_32BIT_ADDR YES, SPI_BUSWIDTH NONE, SPI_BUSWIDTH x1,
#   SPI_FALL_EDGE TRUE, STARTUPCLK USERCLK (guard-forced to CCLK).
PAIRS = [
    ('BITSTREAM.CONFIG.SPI_32BIT_ADDR', 'YES'),
    ('BITSTREAM.CONFIG.SPI_BUSWIDTH', 'NONE'),
    ('BITSTREAM.CONFIG.SPI_BUSWIDTH', 'x1'),
    ('BITSTREAM.CONFIG.SPI_FALL_EDGE', 'TRUE'),
    ('BITSTREAM.STARTUP.STARTUPCLK', 'USERCLK'),
]
DEFS = {
    'BITSTREAM.CONFIG.SPI_32BIT_ADDR': 'NO',
    'BITSTREAM.CONFIG.SPI_BUSWIDTH': 'x4',
    'BITSTREAM.CONFIG.SPI_FALL_EDGE': 'FALSE',
    'BITSTREAM.STARTUP.STARTUPCLK': 'CCLK',
}
SURVIVING = sorted(DEFS)

STUB = r'''
# Fake property world.  OPTVALS/DEFS include one option the script's
# exclusion regex must drop (DEBUGBITSTREAM) and one single-value option
# the llength filter must drop (DONE.PIPE).
set ::OPTVALS [dict create \
    BITSTREAM.CONFIG.SPI_32BIT_ADDR [list NO YES] \
    BITSTREAM.CONFIG.SPI_BUSWIDTH [list NONE x1 x4] \
    BITSTREAM.CONFIG.SPI_FALL_EDGE [list FALSE TRUE] \
    BITSTREAM.STARTUP.STARTUPCLK [list CCLK USERCLK] \
    BITSTREAM.GENERAL.DEBUGBITSTREAM [list FALSE TRUE] \
    BITSTREAM.DONE.PIPE [list NONE]]
set ::DEFS [dict create \
    BITSTREAM.CONFIG.SPI_32BIT_ADDR NO \
    BITSTREAM.CONFIG.SPI_BUSWIDTH x4 \
    BITSTREAM.CONFIG.SPI_FALL_EDGE FALSE \
    BITSTREAM.STARTUP.STARTUPCLK CCLK \
    BITSTREAM.GENERAL.DEBUGBITSTREAM FALSE \
    BITSTREAM.DONE.PIPE NONE]
array set ::PROPS {}

proc get_property {p {d design}} {
    if {[info exists ::PROPS($p)]} { return $::PROPS($p) }
    if {[dict exists $::DEFS $p]} { return [dict get $::DEFS $p] }
    return ""
}
proc set_property {args} {
    if {[lindex $args 0] eq "SEVERITY"} { return }
    set ::PROPS([lindex $args 0]) [lindex $args 1]
    return
}
proc reset_property {p {d design}} {
    unset -nocomplain ::PROPS($p)
    return
}
proc list_property {d pattern} {
    set out [list]
    dict for {k v} $::OPTVALS {
        if {[string match $pattern $k]} { lappend out $k }
    }
    return [lsort $out]
}
proc list_property_value {p d} {
    if {![dict exists $::OPTVALS $p]} {
        error "no property $p"
    }
    return [dict get $::OPTVALS $p]
}
proc current_design {} { return DESIGN }
proc create_project {args} { return PROJ }
proc link_design {args} { return }
proc create_cell {args} { return CELL }
proc create_net {args} { return NET }
proc get_cells {args} { return [list @c0 @c1] }
proc get_pins {args} { return [list @p0 @p1 @p2] }
proc connect_net {args} { return }
proc place_design {} { return }
proc route_design {} { return }
proc get_drc_checks {} { return [list DRC1 DRC2] }

# write_bitstream records the current world (one "prop=value" line per
# fuzzed option) so the tests can assert the per-run state; ::WBFAIL is
# a glob matched against the file tail to simulate a rejected write.
set ::WBFAIL ""
proc write_bitstream {args} {
    set f [lindex $args end]
    if {$::WBFAIL ne "" && [string match $::WBFAIL [file tail $f]]} {
        error "simulated bitgen rejection"
    }
    set fp [open $f w]
    foreach p [lsort [dict keys $::OPTVALS]] {
        puts $fp "$p=[get_property $p]"
    }
    close $fp
    return
}

# argv: <regfuzz.tcl> <case> <logpath>; per-case regfuzz argv below.
set ::TCLF [lindex $argv 0]
set ::CASE [lindex $argv 1]

switch -- $::CASE {
    isolate {
        set argv [list testpart 0 7 isolate ""]
        source $::TCLF
    }
    shard1 {
        set argv [list testpart 0 7 isolate 1/3]
        source $::TCLF
    }
    shard2 {
        set argv [list testpart 0 7 isolate 2/3]
        source $::TCLF
    }
    shard3 {
        set argv [list testpart 0 7 isolate 3/3]
        source $::TCLF
    }
    badshard {
        set argv [list testpart 0 7 isolate x/y]
        source $::TCLF
    }
    wbfail {
        set ::WBFAIL {r_BITSTREAM_CONFIG_SPI_FALL_EDGE_TRUE.bit}
        set argv [list testpart 0 7 isolate ""]
        source $::TCLF
    }
    random {
        set argv [list testpart 3 7 random ""]
        source $::TCLF
    }
    default { error "unknown case $::CASE" }
}
'''


def run_case(tmp_path, case):
    """Run one case of the real regfuzz.tcl under tclsh with the stub
    world; files land in tmp_path (the subprocess cwd)."""
    harness = tmp_path / ('regfuzz_%s.harness.tcl' % case)
    harness.write_text(STUB)
    log = tmp_path / ('regfuzz_%s.log' % case)
    return subprocess.run(['tclsh', str(harness), TCL, case, str(log)],
                          capture_output=True, text=True, check=False,
                          cwd=str(tmp_path))


def opt_files(tmp_path):
    return sorted(p.name for p in tmp_path.glob('r_*.opts'))


def state(tmp_path, opts_name):
    """The recorded bit state for a run: {prop: value}."""
    bit = opts_name[:-5] + '.bit'
    st = {}
    for line in (tmp_path / bit).read_text().splitlines():
        k, _, v = line.partition('=')
        st[k] = v
    return st


def deviations(st):
    return {k: v for k, v in st.items()
            if k in DEFS and v != DEFS[k]}


@pytest.mark.skipif(shutil.which('tclsh') is None,
                    reason='tclsh not installed')
def test_isolate_one_run_per_pair(tmp_path):
    """(a)+(b) one sanitized run per non-default pair; defaults restored
    between runs; guards fire as in random mode; excluded options never
    appear."""
    proc = run_case(tmp_path, 'isolate')
    assert proc.returncode == 0, proc.stderr
    names = opt_files(tmp_path)
    want = ['r_%s_%s.opts' % (p.replace('.', '_'), v.replace('.', '_'))
            for p, v in PAIRS]
    assert names == sorted(want), names
    for name in names:
        assert (tmp_path / (name[:-5] + '.bit')).exists()
        lines = (tmp_path / name).read_text().splitlines()
        props = [ln.split()[0] for ln in lines]
        assert sorted(props) == SURVIVING, props
        assert not any('DEBUGBITSTREAM' in p for p in props)
        assert not any('DONE.PIPE' in p for p in props)
        st = state(tmp_path, name)
        dev = deviations(st)
        if 'USERCLK' in name:
            # guard forced STARTUPCLK back to CCLK: zero deviations
            assert dev == {}, (name, st)
        else:
            assert len(dev) == 1, (name, dev)
        if 'SPI_BUSWIDTH_NONE' in name:
            # guard left SPI_32BIT_ADDR at its default
            assert st['BITSTREAM.CONFIG.SPI_32BIT_ADDR'] == 'NO'


@pytest.mark.skipif(shutil.which('tclsh') is None,
                    reason='tclsh not installed')
def test_isolate_shard_partition(tmp_path):
    """(c) round-robin shards are pairwise disjoint and cover all pairs,
    with the expected sorted-index assignment."""
    run_case(tmp_path, 'shard1')
    run_case(tmp_path, 'shard2')
    run_case(tmp_path, 'shard3')
    names = opt_files(tmp_path)
    assert len(names) == len(PAIRS), names
    exp = {}
    for idx, (p, v) in enumerate(PAIRS):
        shard = 'r_%s_%s.opts' % (p.replace('.', '_'), v.replace('.', '_'))
        exp[shard] = idx % 3
    got = {}
    for name in names:
        idx = [i for i, (p, v) in enumerate(PAIRS)
               if name == 'r_%s_%s.opts' % (p.replace('.', '_'),
                                            v.replace('.', '_'))][0]
        # shard membership is determined by which case wrote it; the
        # per-shard sets are checked by running the cases into separate
        # dirs below.
        got[name] = idx
    assert sorted(got) == sorted(exp)
    # disjointness per shard: rerun each shard into its own dir
    per = {}
    for case in ('shard1', 'shard2', 'shard3'):
        d = tmp_path / case
        d.mkdir()
        run_case(d, case)
        per[case] = set(opt_files(d))
    assert per['shard1'].isdisjoint(per['shard2'])
    assert per['shard2'].isdisjoint(per['shard3'])
    assert per['shard1'].isdisjoint(per['shard3'])
    assert per['shard1'] | per['shard2'] | per['shard3'] == set(exp)
    # sorted-index round-robin: shard k gets indices k, k+3, ...
    def idx_of(name):
        for i, (p, v) in enumerate(PAIRS):
            if name == 'r_%s_%s.opts' % (p.replace('.', '_'),
                                         v.replace('.', '_')):
                return i
        raise AssertionError(name)
    for k, case in enumerate(('shard1', 'shard2', 'shard3')):
        want = {n for n in exp if idx_of(n) % 3 == k}
        assert per[case] == want, (case, per[case], want)


@pytest.mark.skipif(shutil.which('tclsh') is None,
                    reason='tclsh not installed')
def test_bad_shard_errors(tmp_path):
    """(d) a malformed shard exits non-zero with the error message."""
    proc = run_case(tmp_path, 'badshard')
    assert proc.returncode != 0
    assert 'bad shard' in proc.stdout + proc.stderr


@pytest.mark.skipif(shutil.which('tclsh') is None,
                    reason='tclsh not installed')
def test_write_failure_drops_opts(tmp_path):
    """(e) a rejected write deletes that run's .opts; others intact."""
    proc = run_case(tmp_path, 'wbfail')
    assert proc.returncode == 0, proc.stderr
    names = opt_files(tmp_path)
    assert 'r_BITSTREAM_CONFIG_SPI_FALL_EDGE_TRUE.opts' not in names
    assert len(names) == len(PAIRS) - 1, names
    assert not (tmp_path /
                'r_BITSTREAM_CONFIG_SPI_FALL_EDGE_TRUE.bit').exists()


@pytest.mark.skipif(shutil.which('tclsh') is None,
                    reason='tclsh not installed')
def test_random_mode_unchanged(tmp_path):
    """(f) random mode: <count> runs, '<property> <value>' .opts lines."""
    proc = run_case(tmp_path, 'random')
    assert proc.returncode == 0, proc.stderr
    for i in range(3):
        opts = tmp_path / ('r%d.opts' % i)
        bit = tmp_path / ('r%d.bit' % i)
        assert opts.exists() and bit.exists(), i
        for line in opts.read_text().splitlines():
            parts = line.split()
            assert len(parts) == 2, line
            assert parts[0] in SURVIVING, line
    # options.txt sidecar still written
    assert (tmp_path / 'options.txt').exists()


@pytest.mark.skipif(shutil.which('tclsh') is None,
                    reason='tclsh not installed')
def test_random_mode_deterministic(tmp_path):
    """(f) the seeded RNG makes two fresh runs byte-identical."""
    runs = []
    for sub in ('a', 'b'):
        d = tmp_path / sub
        d.mkdir()
        proc = run_case(d, 'random')
        assert proc.returncode == 0, proc.stderr
        runs.append({p.name: p.read_text()
                     for p in sorted(d.glob('r*.opts'))})
    assert runs[0] == runs[1] and runs[0]