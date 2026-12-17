#!/bin/bash
# Tile connectivity dump for dies (build/meta/connectivity/<die>.txt, read
# by python/export_connectivity.py), one Vivado at a time under vrun.sh,
# following dump_bonded.sh:
#   generic/dump_connectivity.sh [--regex RE] [--instances N]
#       [--arch ARCH] [--raw-dir DIR] [--package-pins] [--no-export]
#       <die>...
# The part is the one of the die's tiles TSV (first line: "part <part>
# ...").  --regex is a Tcl regexp limiting the tile types dumped (the
# pilot's tiered coverage), --instances is the per-type sample count for
# the type invariance check (pilot gate G1-3), --package-pins dumps the
# Stage 4 hook records.  A die counts as dumped only when the Vivado run
# exits 0 and leaves a non-empty output (a crashed dump keeps its .tmp
# for post-mortem); after the dumps, the dies are exported together with
# export_connectivity.py unless --no-export, and its exit code is
# propagated.
set -u
G=$(cd "$(dirname "$0")" && pwd)
B=${URAY_BUILD:-$(cd "$G/.." && pwd)/build}
regex='.*'
regex_set=0
instances=1
arch=''
rawdir="$B/meta/connectivity"
export_=1
pkg=''
while [ $# -gt 0 ]; do
    case "$1" in
        --regex) regex=$2; regex_set=1; shift 2 ;;
        --instances) instances=$2; shift 2 ;;
        --arch) arch=$2; shift 2 ;;
        --raw-dir) rawdir=$2; shift 2 ;;
        --package-pins) pkg=package-pins; shift ;;
        --no-export) export_=0; shift ;;
        *) break ;;
    esac
done
if [ $# -eq 0 ]; then
    echo "usage: $0 [--regex RE] [--instances N] [--arch ARCH]" >&2
    echo "       [--raw-dir DIR] [--package-pins] [--no-export] <die>..." >&2
    exit 2
fi
mkdir -p "$rawdir" "$B/logs"
rc=0
dones=()
for die in "$@"; do
    part=$(awk '$1 == "part" {print $2; exit}' "$B/meta/tiles/$die.tsv")
    if [ -z "$part" ]; then
        echo "$die: no part in $B/meta/tiles/$die.tsv"
        rc=2
        continue
    fi
    out=$rawdir/$die.txt
    log=$B/logs/connectivity_$die.log
    "$G/vrun.sh" conn-$die 12G bash -c \
        "source \${VIVADO_SETTINGS:-/opt/xilinx/Vivado/2025.2/settings64.sh} && \
         vivado -mode batch -nojournal -log $log.vivado \
         -source $G/tcl/dump_connectivity.tcl -tclargs $part $out.tmp \
         '$regex' $instances $pkg" \
        > "$log" 2>&1
    vrc=$?
    if [ "$vrc" = 0 ] && [ -s "$out.tmp" ]; then
        mv "$out.tmp" "$out"
        echo "$die: $(wc -l < "$out") connectivity records"
        dones+=("$die")
    else
        echo "$die: failed (vrun status $vrc), kept $out.tmp for" \
            "post-mortem, see $log"
        rc=1
    fi
done
if [ "$export_" = 1 ] && [ ${#dones[@]} -gt 0 ]; then
    if [ -z "$arch" ]; then
        echo "no --arch: skipping the export"
        exit $rc
    fi
    types=()
    [ "$regex_set" = 1 ] && types=(--types "$regex")
    python3 "$G/python/export_connectivity.py" --arch "$arch" \
        --dies "$(IFS=,; echo "${dones[*]}")" --raw-dir "$rawdir" \
        --tilegrid-adapter ${types[@]+"${types[@]}"}
    erc=$?
    if [ "$erc" != 0 ]; then
        echo "export failed (status $erc)"
        rc=$erc
    fi
fi
exit $rc