#!/bin/bash
# Site-type / BEL dump for dies (build/meta/sitetypes/<die>.txt, read
# by python/export_sitetypes.py), one Vivado at a time under vrun.sh,
# following dump_connectivity.sh:
#   generic/dump_sitetypes.sh [--instances N] [--arch ARCH]
#       [--raw-dir DIR] [--no-export] <die>...
# The part is the one of the die's tiles TSV (first line: "part <part>
# ...").  --instances is the per-type sample count (default 2: the
# site-type invariance check, pilot gate G3-1, needs >= 2).  A die
# counts as dumped only when the Vivado run exits 0 and leaves a
# non-empty output (a crashed dump keeps its .tmp for post-mortem);
# after the dumps, the dies are exported together with
# export_sitetypes.py (with the wire_intents.json scaffold) unless
# --no-export, and its exit code is propagated.
set -u
G=$(cd "$(dirname "$0")" && pwd)
B=${URAY_BUILD:-$(cd "$G/.." && pwd)/build}
instances=2
arch=''
rawdir="$B/meta/sitetypes"
export_=1
while [ $# -gt 0 ]; do
    case "$1" in
        --instances) instances=$2; shift 2 ;;
        --arch) arch=$2; shift 2 ;;
        --raw-dir) rawdir=$2; shift 2 ;;
        --no-export) export_=0; shift ;;
        *) break ;;
    esac
done
if [ $# -eq 0 ]; then
    echo "usage: $0 [--instances N] [--arch ARCH]" >&2
    echo "       [--raw-dir DIR] [--no-export] <die>..." >&2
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
    log=$B/logs/sitetypes_$die.log
    "$G/vrun.sh" sitetype-$die 8G bash -c \
        "source \${VIVADO_SETTINGS:-/opt/xilinx/Vivado/2025.2/settings64.sh} && \
         vivado -mode batch -nojournal -log $log.vivado \
         -source $G/tcl/dump_sitetypes.tcl -tclargs $part $out.tmp \
         $instances" \
        > "$log" 2>&1
    vrc=$?
    if [ "$vrc" = 0 ] && [ -s "$out.tmp" ]; then
        mv "$out.tmp" "$out"
        echo "$die: $(wc -l < "$out") site-type records"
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
    python3 "$G/python/export_sitetypes.py" --arch "$arch" \
        --dies "$(IFS=,; echo "${dones[*]}")" --raw-dir "$rawdir" \
        --wire-intents
    erc=$?
    if [ "$erc" != 0 ]; then
        echo "export failed (status $erc)"
        rc=$erc
    fi
fi
exit $rc