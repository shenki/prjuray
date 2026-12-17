#!/bin/bash
# Stage the published part of one architecture's bit database into a
# directory (a prjuray-db-<arch> repository checkout), without mkdb's working
# files (cache/, counts_*, unexplained_*, *.bak-*, evidence.json, ...).
#
#   generic/export_db.sh <arch> <outdir> <source commit>
#   generic/export_db.sh UltraScalePlus build/publish/prjuray-db-ultrascaleplus 1b36ac3
#
# Copies segbits_*.db, defaults_*.db, registers.{db,txt}, per die
# tilegrid.json + colmap.json, the connectivity / site-type / mux-group
# exports (when run) and the per part package_pins.csv files (when the
# package-pin export was run), and writes README.md (provenance, dies
# and devices, per die check numbers from build/logs/check_<die>.log)
# and COPYING (CC0, as prjuray-db).  Existing database files in <outdir>
# are replaced; its .git is left alone.
set -eu
if [ $# -ne 3 ]; then
    echo "usage: $0 <arch> <outdir> <source commit>" >&2
    exit 2
fi
arch=$1
out=$2
commit=$3
top=$(cd "$(dirname "$0")/.." && pwd)
db=$top/build/db/$arch
[ -d "$db" ] || { echo "no database $db" >&2; exit 1; }
mkdir -p "$out"
find "$out" -mindepth 1 -maxdepth 1 ! -name .git -exec rm -rf {} +

cp -p "$db"/segbits_*.db "$db"/defaults_*.db "$db"/registers.db "$db"/registers.txt "$out"/
dies=()
for d in "$db"/*/; do
    die=$(basename "$d")
    [ -f "$d/tilegrid.json" ] || continue
    dies+=("$die")
    mkdir -p "$out/$die"
    cp -p "$d/tilegrid.json" "$d/colmap.json" "$out/$die/"
    # Required features (generic/python/export_required_features.py):
    # the per-die required_features.fasm + required_bits_<die>.txt
    # raw-bits sidecar derived from the die baseline (spec 5B, gate
    # G5-6).  Absent when the export has not been run for this
    # architecture.
    if [ -f "$d/required_features.fasm" ]; then
        cp -p "$d/required_features.fasm" "$out/$die/"
    fi
    if [ -f "$d/required_bits_$die.txt" ]; then
        cp -p "$d/required_bits_$die.txt" "$out/$die/"
    fi
done
# Tile connectivity (generic/dump_connectivity.sh + export_connectivity.py):
# arch-level tile_type_*.json / tileconn.json, per-die tileconn and the
# nextpnr-shape tilegrid adapter.  Absent when the connectivity export has
# not been run for this architecture.
conn=$db/connectivity
if [ -d "$conn" ]; then
    find "$conn" -maxdepth 1 -name 'tile_type_*.json' \
        -exec cp -p {} "$out/" \;
    if [ -f "$conn/tileconn.json" ]; then
        cp -p "$conn/tileconn.json" "$out/"
    fi
    for d in "$conn"/*/; do
        [ -d "$d" ] || continue
        die=$(basename "$d")
        mkdir -p "$out/$die"
        find "$d" -maxdepth 1 -type f \
            \( -name 'tileconn.json' -o -name 'tilegrid_nextpnr.json' \) \
            -exec cp -p {} "$out/$die/" \;
    done
fi
# Site types / BEL definitions (generic/dump_sitetypes.sh +
# export_sitetypes.py): arch-level site_type_*.json in the flat
# prjxray-db family layout and the wire_intents.json scaffold.  Absent
# when the site-type export has not been run for this architecture.
# NOTE: these are prjxray-schema site files, NOT the nextpnr
# --metadata site_type format (spec 2.2.3 -- the README table says so).
# Mux groups (generic/python/export_muxgroups.py): arch-level
# muxgroup_*.json from the segbits SP-feature correlations, staged
# from the same sitetypes directory (spec 4.5); never mask_*.db --
# that name means tile bit-ownership in this ecosystem (spec 1.2.2).
sitestypes=$db/sitetypes
if [ -d "$sitestypes" ]; then
    find "$sitestypes" -maxdepth 1 -name 'site_type_*.json' \
        -exec cp -p {} "$out/" \;
    find "$sitestypes" -maxdepth 1 -name 'muxgroup_*.json' \
        -exec cp -p {} "$out/" \;
    if [ -f "$sitestypes/wire_intents.json" ]; then
        cp -p "$sitestypes/wire_intents.json" "$out/"
    fi
fi
# Package pins (generic/dump_packagepins.sh + export_packagepins.py):
# per part/package package_pins.csv, staged into the prjxray-db
# per-device-directory layout nested under the die directories
# (<die>/<part>/package_pins.csv -- the old prjuray-db US+ precedent,
# the die association kept because one die dir covers multiple
# devices).  Absent when the package-pin export has not been run.
pinsrc=$db/packagepins
if [ -d "$pinsrc" ]; then
    python3 - "$pinsrc" "$out" "$top/build/meta/die_groups.json" \
        "$top/build/meta/parts.txt" <<'PYEOF'
import json, os, shutil, sys
src, out, groups_path, parts_path = sys.argv[1:5]
groups = json.load(open(groups_path))
# part -> die from the die registry: the devices of a group, their
# parts from parts.txt (never hardcoded).
dev_parts = {}
if os.path.exists(parts_path):
    for line in open(parts_path):
        p = line.split()
        if len(p) >= 5:
            dev_parts.setdefault(p[3], []).append(p[0])
else:
    # Loud, not silent: without parts.txt only the die_groups
    # canonical part of each device can be mapped to its die.
    print('package_pins: WARNING: no parts.txt at publish time -- '
          'staging only the canonical part of each device (the other '
          'speed-grade part directories get no package_pins.csv)',
          file=sys.stderr)
parts_of = {}
for g in groups:
    die = g['devices'][0]['device']
    for d in g['devices']:
        for part in dev_parts.get(d['device'], [d.get('part')]):
            parts_of[part] = die
n = 0
for name in sorted(os.listdir(src)):
    if not name.endswith('.csv'):
        continue
    die = parts_of.get(name[:-len('.csv')])
    if die is None:
        print(f'package_pins: {name}: no die for the part',
              file=sys.stderr)
        continue
    dst = os.path.join(out, die, name[:-len('.csv')])
    os.makedirs(dst, exist_ok=True)
    shutil.copy(os.path.join(src, name),
                os.path.join(dst, 'package_pins.csv'))
    n += 1
print(f'staged {n} package_pins.csv files')
PYEOF
fi

cp "$top/generic/export/CC0-1.0.txt" "$out/COPYING"

built=$(find "$db" -maxdepth 1 -name 'segbits_*.db' -printf '%TY-%Tm-%Td %TH:%TM\n' | sort | tail -n 1)
python3 - "$arch" "$out" "$commit" "$built" "$top" "${dies[@]}" <<'EOF'
import glob, json, os, re, statistics, sys
arch, out, commit, built, top = sys.argv[1:6]
dies = sys.argv[6:]
groups = json.load(open(os.path.join(top, 'build/meta/die_groups.json')))
devices = {}
for g in groups:
    names = sorted({d['device'] for d in g['devices']})
    for die in dies:
        if die in names:
            devices[die] = names
rows = []
for die in dies:
    p = os.path.join(top, 'build/logs', f'check_{die}.log')
    undoc, unowned = [], 0
    if os.path.exists(p):
        for line in open(p):
            m = re.search(r'unowned (\d+) undocumented \d+ bits (\d+)', line)
            if m:
                unowned += int(m.group(1))
                undoc.append(int(m.group(2)))
    med = int(statistics.median(undoc)) if undoc else '-'
    rows.append(f'| {die} | {", ".join(devices.get(die, [die]))} | '
                f'{len(undoc)} | {med} | {unowned} |')
nseg = len([f for f in os.listdir(out) if f.startswith('segbits_')])
nconn = len([f for f in os.listdir(out) if f.startswith('tile_type_')])
nsitest = len([f for f in os.listdir(out)
               if f.startswith('site_type_')])
nmux = len([f for f in os.listdir(out) if f.startswith('muxgroup_')])
npins = len(glob.glob(os.path.join(out, '*', '*',
                                   'package_pins.csv')))
connrows = ''
if nconn:
    connrows = (
        '| `tile_type_<tiletype>.json` ({nconn} files) | per tile type: '
        'wires, tile PIPs (src / dst wire, direction, pseudo, invert) and '
        'the site-pin to wire mapping, in the prjxray-db schema '
        '(tile connectivity) |\n'
        '| `tileconn.json` | inter-tile connectivity: the wires of '
        'grid-adjacent tiles that share an electrical node '
        '(prjxray-db schema) |\n'
        '| `<die>/tilegrid_nextpnr.json` | per die: the tile grid in the '
        'nextpnr tilegrid shape (Vivado grid coordinates, site lists), '
        'next to the bit-range `tilegrid.json` |\n'
    ).format(nconn=nconn)
siterows = ''
if nsitest:
    siterows = (
        '| `site_type_<sitetype>.json` ({nsitest} files) | per site '
        'type: site pins (direction), intra-site site PIPs (`<BEL>:'
        '<pin>` keys) and the BEL list (type, routing), in the '
        'prjxray-db schema plus an additive `bels` field. These are '
        'prjxray-schema site files, *not* the nextpnr `--metadata` '
        'site_type format |\n'
    ).format(nsitest=nsitest)
wirerows = ''
if os.path.exists(os.path.join(out, 'wire_intents.json')):
    wirerows = (
        '| `wire_intents.json` | wire-intent scaffold: the full '
        'nextpnr intent table with empty tiles (every wire resolves '
        'to GENERIC) |\n'
    )
muxrows = ''
if nmux:
    muxrows = (
        '| `muxgroup_<tiletype>.json` ({nmux} files) | per tile type: '
        'the input mux groups -- every routing-BEL output mux with its '
        'inputs and the configuration bits each input selects '
        '(`set` / `clear` lists copied from the segbits database, '
        '`!` bits -> `clear`; multi-site tile types carry an additive '
        '`instance_bits` map with every contributing site instance\'s '
        'own bits). Mutual exclusion: at most one input of '
        'a group may be selected per site instance; a `parked` group '
        '(the INT interconnect muxes) also allows no input selected |\n'
    ).format(nmux=nmux)
pinrows = ''
if npins:
    pinrows = (
        '| `<die>/<part>/package_pins.csv` ({npins} files) | per '
        'part/package: the package pin -> IO bank / site / tile / '
        'pin-function map (prjxray-db schema). Only site-mapped pins '
        'are listed: pins the object model does not map to a site '
        '(transceiver lanes on parts where `get_sites` returns none -- '
        'the old prjuray-db dropped them silently) are counted in the '
        'export report, not exported |\n'
    ).format(npins=npins)
nreq = len(glob.glob(os.path.join(out, '*', 'required_features.fasm')))
reqrows = ''
if nreq:
    reqrows = (
        '| `<die>/required_features.fasm` ({nreq} files) | per die: '
        'the always-on features derived from the die baseline '
        '(export_required_features.py) -- the features a bitstream '
        'writer must not clear -- plus the `required_bits_<die>.txt` '
        'raw-bits sidecar of the baseline bits no feature explains '
        '(fasm2frames applies it as a defaults-like layer) |\n'
    ).format(nreq=nreq)
readme = f"""# prjuray-db-{arch.lower()}: {arch} bit database

Bitstream documentation database for the AMD (Xilinx) {arch} dies available
in the **Vivado 2025.2 WebPACK** edition. It was generated by the
architecture independent `generic/` flow of
[Project U-Ray](https://github.com/mithro/prjuray) (source commit
`{commit}`, database built {built}).

This is a **work in progress** snapshot: the database does not yet explain
every set bit (see the table below). The repository only holds generated data;
issues, pull requests and the other GitHub features are turned off. Please
send reports and changes to the Project U-Ray repository.

## Contents

| File | Contents |
| ---- | -------- |
| `segbits_<tiletype>.db` ({nseg} files) | one line per feature: `<TILETYPE>.<feature> <bit> [<bit> ...]`. A bit is `<frame>_<bit>`: the frame within the tile and the bit within the tile's part of that frame. A `!` prefix marks a bit that must be clear |
| `defaults_<tiletype>.db` | bits that are set when a feature is *not* used |
| `registers.db`, `registers.txt` | configuration register settings (`BITSTREAM.*` properties) |
| `<die>/tilegrid.json` | per die: every tile with its type, grid position and bit ranges (frame base address, frame count, bit offset and bit count within the frames) |
| `<die>/colmap.json` | per die: grid column to frame column map |
""" + connrows + siterows + muxrows + wirerows + pinrows + reqrows + """

Tile types found only at the bottom and top edge of a clock region row, which
have a different layout at each edge, split into two types: the top instances
get `<type>@TOP` (e.g. `RIOB18_SING@TOP`). An empty `segbits_*.db` file is a
tile type with no bits explained yet.

## Dies, devices and status

Devices that share a die share its tile grid and bit database. Each die is
checked against held-out designs that were not used to build the
database. A set bit is *undocumented* when no feature of the design
explains it, and *unowned* when no tile of the tile grid covers it.

| Die | Devices | Designs checked | Median distinct undocumented bits per design | Unowned bits (all designs) |
| --- | ------- | --------------- | -------------------------------------------- | -------------------------- |
""" + '\n'.join(rows) + """

## License

The database is released under CC0 1.0 Universal (see `COPYING`), like
[f4pga/prjuray-db](https://github.com/f4pga/prjuray-db).
"""
open(os.path.join(out, 'README.md'), 'w').write(readme)
EOF
echo "$arch: $(find "$out" -type f ! -path '*/.git/*' | wc -l) files, $(du -sh --exclude=.git "$out" | cut -f1)"
