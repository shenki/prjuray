#!/bin/bash
# Package-pin dump for parts (build/meta/packagepins/<part>.txt, read
# by python/export_packagepins.py), one Vivado at a time under vrun.sh,
# following dump_sitetypes.sh:
#   generic/dump_packagepins.sh [--arch ARCH] [--raw-dir DIR]
#       [--no-export] [--parts p1,p2,...] [--dies d1,d2,...]
#       <part-or-die>...
# Positional args are dies (the flow's unit): each expands to the
# canonical part of every (device, package) group of the die -- the
# speed-grade invariance finding (prjxray-db publishes byte-identical
# package_pins.csv across the grades of a package, so one dump per
# (device, package) suffices) -- via python/dies.py +
# python/packagepins.py over build/meta/parts.txt; --dies / --parts
# list dies / parts explicitly.  A part counts as dumped only when the
# Vivado run exits 0 and leaves a non-empty output (a crashed dump
# keeps its .tmp for post-mortem); after the dumps, the done parts are
# exported together with export_packagepins.py (unless --no-export),
# and its exit code is propagated.
set -u
G=$(cd "$(dirname "$0")" && pwd)
B=${URAY_BUILD:-$(cd "$G/.." && pwd)/build}
arch=''
rawdir="$B/meta/packagepins"
export_=1
parts=''
dies=''
while [ $# -gt 0 ]; do
    case "$1" in
        --arch) arch=$2; shift 2 ;;
        --raw-dir) rawdir=$2; shift 2 ;;
        --no-export) export_=0; shift ;;
        --parts) parts=$2; shift 2 ;;
        --dies) dies=$2; shift 2 ;;
        *) break ;;
    esac
done
if [ $# -eq 0 ] && [ -z "$parts" ] && [ -z "$dies" ]; then
    echo "usage: $0 [--arch ARCH] [--raw-dir DIR] [--no-export]" >&2
    echo "       [--parts p1,p2,...] [--dies d1,d2,...] <part-or-die>..." >&2
    exit 2
fi
mkdir -p "$rawdir" "$B/logs"

# Resolve the die / part specs to the parts to dump: a die becomes the
# canonical part of each of its (device, package) groups, anything else
# is taken as a part (the exporter validates it).  The shell stays the
# only Vivado-facing piece; the expansion is the same dies.py /
# parts.txt logic the exporter uses.
specs=''
add() {
    if [ -z "$specs" ]; then specs=$1; else specs="$specs $1"; fi
}
if [ -n "$parts" ]; then
    for s in $(printf '%s' "$parts" | tr ',' ' '); do add "$s"; done
fi
if [ -n "$dies" ]; then
    for s in $(printf '%s' "$dies" | tr ',' ' '); do add "$s"; done
fi
for s in "$@"; do add "$s"; done
if [ -z "$specs" ]; then
    echo "no parts / dies given" >&2
    exit 2
fi
dumpparts=$(URAY_BUILD="$B" python3 -c '
import sys
sys.path.insert(0, sys.argv[1])
try:
    import dies
    dl = dies.load()
except Exception:
    dl = {}
import packagepins
out = []
seen = set()
for spec in sys.argv[2:]:
    cand = packagepins.canonical_parts(dl[spec].parts) \
        if spec in dl else [spec]
    for c in cand:
        if c not in seen:
            seen.add(c)
            out.append(c)
print(" ".join(out))
' "$G/python" $specs)
if [ $? -ne 0 ] || [ -z "$dumpparts" ]; then
    echo "cannot resolve the die / part list (need" \
        "$B/meta/die_groups.json + parts.txt for dies)" >&2
    exit 2
fi

rc=0
dones=()
for part in $dumpparts; do
    out=$rawdir/$part.txt
    log=$B/logs/packagepins_$part.log
    "$G/vrun.sh" pkgpins-$part 4G bash -c \
        "source \${VIVADO_SETTINGS:-/opt/xilinx/Vivado/2025.2/settings64.sh} && \
         vivado -mode batch -nojournal -log $log.vivado \
         -source $G/tcl/dump_packagepins.tcl -tclargs $part $out.tmp" \
        > "$log" 2>&1
    vrc=$?
    if [ "$vrc" = 0 ] && [ -s "$out.tmp" ]; then
        mv "$out.tmp" "$out"
        echo "$part: $(wc -l < "$out") package-pin records"
        dones+=("$part")
    else
        echo "$part: failed (vrun status $vrc), kept $out.tmp for" \
            "post-mortem, see $log"
        rc=1
    fi
done
if [ "$export_" = 1 ] && [ ${#dones[@]} -gt 0 ]; then
    if [ -z "$arch" ]; then
        echo "no --arch: skipping the export"
        exit $rc
    fi
    python3 "$G/python/export_packagepins.py" --arch "$arch" \
        --parts "$(IFS=,; echo "${dones[*]}")" --raw-dir "$rawdir"
    erc=$?
    if [ "$erc" != 0 ]; then
        echo "export failed (status $erc)"
        rc=$erc
    fi
fi
exit $rc