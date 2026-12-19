# Generic bitstream documentation flow

This directory holds an architecture independent flow that documents the
configuration bits and the timing of Xilinx 7-series, UltraScale and
UltraScale+ devices, with Vivado 2025.2 or 2026.1 (every part of the free
tier: WebPACK in 2025.2, BASIC in 2026.1).

Unlike the hand written fuzzers in `fuzzers/`, nothing here is specific to a
tile type: random designs are generated for every die, Vivado reports which
*features* each design uses, and the features are correlated with the bits of
the bitstream.

## Flow

| Step | Tool | Output |
| ---- | ---- | ------ |
| Device metadata | `tcl/dump_tiles.tcl`, `tcl/dump_types.tcl`, `tcl/dump_prims.tcl`, `tcl/baseline.tcl` | `build/meta/` |
| Die grouping (devices sharing one tile grid) | `python/die_groups.py` | `build/meta/die_groups.json` |
| Random designs | `python/gen_design.py` + `tcl/netlist.tcl`, run by `python/run_designs.py` | `build/designs/<die>/<tag>/s<seed>/{bits.npz,design.features.gz,nl.log}` |
| Tile grid evidence | `python/tilegrid.py --designs ... --evidence` | `<dir>/<arch>/<die>/evidence.json` |
| Frame column alignment (all dies of an arch) | `python/colalign.py` | `<dir>/<arch>/<die>/colmap.json`, `<dir>/<arch>/model.json` |
| Tile grid | `python/tilegrid.py --evidence ... --colmap ...` | `build/db/<arch>/<die>/tilegrid.json` |
| Bit database | `python/mkdb.py` | `build/db/<arch>/segbits_<tiletype>.db`, `defaults_<tiletype>.db` |
| Tile connectivity | `tcl/dump_connectivity.tcl`, run by `dump_connectivity.sh`, `python/export_connectivity.py` | `build/meta/connectivity/<die>.txt`, `build/db/<arch>/connectivity/` |
| Site types / BELs | `tcl/dump_sitetypes.tcl`, run by `dump_sitetypes.sh`, `python/export_sitetypes.py` | `build/meta/sitetypes/<die>.txt`, `build/db/<arch>/sitetypes/` |
| Package pins | `tcl/dump_packagepins.tcl`, run by `dump_packagepins.sh`, `python/export_packagepins.py` | `build/meta/packagepins/<part>.txt`, `build/db/<arch>/packagepins/<part>.csv` |
| Mux groups | `python/export_muxgroups.py` (the segbits SP-feature correlations; optional site-pip topology and design corpus) | `build/db/<arch>/sitetypes/muxgroup_<tiletype>.json`, `build/logs/muxgroups_<arch>.md` |
| Checking / decoding | `python/check.py` | undocumented bit report, FASM, mux-group violations (`--muxgroups`) |
| External bit-position cross-check | `python/bitfiltrator_xcheck.py` (reference data: bitfiltrator, EPFL VLSC, MIT) | `--out` report: LUT/FF/BRAM position agreement vs the published bitfiltrator tables (gate G5-bitfiltrator) |
| FASM disassembly | `python/bit2fasm.py` (naming layer `python/fasmnames.py`) | canonical `.fasm` text, decode report, unknown-bit annotations |
| FASM assembly | `python/fasm2frames.py` (library `python/fasmasm.py`), `python/export_required_features.py` | frames (`.frm` text / bits.npz-shape `.npz`), per-die `required_features.fasm` + raw-bits sidecar |
| Tile grid A/B test | `tg_eval.sh <variant> <die> <tilegrid.json>` (single die DBs, `check.py`, `python/check_cmp.py`) | `build/tilegrid_exp/dbeval/{inst,<variant>}_<die>/` |
| Bit encoding analysis | `python/explain_bit.py`, `python/bit_xtab.py` (features x bit values table) | stdout |
| Timing data | `tcl/dump_timing.tcl`, run by `python/timing.py` | `build/timing/<Vivado version>/<arch>/<die>/` |

### Random designs

Each design has random logic clusters, 1-4 random hard site types and
(mostly) random I/O.  Primitives get random parameters; `nl_finish` places,
routes and writes the bitstream, removing the cells named in errors or
disconnecting unroutable nets until it succeeds (before placing, a
leaf-driver safety net ties any non-cascade DSP48E2 input pin the
generator floated -- the cascade pins float by design -- and logs
`dspfloat N`: nonzero means a generator bug).  Hard blocks
whose random parameters or connections rarely survive this have their own
recipes (`HARD_RECIPES` in `gen_design.py`):

* MMCM/PLL: legal counter settings (VCO/PFD ranges, duty/phase grid),
  clock input from a global buffer, feedback internal or through a BUFG,
  outputs on global buffers.
* GT quads: reference clock buffers on the MGTREFCLK pads, common block
  feeding the channels, serial pads on ports (`nl_padpin`), user clocks
  from buffered TX/RXOUTCLK (BUFG_GT on UltraScale).
* Configuration primitives: a random subset of all of them per design.
* Native mode I/O: bytes of bitslices with their BITSLICE_CONTROL,
  TX_BITSLICE_TRI, RIU_OR and PLL.

`PARAM_FIXUPS` restricts random parameters of primitives with interdependent
parameters (e.g. SERDES widths) to legal combinations.
`gen_design.py --focus <regexp>` limits a design to the hard site types
matching the pattern (no random I/O), for quick recipe experiments, e.g.
`run_designs.py --die xcku025 --tag t --seeds 1:4 -- --density 0.01 --focus '^(MMCM|PLL)'`.
`--max-focus-cells N` caps the cells generated per focused primitive kind
(off by default: most of the slow pilot designs were repair-loop time --
re-measure before capping).

### Running designs

`python/run_designs.py --die <dies> --tag <tag> --seeds <a:b> --jobs <n>`
runs the seeds of the dies with `n` designs in parallel.  Options for
throughput:

* `--reuse N`: one Vivado process (`tcl/nl_server.tcl`) runs up to N
  designs of a die in turn, saving the Vivado start-up and most of the
  device load and bitgen data loading of every design (xa7s15: ~26 s of
  ~225 s per design).
* `--threads T`: Vivado `general.maxThreads` (default 2).  Vivado runs
  mostly single threaded; T=1 uses the same CPU time per design.

Memory: always start runs through `generic/vrun.sh <name> <MemoryMax>
<command...>`, which puts the job into its own transient systemd scope in
the shared `vivado.slice` with a hard memory cap (out of memory only kills
that job, never the shell it was started from) and prints the scope's
`memory.peak` on exit.  Size `--jobs` from measured peaks, not cores:
`jobs ≈ cap / (peak × 1.2)`.  Measured single job peaks (Vivado 2025.2):
xa7s15 2.8 GiB (`--reuse 4`), xc7k160t 4.8 GiB (`--reuse 2`), xcku025
7.4 GiB per design (8.3 GiB with `--reuse 2`), xcu25 9.5 GiB per design
(~90 min each).  An OOM kill (exit 143) is a retryable failure: lower
`--jobs`.

For long campaigns and several machines, `python/scheduler.py` keeps the
work items as files in a queue directory (`submit` them, start any number
of `work` runners on machines sharing the file system, `status`,
`requeue`).

Every design directory gets `run.stats` (wall and CPU seconds, status) and
`nl.log` wall clock stamps; `python/runstats.py <roots>` prints the success
rate, successful designs per core hour, the phase split and a histogram of
failure causes with the time they cost.

### Adding a die

A die enters the flow through the registry: `build/meta/die_groups.json`,
which `python/die_groups.py` writes by grouping the per-device tile grid
dumps on their tile-grid signature -- devices that share a die join one
group (the kintexuplus group already holds xcku3p and xcku5p).  On a
Vivado machine, for a new device `<dev>` (a device of
`build/meta/parts.txt`, its canonical part the first in file order):

1. `tcl/dump_tiles.tcl <part> build/meta/tiles/<dev>.tsv`, then rerun
   `python/die_groups.py build/meta/tiles --out build/meta/die_groups.json`
   (a device whose signature matches an existing group joins that group --
   no new die, no new metadata beyond its own tiles file);
2. `tcl/dump_types.tcl <part> build/meta/types/<dev>.txt` and
   `tcl/baseline.tcl <part>` in `build/meta/base/<dev>/` (the baseline
   supplies the frame order of `mkdb.Collector` and `bit2fasm`'s
   build-tree mode);
3. the per-architecture primitive dump (`tcl/dump_prims.tcl` ->
   `build/meta/prims/<arch>.txt`) is shared by the architecture's dies
   and usually already present.

The die is then a `--die` / `--dies` value everywhere else:
`run_designs.py`, `dump_connectivity.sh`, `dump_sitetypes.sh`,
`dump_packagepins.sh`, `export_*.py`, and `mkdb.py --arch <arch> --dies
<die> [--types <regex>]`.

Example -- ZU7EV (f4pga/prjuray#19; upstream the enablement is a one-line
Makefile toggle, here it is registry onboarding): the parts.txt devices
`xczu7ev` (commercial) and `xazu7ev` (the automotive "a"-family naming,
the published-DB die name); `settings/zynq_usp_7ev.sh` names the part
xczu7ev-ffvc1156-2-i.  The EV parts add URAM288 sites the current
registry's dies lack (xazu1eg.tsv holds 0 URAM tiles; part_resources.txt
lists uram=96 for xczu7ev), so a ZU7EV run is the flow's first URAM288
exposure.

### Features

`tcl/dump_features.tcl` dumps, for a routed design, every used PIP, every used
site PIP (routing BEL input selection) and the *physical* configuration of
every used BEL (Vivado's `CONFIG.*` BEL properties, i.e. the values bitgen
uses, including hidden attributes).  `python/features.py` turns them into
per-tile feature names:

```
<wire0>-><wire1>                   routing PIP
<wire0><-><wire1>                  bidirectional PIP
<SITE>.TYPE.<site type>            site in use with this site type
<SITE>.<BEL>.SP.<from>.<to>        routing BEL input selection
<SITE>.<BEL>.<CFG>=<value>         enumerated BEL configuration
<SITE>.<BEL>.<CFG>[i]              bit i of a vector BEL configuration is 1
<SITE>.<BEL>.<CFG>[i]=0            bit i is 0 (vectors up to 64 bits; many
                                   attributes are stored inverted)
<SITE>.<BEL>.INIT[i]               LUT truth table bit (from the LUT equation)
```

`<SITE>` is the site prefix plus its coordinates relative to the lowest site
of the same prefix in the tile (e.g. `SLICE_X1Y0`).

### Tile grid

Frame addresses follow the architecture (7-series: block/half/row/column/
minor, UltraScale(+): block/row/column/minor).  Within a clock region row, a
tile anchored at INT row `r` (counted from the bottom of the clock region)
starts at bit `r * bits_per_row` (+ the centre HCLK/RCLK bits for the upper
half); tiles in the HCLK/RCLK row own the centre bits:

| arch | rows/CR | bits/row | centre bits | words/frame |
| ---- | ------- | -------- | ----------- | ----------- |
| Series7 | 50 | 64 | 32 | 101 |
| UltraScale | 60 | 64 | 96 | 123 |
| UltraScalePlus | 60 | 48 | 96 | 93 |

The frame row of each clock region row is learnt from the designs (a tile's
usage pattern matches the change pattern of its window).  `tilegrid.py
--designs <roots> --evidence <file>` saves this and, for every clock region
row, a score of every (grid column, frame column) pair.

The frame column ("major") of each grid column is structural
(`python/colalign.py`): frame columns follow the grid columns from left to
right, each covers a run of neighbouring grid columns, and its frame count
(from the frame address enumeration of the bitstream) is characteristic of
the tile columns it covers.  Each grid column gets a *kind* (its tile type
with sites, else the most common tile type with PIPs, among the tiles with a
bit window); the ordered kinds of a clock region row are aligned with the
ordered frame columns by dynamic programming (a monotonic HMM) scoring

* log P(frame count | kind) (Witten-Bell smoothed; kinds seen with several
  frame counts, e.g. interconnect sharing its neighbour's frame column, have
  no preference against unseen ones),
* log P(new frame column | previous kind, kind) (unseen pairs back off to the
  kinds' left / right statistics, then to the architecture's overall rate),
* the design activity score as a bonus (a tie breaker; activity a column
  shares with a more active adjacent column is explained away: tiles used
  together with their neighbour, e.g. interface tiles, show its changes),
* a cost for grid columns left out and for frame columns without grid
  columns (free up to the frame columns the void grid columns there stand
  for, e.g. feed through columns or the PS),
* vertical consistency: clock region rows with more unused frame columns
  than the die's best rows are realigned with a bonus for the frame column
  the same grid column (of the same kind) has in the best rows, whose frame
  columns also give the void allowance.

The tables are learnt by hard EM over all dies of an architecture starting
from the activity supported assignment; frame counts and transitions are
only learnt from assignments the activity does not contradict, and not for
*silent* kinds (activity below `MIN_ACT` on every die), which take part in
the alignment without a frame count preference, so that an alignment does
not reinforce its own mistakes.  The learnt table is printed (Series7: CLB
36, BRAM / DSP 28, IO 42, CMT / CLK / CFG 30, GT 32 frames; INT and
interface kinds take the count of their neighbour; UltraScale+: INT 76, CLE
16, BRAM 6, DSP 8, ...).  Silent columns left out join their nearest
neighbour's frame column; a column sharing its neighbour's frame column
takes an unused frame column right next to it on its own side when it
shows activity there or has it in every other clock region row
(UltraScale+ INT_INTF_LEFT_TERM_IO_FT between CMT_L and INT).  PS8 tiles
(UltraScale+ PSS_ALTO) own no frame column: the PS is configured through
its registers.  Hard block tiles over part of another kind's
column (e.g. PCIE) take the frame column of their neighbours in their grid
row when the other columns of their column's frame column are absent there.
Clock region rows without activity get their frame row from the frame row
order learnt on the other dies (e.g. dies with few designs).  The report
lists per die unused frame columns, rare (kind, frame count) pairs and
columns placed against strong activity (`--verbose`: each of them;
`--show <die>`: the alignment), the self-consistency check for
architectures without a reference database.

```
python3 generic/python/tilegrid.py --die <die> --designs <roots> \
    --evidence <dir>/<arch>/<die>/evidence.json --out <activity tilegrid>
python3 generic/python/colalign.py --arch <arch> --exp <dir> [--verbose] \
    [--show <die>]
python3 generic/python/tilegrid.py --die <die> \
    --evidence <dir>/<arch>/<die>/evidence.json \
    --colmap <dir>/<arch>/<die>/colmap.json --out tilegrid.json
```

Dies with only region designs (all tiles of a block of clock regions used
together, so a tile's usage matches many frame columns) get evidence with
`tilegrid.py --max-matches N` and are aligned without being learnt from
(`colalign.py --learn-exclude`, `--init-dies`); `generic/tilegrid_config.json`
lists them per architecture and `pipeline.py` passes the options.

The bits of a tile within its frame column (its *window*) are structural
for fabric tiles: its INT row and the empty grid rows above it (on
UltraScale(+) through an empty RCLK row: a GT quad or CMT in the bottom
INT row spans the clock region).  Hard blocks
(CMT, CFG, clock rows, GT, IO bank tiles, ...) whose windows are doubtful
(taller than one INT row, in the centre row, without an INT row, or
between site-less filler tiles such as the Series7 PCIE_BOT among
PCIE_NULL, whose bits span the clock region) get
learnt windows: `tilegrid.py --probe auto` gives these tile types a window
of +-one clock region around their grid row, a bit database of these types
built with that tile grid (`mkdb.py --types`, `URAY_DB` pointing at a probe
directory) shows the rows their features use, and `windows.py --probe-db`
turns that into per tile type windows relative to the tile's grid row;
`windows.py --merge` takes the median over the dies and `tilegrid.py
--windows` widens the structural windows with them (regions may overlap;
a bit is documented when any owner documents it).  `pipeline.py
--probe-windows` does all of this.  `check.py` reports distinct undocumented
bits (`bits N`) next to the per owner count.  `tilegrid.py --stacks RE`
makes the overlapping learnt windows of the matching types within one grid
column disjoint (each tile keeps its busiest contiguous rows); it is off by
default because the rows a tile loses leave bits its features set that no
owner documents (Series7 CMT stack: fewer undocumented bits per owner, more
distinct ones).

A learnt window never covers the structural window of another tile with
sites (of a type without a learnt window) in the same grid column.  Tile
types sharing frame columns of several sizes with other columns
(interconnect next to CLB, BRAM, DSP, CMT and I/O columns) only use the
frames of the smallest (`colalign.py` writes `<arch>/frames.json`,
`tilegrid.py --frames` caps their regions; Series7 INT: 28 frames, like
prjxray).  Tile types with sites found only in the bottom and top INT rows
of clock region rows (Series7 `*_SING` I/O tiles, whose two instances hold
the two different halves of a two row I/O tile) get the type `<type>@TOP`
for their top instances.  Bits of frame rows without any tile (e.g. clock
region rows a device does not expose) that are also set in the empty design
are reported by `check.py` as `baseline_in_tileless_rows`, not unowned.

Block RAM content (block type 1) columns map in order onto the BRAM grid
columns of the clock region row; when the row has more of them (BRAM columns
replaced by the PS) the extra ones are placed on the side of the unused
block 0 frame columns with the BRAM frame count.

`tilegrid.json` maps each tile to a list of regions:
`{"block", "half", "row", "col", "base" (frame address of minor 0),
"frames", "offset" (first bit in the frame), "nbits"}`.

### Bit database

Bits are named `<frame>_<bit>`: frame = minor within the region's frame
column, bit = offset from the region's first bit.  For region `k > 0` of a
tile the file name gets a `.k` suffix.

* `segbits_<type>.db`: `<TYPE>.<feature> <bit> ... !<bit> ...` - bits the
  feature sets, and (`!`) default bits it clears.
* `defaults_<type>.db`: bits set in every unused instance of the tile type.

A set bit is *documented* when it is a default bit of its tile or a bit of a
feature whose bits all match.  ECC bits (7-series word 50 bits 0-12,
UltraScale words 60/61, UltraScale+ words 45/46) are frame ECC, recomputed
from the frame contents, and not part of any tile.

### Caches and fast turnaround

* Feature cache: `designdata.load_features` keeps `tile_features()` of
  every design in `<build>/cache/features/<die>/<tag>/<sN>.<code>.pkl`
  (`<code>`: checksum of the feature code; stale files can be deleted any
  time, `URAY_FEATURE_CACHE=0` disables it).  Only a change of the
  feature code recomputes features; tile grid changes, `evalpred.py`,
  `tilegrid.py` evidence and scratch trees reuse them.
* Sample cache (`mkdb.py --cache`, default `<db>/<arch>/cache`): per
  design and (tile type, region) the samples, vocabulary encoded, with a
  content digest per chunk.  `--sample-jobs N` sizes its (light) worker
  pool separately from `--jobs`.
* Task reuse: `mkdb.py` records per (tile type, region) the digest of its
  inputs (the selected samples' chunks, mkdb.py, `MKDB_*` settings) in
  `<db>/<arch>/.mkdb_tasks/` and does not rerun a task whose inputs and
  database files are unchanged (a feature code change touching one tile
  type reruns that type only).
* `generic/ci.sh [-u] [-t tilegrid.json] [die...]`: regression run in a
  minute or two (xa7s15, xazu1eg, xcku025 configured): a single die
  database from fixed tags with the current code, `check.py` and
  `evalpred.py` on frozen hold-out designs, compared with the golden
  summary in `<build>/ci/golden/<die>` (database content hash, check and
  prediction totals, per tile type changes).  Exit 0: identical, 1:
  changed, 2: failed; `-u` makes the results golden.

## Vivado versions

The flow runs with Vivado 2025.2 and 2026.1, and both are kept working.
`URAY_VIVADO_SETTINGS` selects the Vivado (default
`/opt/xilinx/Vivado/2025.2/settings64.sh`) for `run_designs.py`,
`timing.py` and the metadata dumps.

* 2025.2 needs no licence (WebPACK).
* 2026.1 needs a licence file even for the free tier (BASIC, node locked to
  a network interface, renewed yearly), so Vivado must see the host network
  (no private network namespace).  It adds Spartan UltraScale+ to the free
  parts.

`runs/v2026_1_check.sh <dies>` runs the same design seeds with both versions
and checks both against the databases (built from 2025.2 designs).  On
xa7s15, xazu1eg and xcku025 (2026-09-29) the tile grids and tile / site type
dumps are identical, 2026.1 bitstreams set the same bits within 0.3% and
have the same or fewer undocumented bits and no unowned bits, and the
failure modes (intermittent `route_design` crashes, xcku025 place/route
failures) are the ones 2025.2 has.

## Timing data

`python/timing.py dump <die>` runs `tcl/dump_timing.tcl` (architecture
independent: Vivado's speed models, no designs needed) and
`python/timing.py json <die>` converts the output; `runs/timing_test.sh`
makes test data for the CI dies (`DIES`, `GRADES=fuzz` to redo only the
tile and site data).  Output in `build/timing/<Vivado version>/<arch>/<die>/`:

* `speed_models/<n>.json`, `grades.json`: every speed model (delays: `FAST_MIN`
  .. `SLOW_MAX`, `DELAY`; wire `WIRE_RES` / `WIRE_CAP`; pin `CAP`; switch
  and buffer models) of every speed grade, one file per distinct table.
* `tile_timing.npz`: the speed model of every pip and wire of every tile, per
  tile type as the distinct rows of speed indices plus a tile -> row map.
  7-series pips have one model per tile type; UltraScale(+) pips have
  instance specific models (xcku025: 11880 INT tiles, all different;
  xazu1eg: 21 tile types with per tile rows).
* `site_timing.json`: per site type the site pin models and the timing arc
  models (setup, hold, clock to out, ...) of every BEL.

Sizes: xa7s15 0.6 MB, xazu1eg 4.9 MB, xcku025 8.1 MB of tile timing.  A die
takes 1 (xa7s15) to 17 (xcku025) minutes, 4 GiB at most.  2025.2 and 2026.1
give identical tile and site timing on the three test dies; the only speed
model changes are four ICAP clock minimum pulse width models on xazu1eg
(2.275 -> 1.75 ns).  Only test data exists so far (no full run).

## Connectivity

The tile connectivity of an architecture: per tile type the wire / PIP
graph (with Vivado's PIP attributes and the src / dst wires from the
object model), the site-pin -> wire mapping (the site/fabric join) and
the inter-tile connectivity from Vivado's nodes, exported in the
prjxray-db schema that the nextpnr-xilinx chipdb generators and the
f4pga VPR flow read.

`tcl/dump_connectivity.tcl` dumps, per tile type, up to `max-instances`
sampled tiles (deterministic: the first tile of the type, then evenly
spaced ones): wires, tile PIPs (`IS_DIRECTIONAL`, `IS_PSEUDO`,
`CAN_INVERT`, `IS_FIXED_INVERSION`, the raw `IS_BUFFERED_2_0/2_1` and
speed index, src / dst via `get_wires -uphill/-downhill`), sites and
site pins (with node membership), site PIPs and package pins (the Stage
3/4 hooks) as one TSV per die, `build/meta/connectivity/<die>.txt`.
`dump_pips.tcl` and its consumers (`features.py`, `coverage.py`) are
untouched -- the new dump is additive.

On a Vivado machine, one die at a time under the memory cap (the
`dump_bonded.sh` pattern, 12 GiB):

```
generic/dump_connectivity.sh [--regex '^(INT|CLE|RCLK|BRAM|DSP)']
    [--instances N] [--arch ARCH] [--raw-dir DIR] [--package-pins]
    [--no-export] <die>...
```

`--regex` is a Tcl regexp matched against the tile TYPE (the same
syntax as the exporter's `--types`), `--instances` the per-type sample
count, `--package-pins` the Stage 4 hook records.  A die counts as
dumped only when the Vivado run exits 0 and leaves a non-empty output
(a crashed dump keeps its `.tmp` for post-mortem).

Before the pilot dump, confirm with Vivado that `get_nodes` works
without a netlist (spec Q2 -- every earlier dump that used `get_nodes`
ran inside a PinPlanning project; the fallback is that setup):

```
printf 'create_project -in_memory -part xcku3p-sfvb784-1-e\n\
link_design -part xcku3p-sfvb784-1-e\n\
puts [llength [get_nodes]]\n' > /tmp/probe.tcl
vivado -mode batch -nojournal -log /tmp/probe.log -source /tmp/probe.tcl
```

It reads the part from `build/meta/tiles/<die>.tsv`, runs the TCL under
`vrun.sh conn-<die> 12G`, and exports the dumped dies together with
`python/export_connectivity.py` (unless `--no-export`).  The exporter
is Vivado-free and rerunnable; it reduces the instances of each type to
one prototype (superset of wires / PIPs / site pins, PIP flags asserted
equal), writes `build/db/<arch>/connectivity/tile_type_<TYPE>.json`,
`tileconn.json` (arch level, plus a per-die copy in `<die>/`) and a
consistency report `build/logs/connectivity_<arch>.md`, and caches per
type in `.digests` (mkdb task reuse).  Options: `--types <regex>`
filters the types, `--node-map <int_nodes_<arch>.txt>` cross-checks the
exported tileconn against the flow's trusted INT node map (pilot gate
G1-6 as a one-command check: matched / missing / unexpected entries),
`--tilegrid-adapter` also writes the per-die
nextpnr-shape `<die>/tilegrid_nextpnr.json` (Vivado grid coordinates and
site lists from the tiles TSV; the bit-range `tilegrid.json` is left
untouched), `--timing` annotates wires / PIPs with the speed model
values of the timing dump (off by default: consumers treat absent
timing as 0).

Known gaps, by design:

* `is_pass_transistor` is omitted from the PIP records until the
  mapping from Vivado's `IS_BUFFERED_2_0/2_1` to prjxray's
  `is_pass_transistor` is resolved empirically against prjxray-db (the
  raw properties are in the TSV); consumers then default to "buffered".
* tileconn entries need both tiles of a node in the dumped set, so a
  full connectivity (G1-3/G1-4 below) needs `--instances` high enough
  or a whole-die dump; the report counts the skipped nodes / pairs.
  Node pairs are emitted at any grid distance -- long hops are real
  connections (441 of the 748 prjxray-db artix7 tileconn entries are
  long-hop, and ~75% of the INT node map); only the weird / GND / VCC
  node classes and same-tile pairs are excluded (as in prjxray-db).
* Neither nextpnr generator builds an UltraScale+ chipdb from a
  prjxray-db tree today (7-series device regexes and SING dealiasing);
  the export is still the documented downstream format, but a US+
  chipdb needs downstream patches.

Pilot gates (Vivado 2025.2 machine, before publishing):

* **G1 single-die bring-up** (xcku3p): the report's NUM_ARCS comparison
  (per-type pip and wire counts against `build/meta/types/<die>.txt`,
  any mismatch is an extraction bug), type invariance (re-dump with
  `--instances 8` for the fabric types, superset must equal the
  single-instance dump), SLR check (per-die connectivity of SLR-0 vs
  SLR-1 instances -> arch-level vs per-die tileconn), known-pip spot
  checks (`LOGIC_OUTS`, carry chain, site-pin joins), the
  `generic/data/int_nodes_UltraScale.txt` cross-check on xcku025
  (`export_connectivity.py --node-map ...` prints matched / missing /
  unexpected entries -- but it needs near-full INT density, far more
  than `--instances 8`: the map's node pairs reach 19 rows apart and
  xcku025 has 11,880 INT tiles, so plan a whole-die or high-instance
  INT dump rather than burning a Vivado session on the G1-3 sampling),
  and the segbits join report (at least 95% of non-pseudo PIPs joined
  for types with a `segbits_*.db`).
* **G2 Series7 cross-check** (validates the exporter itself, not
  published): run the same TCL + exporter on a Series7 die and compare
  against a prjxray-db checkout with
  `python/xcheck_prjxray.py --connectivity` (per-type pip / wire
  counts, per-PIP `is_directional` / `is_pseudo` / `can_invert` diffs,
  tileconn pair diffs); the same run fits the `IS_BUFFERED_*` ->
  `is_pass_transistor` mapping above.

## Site types

The BEL / site-type definitions of an architecture: per site type the
site pins (with direction), the intra-site site PIPs, the BEL
inventory (type, `IS_ROUTING`, pin list), the BEL `CONFIG.*`
properties (default + VALUES) and the BEL pins, exported as
`site_type_<TYPE>.json` in the prjxray-db schema (the format
`prjxray/site_type.py` and the old prjuray-db `site_types/` files
use), plus an additive `bels` field and the `alternate_types` list.
Structural only -- the timing boundary: site-pin timing models and BEL
timing arcs already live in `site_timing.json` (Timing data above) and
are not merged in.

`tcl/dump_sitetypes.tcl` walks `get_sites` over the whole device once,
groups by `SITE_TYPE` + `ALTERNATE_SITE_TYPES` and dumps up to
`max-instances` instances per type (default 2 -- the invariance gate
G3-1 needs >= 2) as one TSV per die,
`build/meta/sitetypes/<die>.txt` (the record contract is in the TCL
header; `python/sitetypes.py` parses it).  Alternate site types are
dumped as their own types by switching one instance with
`set_property MANUAL_ROUTING` (the `dump_types.tcl` pattern); a
MANUAL_ROUTING failure on *every* sampled instance of a type stays
visible as a `sitetype <type> - -1` record and a *partial* failure in
the record's switch-failures field -- both reported, never silently
dropped or exported.  The BEL pins are dumped too (`get_bel_pins -of_
objects`, as `dump_features.tcl` already uses), as `belpin` records
that validate the site-pip endpoints.

Before the pilot dump, confirm `get_bel_pins` works in the in-memory
mode (Stage 2's `get_nodes` probe pattern -- the query is proven in
`dump_features.tcl` / `fuzzers/007-timing`, but not on a US+ part):

```
printf 'create_project -in_memory -part xcku3p-sfvb784-1-e\n\
link_design -part xcku3p-sfvb784-1-e\n\
set s [lindex [get_sites] 0]\n\
set b [lindex [get_bels -quiet -include_routing_bels -of_objects $s] 0]\n\
puts "bel $b pins: [llength [get_bel_pins -quiet -of_objects $b]]"\n' \
    > /tmp/probe_belpin.tcl
vivado -mode batch -nojournal -log /tmp/probe_belpin.log \
    -source /tmp/probe_belpin.tcl
```

A zero / error means the endpoint validation degrades to the
site-pin-only classification (the exporter reports which class it
could resolve).

**These are prjxray-schema site files, not the nextpnr `--metadata`
site_type format.**  A second, incompatible `site_type_<TYPE>.json`
schema exists -- its site-wire names (e.g. `D5FFMUX_OUT`) and its
BEL-type taxonomy are modelling choices, not Vivado properties (the
BEL pins themselves are dumped, above); feeding ours to a
`bbaexport.py --metadata` consumer crashes its reader.  The published
README states the distinction; a metadata-format adapter is downstream
work.  Alongside, `wire_intents.json` is emitted as a *scaffold* (the
full nextpnr intent table, empty `tiles` -- every wire then resolves to
`GENERIC`, which is valid but routing-quality-limiting; the US+ intent
derivation is a follow-up).  Nothing here reuses the `mask_*` name --
in this ecosystem `mask` means tile bit-ownership.

On a Vivado machine, one die at a time under the memory cap (site
dumps are cheap -- no per-pip wire queries; 8 GiB is ample).  Record
the dump wall time on the pilot (the flow quotes measured times for
the other dumps above): pass 1 issues two collection queries
(`SITE_TYPE` and `ALTERNATE_SITE_TYPES` over the full `get_sites`); a
mis-sized batch falls back to ~2xN single-object queries, which the
pilot timing would expose.

```
generic/dump_sitetypes.sh [--instances N] [--arch ARCH]
    [--raw-dir DIR] [--no-export] <die>...
```

It reads the part from `build/meta/tiles/<die>.tsv`, runs the TCL
under `vrun.sh sitetype-<die> 8G`, promotes `.tmp` only on exit-0 +
non-empty output (a crashed dump keeps its `.tmp` for post-mortem),
and exports with `python/export_sitetypes.py` (unless `--no-export`;
exit codes propagate).  The exporter is Vivado-free and rerunnable; it
reduces the instances of each type to one prototype (union of pins /
PIPs / BELs / CONFIG, directions and BEL types asserted equal --
conflicts abort; the first instance seeds silently, so a fill note
always means a LATER instance contributed something), writes
`build/db/<arch>/sitetypes/site_type_<TYPE>.json` +
`wire_intents.json` (`--wire-intents`) and the consistency report
`build/logs/sitetypes_<arch>.md`, and caches per type in `.digests`.
Options: `--types <regex>` filters the site types, `--no-cache`
rewrites everything.  Validation in the report: every site pip must
name a BEL of the inventory, every from/to pin must be a pin of that
BEL (the dumped `get_bel_pins` inventory) or a site pin -- an
endpoint in neither class is a problem -- every site pin direction
must be IN / OUT / INOUT, and every BEL CONFIG default must appear in
its VALUES.

Pilot gates (Vivado 2025.2 machine, before publishing):

* **G3-1 site-type invariance**: `dump_sitetypes.sh --instances 3` on
  xcku3p -- every site type's instances reduce without
  `ConflictError`; the report's fill notes are the evidence (only a
  LATER instance's contribution produces one, so a clean dump has
  none), and the census's per-instance count columns expose pins /
  BELs / PIPs a later instance lacks.
* **G3-2 census**: per-type BEL / site-PIP counts of the dump against
  the `nbels` / `nsitepips` of `build/meta/types/<die>.txt`
  (`dump_types.tcl` sitetype records, same Vivado queries) -- the
  exporter's census table; any mismatch is an extraction bug.
  Prerequisite: no script in the repo runs `dump_types.tcl`; produce
  the file with the part from `build/meta/tiles/<die>.tsv`:
  `vivado -mode batch -nojournal -source generic/tcl/dump_types.tcl
  -tclargs <part> build/meta/types/<die>.txt`.
* **G3-3 Series7 cross-check**: the same TCL + exporter on a Series7
  die, compared against a prjxray-db checkout with
  `python/xcheck_prjxray.py --site-types` (per-type `site_pins`
  name + direction sets and `site_pips` key / from-to diffs; the
  additive `bels` field is ignored).  US+ types have no prjxray-db
  counterpart and stay ours-only.
* **G3-4 US+ spot checks + alternates**: for CLEL_R/CLEM/BRAM/DSP/
  URAM/CMT site types, hand-compare `report_property` /
  `get_site_pins` / `get_site_pips` spot lists (one CLEL_R SLICE, one
  BRAM, the DSP, one URAM288) against the export; settles the actual
  `SITE_TYPE` strings (the file names depend on them) and whether any
  site type is edge-split (the `@TOP` tile policy; a genuine split
  would surface as a G3-1 `ConflictError`, not merge silently).  Also
  in the same session:
  * compare `get_bel_pins` NAMEs of one BRAM/DSP/URAM BEL against that
    BEL's site-pip `FROM_PIN`/`TO_PIN` strings -- the endpoint
    validation assumes both name the same pin; a US+ hard-block
    mismatch would flood the NEITHER class of the report;
  * run `list_property <bel> CONFIG.*` on a US+ BEL to confirm the
    enumeration coverage on 2025.2 (a missing `.DEFAULT`/`.VALUES`
    degrades to `-`, which the report's default-in-VALUES check skips);
  * check `ALTERNATE_SITE_TYPES` values and that the `MANUAL_ROUTING`
    switch + `reset_property` behave as `dump_types.tcl` assumes on
    US+ (a type whose switch always fails is reported, not exported).
* **G3-7 consumer contract**: the exported files parse under the
  prjxray API semantics (unit-tested in `tests/test_sitetypes.py`),
  and the site pins referenced by `tile_type_*.json`
  `sites[].site_pins` exist in the site type with the same direction
  -- checked by the exporter itself when the Stage 2 connectivity
  export is present (report section "Site-type join (G3-7)").
* **G3-8 publish staging**: `export_db.sh <arch> <dir> <commit>`
  stages `site_type_*.json` + `wire_intents.json` flat (prjxray-db
  family layout), renders the README table rows (with the metadata
  collision warning) and leaves the CC0 `COPYING` unchanged.

Known gaps, by design: no nextpnr chipdb can be built from these files
alone -- the metadata-format inputs that are missing are the
site-wire *names* (a modelling choice, not a Vivado property) and a
US+ BEL *taxonomy*; the BEL pins and the BEL-pin-to-site-pin join are
derivable (above).  The chipdb value lands with the future adapter;
the prjxray-API-level and G3-3 cross-check value is real today.  Also
flagged, not fixed (spec 2.4): US+ SDF generation -- the
`timings/<tiletype>.sdf` cell-timing input bbaexport reads, produced by
the legacy `fuzzers/007-timing` -- is unaddressed for the new flow
anywhere; a Stage 5+ concern.

## Package pins

The package-pin map per part: for every package pin, the site and
tile it maps to and the IO bank / pin function, exported as
`package_pins.csv` in the prjxray-db schema (exactly the five
columns `pin,bank,site,tile,pin_function` with the literal header
line -- the format documented by
`prjxray/docs/dev_database/part_specific/package_pins.rst`, read by
both nextpnr trees and the f4pga VPR flow).  Published per part
directory (`<die>/<part>/package_pins.csv`: the prjxray-db
per-device-directory convention nested under the prjuray-db die
directories, the old prjuray-db US+ precedent), so the device
granularity is kept where several devices share a die (xcku3p +
xcku5p).

**One Vivado run per (device, package), not per part variant**: the
speed / temperature grade does not change the file -- prjxray-db
publishes byte-identical `package_pins.csv` across the grades of a
package (md5-verified over the openXC7 checkout) -- so the canonical
part of a group (the first in `build/meta/parts.txt` order) is
dumped and its CSV is written for every part of the group
(openXC7's package scanner dedups by package name, so the
per-grade duplicates are expected and harmless).  The package list
is never hardcoded: `--dies` expands through `python/dies.py`
(`DieInfo.parts` over parts.txt).

`tcl/dump_packagepins.tcl` dumps every package pin -- the object
model path of `fuzzers/005-pins/generate.tcl` (`get_sites -of_objects
$pin` / `get_tiles` / `BANK` / `PIN_FUNC`, the two properties batched
over the whole pin collection with the dump_sitetypes.tcl helper
pattern, not per-pin as 005-pins does) -- as one TSV per part,
`build/meta/packagepins/<part>.txt` (the record contract is in the
TCL header; `python/packagepins.py` parses it).  The CSV rows are
natural-sorted by pin name (letter group, then numeric column --
"A2" before "AA21": the digit-boundary trap): the deterministic order
of the upstream files the spec sampled (6 of 7 + both prjuray-db
files; a scan across the prjxray-db + prjuray-db checkouts: 200 of
316 files natural-sorted -- 198 of 314 in openXC7 alone -- the other
116 in some other order, 47 pure lexicographic and 69 Vivado
collection order; none of those is inherited):

```
part      <part> <device> <package> <speed>        (identity echo)
pkgpin    <pin> <site|-> <tile|-> <bank> <pin_function>
pkgcensus <part> <total> <mapped> <unmapped>
```

Pins the object model does not map to a site are **recorded, not
dropped**: they carry `-` site / tile in the raw TSV and surface in
the export report's unmapped-pin table (grouped by pin function, so
"16 GTY lanes dropped" reads as one line) -- the CSV itself excludes
them, which is exactly what `fuzzers/005-pins/generate.tcl` does
silently (the old prjuray-db US+ files have no fabric-GT rows because
of that skip).  Empty `BANK` results (the old DB's SYSMONE4 VP/VN
rows carried an empty bank field) normalize to `-`, the flow's
missing-value marker.

**Consumer contract** -- the CSV keeps only rows that satisfy the
readers' hard requirements, so no consumer hits its failure mode:

| consumer | columns read | hard requirement |
| --- | --- | --- |
| gatecat nextpnr | pin, site | site in the tilegrid's sites -- an **unguarded** `sites_by_name[site]` lookup (KeyError otherwise); the header is skipped by the literal `site` field |
| openXC7 himbaechel | pin, site | the same unguarded lookup; package dirs discovered by name prefix, first-seen wins per package |
| arch-defs pinmap | pin, site, tile | unique pin names (assert); the site must be in the tile named by the `tile` column (KeyError otherwise); `PSS*` tiles are filtered by the consumer itself |
| prjxray fasm2frames | bank, tile | bank used only as a dict key (the old DB's empty string was tolerated; `-` is ours) |

Hence: unmapped pins (site `-`) are excluded from the CSV,
duplicated pins are excluded (reported -- arch-defs' uniqueness
assert), and the (site, tile) pairs are validated against the flow's
own dumps when they exist.

Before the pilot dump, confirm the per-pin direction with Vivado
(Stage 2's `get_nodes`-probe pattern -- `get_sites -of_objects
[get_package_pins]` is proven in `dump_bonded.tcl`, but the
per-pin direction was not run on a US+ part), and find out what the
GTY-lane pins and the SYSMONE4 VP/VN pins return (the one true
unknown of this stage, spec Q3):

```
cat > /tmp/probe_pp.tcl <<'EOF'
create_project -in_memory -part xcku3p-sfvb784-1-e
link_design -part xcku3p-sfvb784-1-e
set pins [get_package_pins]
puts "total [llength $pins]"
foreach p $pins {
    set s [get_sites -quiet -of_objects $p]
    if {$s eq ""} {
        puts "UNMAPPED $p [get_property PIN_FUNC $p] [get_property BANK $p]"
    }
}
EOF
vivado -mode batch -nojournal -log /tmp/probe_pp.log \
    -source /tmp/probe_pp.tcl
```

On a Vivado machine, one part at a time under the memory cap (pin
dumps are the cheapest in the flow: one device load + ~10^3 object
queries, no pip walk -- 4 GiB under `vrun.sh`):

```
generic/dump_packagepins.sh [--arch ARCH] [--raw-dir DIR] [--no-export]
    [--parts p1,p2,...] [--dies d1,d2,...] <part-or-die>...
```

Positional args are dies (the flow's unit): each expands to the
canonical part of every (device, package) group via `python/dies.py`
+ `python/packagepins.py` over parts.txt; `--parts` / `--dies` list
parts / dies explicitly.  The driver runs the TCL under
`vrun.sh pkgpins-<part> 4G`, promotes `.tmp` only on exit-0 +
non-empty output (a crashed dump keeps its `.tmp` for post-mortem),
and exports with `python/export_packagepins.py` (unless
`--no-export`; exit codes propagate).  The exporter is Vivado-free
and rerunnable; it writes `build/db/<arch>/packagepins/<part>.csv`
for every part of every dumped group, caches per part in `.digests`
and writes the consistency report
`build/logs/packagepins_<arch>.md`: per-group census (total / mapped
/ unmapped), the unmapped-pin table, bank and site-prefix histograms
(the G4-3 datasheet-cross-check evidence), the (site, tile) join
against the tiles TSV / Stage 2 site records (G4-2), the Stage 2
pkgpin-hook containment check, the multi-part group agreement
(field-level diffs when several parts of a group were dumped -- the
canonical is kept) and the validation problems.  Options:
`--tiles-tsv-dir`, `--no-cache`.

The Stage 2 `dump_connectivity.sh --package-pins` hook stays as it
is: its sampled `pkgpin <site> <pin>` records are the containment
cross-check (every hook record must appear in the export with the
same site -- a miss is an extraction bug the report counts); the
*authoritative* package-pin dump is `dump_packagepins.tcl`.

Pilot gates (Vivado 2025.2 machine, before publishing):

* **G4-1 single-part bring-up (xcku3p)**: the pre-pilot probe above
  first -- confirm `get_sites -of_objects $pin` resolves for a sample
  of pins and determine what the GTY-lane pins and the SYSMONE4
  VP/VN pins return (old DB: GT pins unmapped-and-dropped, SYSMONE4
  mapped with empty bank).  Then the full dump: total == mapped +
  unmapped, the unmapped list classifiable (expected: the GT lanes
  if the probe says so), bank histogram vs DS890 Table 8 (SFVB784:
  96 HD + 208 HP user I/O + 16 GTY lanes).  Record the wall time
  (the flow quotes measured times per dump).
* **G4-2 (site, tile) join + group agreement**: the exporter's join
  against the xcku3p tiles TSV must be empty; dump **both** xcku3p
  and xcku5p for one shared package (FFVA676) and diff -- does the
  fabric-resource difference move the pin->site map (the die grouping
  hashes site types only)?  Also diff two speed grades of one package
  if parts.txt offers them (expectation: identical).
* **G4-3 census vs datasheet**: per-package bank / prefix histograms
  for all KU3P/KU5P packages (FFVA676/FFVB676/SFVB784/FFVD900)
  against the DS890 Table 8 maxima (bonded counts may be below max);
  the `llength [get_package_pins]` total in the report is the
  Vivado-side ground truth.
* **G4-4 consumer smoke (pilot-day)**: the re-implemented consumer
  read loops (unit-tested in `tests/test_packagepins.py`) over the
  exported tree, and on the pilot the site names resolving against a
  *real* `tilegrid_nextpnr.json` from the Stage 2 adapter -- the file
  gatecat-style consumers build `sites_by_name` from.
* **G4-5 Series7 + US+ cross-check**:
  `python/xcheck_prjxray.py --package-pins [DIR]` compares the
  exported CSVs against a prjxray-db checkout per pin
  (`pin -> (bank, site, tile, pin_function)`, ok / missing / extra /
  field-diff per shared part directory).  The second comparison is
  US+-specific: part `xczu3eg-sfvc784-1-e` (die xazu2eg) against the
  old prjuray-db `zynqusp` file -- the ~254 non-PS rows expected to
  match modulo Vivado-version drift; the old DB's empty-bank
  SYSMONE4 rows (ours: `-`) and any GT-row absence are classified
  expected diffs by the tool, not counted as deltas.
* **G4-6 publish staging**: `export_db.sh UltraScalePlus <dir>
  <commit>` stages `<die>/<part>/package_pins.csv` for the dumped
  dies, renders the README table row (with the unmapped-pins note)
  and leaves the CC0 `COPYING` unchanged.

Known gaps, by design:

* The CSV is the package-pin -> site/tile join only -- the BEL / pin
  chain the bitstream writers ultimately need is *not* in this file
  (it lives in `site_type_*.json` / tile data); the pad-BEL
  derivation is consumer-side (7-series `IOB33*/IOB18*` site types
  use `<site type>.PAD`, otherwise bare `PAD`), so a US+ chipdb
  generator should check the Stage 3A `bels` field of every exported
  site's type for a `PAD` BEL.
* Whether the US+ fabric-GT pins export at all is the G4-1 probe
  outcome -- a first for this ecosystem's DBs either way (prjxray-db
  has GT rows for 7-series via IPAD/OPAD sites, the old US+ DB has
  none).  If they are unmapped, the CSV loses them (upstream-
  consistent): the export report and the published README row flag
  it loudly, and a bitstream writer targeting a GT reference clock
  would need them (Stage 5 concern).
* PS pins on Zynq US+ dies are included (the old DB's precedent --
  257 of its 511 sfvc784 rows are `PSS_ALTO_X0Y0`; arch-defs filters
  `PSS*` itself); gatecat/openXC7 have no PS handling and no US+
  path today, so nothing breaks.
* The root README's "Not done yet" bullet on package pins flips when
  a database is actually **published**, not when this code merges
  (the bullet names the databases; same discipline as the Stage 2/3
  sections).

## Mux groups

A *mux group* is the mutual-exclusion constraint over the configuration
bits of one multiplexer (one BEL input selection): exactly one input is
selected at a time, so when the bit(s) of one input are set, the bits of
the sibling inputs must be clear -- the root README's "bits that must be
clear when another input of the same mux is selected".  Exported as
`muxgroup_<tiletype>.json` per tile type by `python/export_muxgroups.py`
(into `build/db/<arch>/sitetypes/`, staged flat by `export_db.sh`).

**Derivation: no new fuzzing, no new TCL, no mkdb change.**  The
7-series / prjxray ecosystem has no first-class mux-group structure --
mutual exclusion is encoded per feature in the segbits `!` (must-be-clear)
bits -- and none needs to be added: the US+ groups derive from the
published database's existing SP-feature correlations
(`dump_features.tcl` -> `features.py` -> `mkdb.py`), pure Python over
`segbits_*.db`.  The feature names encode the structure
(`<SITE>.<BEL>.SP.<input>.<output>`); the grouper buckets them by the
normalized site key (coordinates stripped -- the mux structure is
site-invariant, the reduce-to-prototype principle), the BEL and the
output pin.  The `set` / `clear` bit lists are copied verbatim from the
segbits lines (`!` -> `clear`), with the consumer contract made explicit:
given the selected input, set its `set` bits and clear the union of every
other input's `set` and `clear` bits.

For *multi-site* tile types (an HPIO_L tile holds 26 IOB sites) the
canonical `set`/`clear` bits are one instance's record PER INPUT -- the
canonical instances of different inputs of one group can differ.  Every
SP group therefore carries the additive `instance_bits` map: each
contributing site instance's own `{feature, set, clear}`.  A writer
must resolve per-instance bits through `instance_bits` (or segbits,
which stays the authoritative per-instance source); the canonical
lists document the site-invariant structure, not every instance.

**Never `mask_*.db`**: in this ecosystem the `mask` files mean tile
bit-ownership, not mux groups (the tile-grid regions already carry the
ownership information).  Nor is this the 7-series `!`-bit re-encoding --
it is the same data with the group structure named.

Wrappers handled (`python/muxgroups.py`):

* *conditional* `&` features (BEL config x SP selection, e.g.
  `OUTMUXB.SP.CY.OUT&...FFORLATCH=LATCH`) are reported as
  `conditional_features`, never grouped as plain inputs (spec Q2);
* the *parked* INT muxes (`PARK.<input>-><node>` features -- the
  undriven-state muxes of `features.py`, upstream commits a7381f7 /
  e36f7b4) become groups with `parked: true`: "no input selected" is
  their legal default state;
* *single-input* SP buckets (the SP of a non-mux BEL) are listed as
  `ungrouped`, not forced into a group.

The `encoding` field (`one_hot` / `encoded` / `mixed` / `unknown`) is
derived from the design corpus, never assumed: `one_hot` when the
co-active input count is always <= 1, `encoded` for one consistent
co-active pattern, `mixed` for several, `unknown` without corpus
evidence.  **Writer contract**: `encoded` / `mixed` do NOT license
naive simultaneous selection -- the per-input `set`/`clear` exclusion
contract above is complete only for `one_hot` (the select encoding
itself lives in the BEL `CONFIG.*` properties this stage does not
consume); co-activity is reported as a violation whatever the
encoding, and the derived encodings are corpus evidence pending pilot
gate G3-6, not consumer license.

Two optional inputs, both degrading gracefully with a report note:

* `--dies`: the mux *topology* from `build/meta/sitetypes/<die>.txt`
  (the `dump_sitetypes.tcl` site-pip inventory -- every input of every
  mux BEL, exercised or not) fills `topology_inputs` and settles
  single-input buckets that the corpus under-exercised; without it
  `topology_inputs` equals `exercised_inputs`;
* `--corpus <root> --dies <die>`: the design-corpus validation
  (`designdata.load_features` per design: no design may select two
  inputs of one mux group in one site instance -- active input
  *features*, per the raw site token; the bits themselves are
  segbits-derived) and the encoding derivation.  Design corpora
  need `run_designs.py` runs, so this is pilot-day work.

```
generic/python/export_muxgroups.py --arch <arch> [--db-dir DIR]
    [--dies <dies>] [--corpus <root>] [--types <regex>]
    [--out DIR] [--report FILE] [--no-cache]
```

It reads the segbits files (default `build/db/<arch>`, or `--db-dir` at
a prjuray-db checkout), writes `muxgroup_<tiletype>.json` + the
`.digests` cache + the consistency report `build/logs/muxgroups_<arch>.md`
(per-type group / input counts and encodings, the wrapper-handling stats,
the exercised-vs-topology gaps and the validation violations -- the full
violation list goes to the `muxgroups_<arch>.violations.txt` sidecar, so
the G3-6 gate can explain every one).

Pilot gates (Vivado machine, before publishing):

* **G3-5 mux-group completeness**: every SP segbits feature of a type is
  a mux-group input, a `conditional_features` entry or an `ungrouped`
  entry (the report's accounting identity
  `sp == inputs + ungrouped + folded`); every site-pip-inventory input
  of a mux BEL appears (exercised or not) -- the input gaps are listed
  with counts, not errors.
* **G3-6 mutual exclusion over the corpus**: for the test die's design
  set (+ held-out designs), per mux PER SITE INSTANCE the co-active
  input count is <= 1 (or the encoding derives to `encoded` with a
  consistent select pattern), and `check.py --muxgroups <dir>` on
  held-out bitstreams reports 0 violations; every violation must be
  explained (e.g. a parked-mux default state) -- the report's
  `.violations.txt` sidecar carries the full list, never a truncated
  one.  Prerequisite: `run_designs.py` designs of
  the test die, then
  `export_muxgroups.py --arch <arch> --dies <die> --corpus <root>`.

The checker gate is wired into `check.py`: `--muxgroups <dir>` loads the
`muxgroup_*.json` of DIR and flags any design whose decoded features
select two or more inputs of one mux group in one SITE INSTANCE of one
tile (SP features bucket by their raw site token -- the IOBs of one HPIO
tile are independent muxes; the `!`-bit decode already guarantees each
matched feature's own clear bits, so the co-activity of two features of
one group IS the violation).  What it does NOT catch: spec 1.3's class
(b) -- sibling set-bits set WITHOUT a feature match -- is invisible at
FASM level (the feature-level reference implementation spec 4.6 chose);
such bits surface only through the undocumented-bits report.  Without
the flag, nothing runs and the output is unchanged.

## FASM layer

The database's feature names are the FASM (FPGA Assembly) naming layer:
the line-oriented interchange text format that keeps tools away from the
bitstream, and the disassembly direction on top of it.  The format
chapter is [`docs/format/fasm.rst`](../docs/format/fasm.rst) (line
shape, the 7-series comparison, the dialect decision, defaults
semantics); the library is `python/fasmnames.py` (line parser /
emitter / canonical form, the `--standard` escape map, tilegrid +
site-key + DB-key resolution), the CLI is `python/bit2fasm.py`:

```
python3 generic/python/bit2fasm.py --die <die> (--bit <file.bit> |
    --designs <dir>) [--fasm FILE] [--report FILE] [--skip-defaults]
    [--standard] [--tile-type REGEX] [--roi-x1 .. --roi-y2 N]
    [--muxgroups DIR]
# or published-DB mode, no build tree needed:
python3 generic/python/bit2fasm.py --db database/prjuray-db-ultrascaleplus
    --die xcku3p --arch UltraScalePlus --bit <file.bit> --fasm out.fasm
```

**Dialect: raw names.**  FASM text uses the segbits feature names
verbatim -- the published vocabulary is only 63.4% standard-grammar
clean (`=` 61.5k, `@` ~27k, `->` 9.6k, `'` 5.8k, `&` 4.5k lines), so
the raw dialect is the canonical text (bijective, lossless, zero
escape) and the clean subset is standard-compatible as-is.  An
optional escaped view (`--standard`, `fasmnames.escape_name`) maps the
dirty characters to letter/underscore tokens; its injectivity is
asserted by test over the whole in-repo DB (`tests/test_fasmnames.py`,
the spec 6-V3 gate that also re-proves every DB refresh).

**Decoding.**  `bit2fasm` runs the same engine as `check.py`
(`frames_explicit`/`frames_sequential` fallback -> `set_bits` ->
`RegionMap` -> per-region `decode_type`), per input rather than
first-input-only, and emits canonical (sorted, unique) `<tile
instance>.<tile-relative feature>` lines plus one annotation line per
undocumented bit (`{unknown_bit="<tile>.<frame>_<bit>"}`, the prjxray
disassembler style).  `--report` carries check.py's own numbers (the
same decode engine, asserted equal by test) plus per-tile-type
set/feature/undocumented counts.  `--skip-defaults` is the issue #24
view with a precise rule: default bits leave the *set accounting*,
features are never omitted (US+ default bitstreams are non-zero --
`defaults_<type>.db` -- and the FASM text carries design features
only, defaults staying out of band).  `--tile-type` / `--roi-x1..y2`
are reading filters (frame-set restriction for READING; ROI assembly
is a later stage), `--muxgroups DIR` re-runs the Stage 3B semantic
validator over the decoded lines (bounded violation list on stdout,
full list in `--report`, exit 1 -- semantic errors fail, undocumented
bits stay reported-not-failed).

Site keys need no translation: `features.py` already defines them
tile-relative (`<prefix>_X<dx>Y<dy>` relative to the lowest
same-prefix sites in the tile), so the naming layer resolves and
validates (tilegrid instance <-> type, site-key inventory from the
segbits names + optional `dump_sitetypes` dump, DB-key existence via
`check.Database`) rather than converting coordinates.

Empty tile types (`segbits_dsp.db`, `segbits_cmac.db`: 0 bytes) are
reserved vocabulary pending documentation -- a database gap, not a
naming blocker; the tools degrade gracefully (the format chapter lists
them).

**Assembly.**  `fasm2frames` is the inverse direction: FASM text ->
per-feature bit assignments -> frames (library `python/fasmasm.py`,
CLI `python/fasm2frames.py`):

```
python3 generic/python/fasm2frames.py (--die <die> |
    --db database/prjuray-db-ultrascaleplus --die xcku3p
    --arch UltraScalePlus) design.fasm [--frm out.frm]
    [--npz out.npz] [--sparse] [--report FILE] [--baseline FILE]
    [--census] [--muxgroups DIR]
    [--sitetypes build/meta/sitetypes/<die>.txt] [--standard]
    [--tile-type REGEX] [--roi-x1 .. --roi-y2 N]
    [--required FILE] [--no-required] [--raw-bits FILE]
```

Every line resolves against the tilegrid + the database (unknown
tiles and features are collected and reported together, then the run
fails); `--muxgroups DIR` runs the Stage 3B semantic validator over
the resolved lines BEFORE writing -- violations abort the assembly
(exit 1).  The US+ defaults materialize out of band
(`defaults_<type>.db`): every region's defaults are set unless a
feature assigns that bit (feature-set > feature-clear > default; a
conflict is two features disagreeing on a physical bit -- the issue
#24 rule, spec 7-Q9), and shared regions use the every-owner rule (a
default bit materializes only when every owning region's type lists
it -- bit2fasm `--skip-defaults`' accounting).  The `.frm` output is
prjxray's convention (`0x<addr> <w0>,...,<w92>`); the `.npz` is the
bits.npz design-directory shape (far/word/bit), readable back through
`check.py --designs`.  `--tile-type`/`--roi` are line filters like
bit2fasm's reading filters (dropped lines are counted in the report;
ROI frame-set assembly is 5C).  `--standard` accepts the escaped
view (unescaped before resolution); the database's `[i]=0` zero-bit
names resolve as feature keys, and an explicit 0 that is no DB name
is the counted FASM no-op.  A site key the inventory does not know is
a warning, never a failure (spec 7-Q5; `--sitetypes` extends the
inventory with the `dump_sitetypes.tcl` dump).

**required_features.**  The US+ analogue of 7-series' per-part
required-features file, exported from the per-die baseline:

```
python3 generic/python/export_required_features.py --die <die>
```

The baseline bits features explain become `required_features.fasm`
(one line per tile instance -- the features a writer must not clear);
the bits no feature explains go to the documented raw-bits sidecar
`required_bits_<die>.txt` (one `0x<far> <word> <bit>` line each --
the honest answer to "the baseline has bits the vocabulary doesn't
name").  Both are staged by `export_db.sh` when present and
auto-discovered by `fasm2frames` (`--required` / `--raw-bits`
override; `--no-required` disables).

Pilot gates (Vivado machine, spec 6.2): **G5-1** fresh-bitstream
disassembly; **G5-2** corpus round-trip frames -> FASM -> frames
bit-exact (the unit-level half lands in `tests/test_fasm2frames.py`;
undocumented and unowned bits are carried as `unknown_bit` /
`unowned_bit` annotations and set again by `fasm2frames`); **G5-3**
baseline/required_features (`fasm2frames --baseline
<baseline_crc.bit>` with zero design features: residual 0);
**G5-4** defaults materialization census (`--census`: exact
per-region set equality, totals 0/0, the report carrying the
machine-readable per-region evidence table); **G5-5** mux rejection;
**G5-6** publish staging.  Two visibility counters ride along with
every run: sidecar bits outside every tile region (written as-is --
tileless-row baseline bits can only come from the sidecar -- flagged
with counts and examples), and the **G5-2 watch item**: shared bits
default for some owners only are blocked by the every-owner rule
while disassembly documents them (any-owner) without a feature line --
zero on all 13 published dies at 5B review (a cross-type shared-bit
defaults scan; 2.55M shared bits on xcku3p), so re-run `--census`
after any database refresh and investigate a nonzero count.  The
`.bit` container writer (the droppable
5B2 stretch) is not implemented: no per-part IDCODE source exists in
the repository (the databases carry the register sequence, not part
data), its validation (G5-7) is a pilot-day gate, and the frames
interface (`.frm`/`.npz`) is what the round-trip story consumes --
it lands with a consumer.

## Configuration registers and bitstream options

Outside the configuration frames a bitstream is a sequence of type 1/2
packets writing configuration registers (`python/bitstream.py` parses them).
`tcl/regfuzz.tcl` writes many bitstreams of one design with random
`BITSTREAM.*` option values and `python/regdb.py` correlates the options with
the register values:

* `registers.db`: `<option>=<value> <REG>#<n>:<bit> ...` - register bits
  (register name, n-th write of that register in the bitstream) set by an
  option value.
* `registers.txt`: the register write sequence with the bits that are fixed.

CMD (command codes), FAR (frame address), IDCODE, CRC and FDRI/MFWR (frame
data) are defined by their meaning.  Options that change configuration frame
bits (unused pin pulls, configuration pin pulls, ...) are found by
`python/optionbits.py` and stored as features of the tiles owning those bits
in `segbits_opt_<tile type>.db` (`<TYPE>.BITSTREAM.<option>=<value>`).

`python/check.py --registers` checks register writes as well as frames.

## Cross-check against prjxray-db (Series7)

`python/xcheck_prjxray.py` compares the Series7 results with a prjxray-db
checkout (e.g. the openXC7 fork `https://github.com/openXC7/prjxray-db`, the
revision pinned by openXC7's toolchain-nix / toolchain-installer):

```
python3 generic/python/xcheck_prjxray.py --prjxray-db <prjxray-db> \
    --out build/xcheck/prjxray.md [--build build] [--db build/db/Series7]
```

For every prjxray device whose die (`python/dies.py`) has a tile grid it
compares each tile's CLB_IO_CLK / BLOCK_RAM `baseaddr/frames/offset/words`
with our region (offset and size x 32 bits), listing mismatches per tile type,
regions missing in ours and grid columns / clock region rows whose frame
address differs.  It then maps the prjxray `segbits_<type>[.block_ram].db`
bits onto our region coordinates and lists prjxray bits used by no feature or
default of ours (candidate undocumented bits), our bits unknown to prjxray, and
feature correspondences (`INT_L.EE2BEG0.LOGIC_OUTS_L0` =
`INT_L.LOGIC_OUTS_L0->EE2BEG0`, or identical set bits).

`--tilegrid-only` skips the bits.  With `--arch UltraScalePlus` (or
`UltraScale`) and `--prjxray-db` pointing at a prjuray-db checkout
(`https://github.com/SymbiFlow/prjuray-db`, devices named by part, e.g.
`zynqusp/xczu3eg-sfvc784-1-e` = our die `xazu2eg`) the tile grids are
compared the same way (tile grid only).  `--connectivity [DIR]` adds a
"Tile connectivity" section comparing the connectivity export (see
above, `DIR` default `<db>/connectivity`) against the prjxray-db
checkouts: per-type pip / wire counts, per-pip flag diffs and tileconn
pair diffs -- the G2 validation gate.  `--site-types [DIR]` adds a
"Site types" section comparing the site-type export (see above, `DIR`
default `<db>/sitetypes`, both the flat prjxray-db and the old
prjuray-db `site_types/` layout) per shared site type: `site_pins`
name + direction sets and `site_pips` key / from-to diffs -- the G3-3
validation gate (our additive `bels` field is ignored).
`--package-pins [DIR]` adds a "Package pins" section comparing the
package-pin export (see above, `DIR` default `<db>/packagepins`)
against the prjxray-db / prjuray-db checkouts per shared part
directory: `pin -> (bank, site, tile, pin_function)` tuples, ok /
missing / extra / field-diff -- the G4-5 validation gate.  The old
prjuray-db quirks are classified, not counted as diffs: its SYSMONE4
rows carry an empty bank (ours: `-`), and it silently dropped the
fabric-GT rows whose `get_sites` was empty -- pins only in ours with
a transceiver-class site / tile are those drops.
