#!/usr/bin/env bash
# Copyright 2020-2026 F4PGA Authors
# SPDX-License-Identifier: Apache-2.0
# run_golden_diff.sh — DSP48E2 rung-1 golden-diff runner (prjuray).
#
# Pattern: Yosys techlibs/xilinx/tests/test_dsp_model.sh (ISC).  The
# vendor reference is compiled AS-IS (never edited):
#
#   ref  = AMD XilinxUnisimLibrary DSP48E2.v — Apache-2.0, Vivado 2020.1
#          baseline (2020-07-22 commit).  Locate it via UNISIM_DIR (a
#          directory containing DSP48E2.v + glbl.v); the default is the
#          clean-license clone this track was planned against:
#          /tmp/opencode/priorart/unisimlib/verilog/src/unisims
#   uut  = models/dsp48e2/dsp48e2_func.v (this repo, Apache-2.0)
#
# Each case = one generated wrapper top (tb_dsp48e2_core with parameter
# overrides + a stimulus mode), iverilog-compiled, compared output-port
# by output-port with 4-state equality after every clock.
#
# Usage:
#   ./run_golden_diff.sh [case-substring-filter]
#
# Environment (all optional; every fallback below is this machine's
# Stage-1 layout — any other host just sets the env vars):
#   IVERILog | ICARUS_BIN  Icarus compiler (else: iverilog on PATH)
#   VVP                    vvp runner (else: next to iverilog, else PATH)
#   UNISIM_DIR             dir with DSP48E2.v + ../glbl.v
#                          (fallback: /tmp/opencode/priorart/unisimlib/...)
#   GOLDEN_WORK            work/log directory
#                          (fallback: /tmp/opencode/dsp48stage1/golden)
#
# Exit: 0 when every selected case prints GOLDEN_PASS.

set -euo pipefail

HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(cd "$HERE/../../.." && pwd)
MODEL="$REPO/models/dsp48e2/dsp48e2_func.v"
CORE="$HERE/tb_dsp48e2_core.v"
# env-overridable; the fallback is this machine's Stage-1 work dir
WORK=${GOLDEN_WORK:-/tmp/opencode/dsp48stage1/golden}

# env-overridable; the fallback is the clean-license unisim clone this
# track was planned against (see header)
UNISIM_DIR=${UNISIM_DIR:-/tmp/opencode/priorart/unisimlib/verilog/src/unisims}
REF_DSP="$UNISIM_DIR/DSP48E2.v"
REF_GLBL="$UNISIM_DIR/../glbl.v"
IVERILog=${IVERILog:-${ICARUS_BIN:-}}
if [ -z "$IVERILog" ]; then
  IVERILog=$(command -v iverilog || true)
fi
if [ -z "$IVERILog" ]; then
  echo "SKIP: no iverilog on PATH (set IVERILog/ICARUS_BIN)" >&2
  exit 2
fi
# vvp ships next to iverilog; allow an explicit VVP override
VVP=${VVP:-}
if [ -z "$VVP" ]; then
  VVP="$(dirname "$IVERILog")/vvp"
  if [ ! -x "$VVP" ]; then
    VVP=$(command -v vvp || true)
  fi
fi
if [ -z "$VVP" ] || [ ! -x "$VVP" ]; then
  echo "SKIP: no vvp simulator runner (set VVP)" >&2
  exit 2
fi
if [ ! -f "$REF_DSP" ] || [ ! -f "$REF_GLBL" ]; then
  echo "SKIP: unisim reference not found under UNISIM_DIR=$UNISIM_DIR" >&2
  exit 2
fi

mkdir -p "$WORK"
FILTER=${1:-}
PASS=0
FAIL=0
SKIP=0

# run_case <name> <mode> [PARAM=VALUE ...]
# PARAM names are tb_dsp48e2_core P_* parameters minus the P_ prefix
# (e.g. AREG=2 USE_SIMD='"TWO24"' — quoted strings pass through).
run_case() {
  local name=$1 mode=$2
  shift 2
  local wraps="$WORK/wrap_$name.v"
  local params="$WORK/params_$name.tmp"
  {
    echo "    .S_NAME(\"$name\"), .S_MODE(\"$mode\"),"
    local kv
    for kv in "$@"; do
      local p=${kv%%=*}
      local v=${kv#*=}
      # quote bare identifiers (string parameters); leave sized
      # constants (0, 1'b1, 48'h...), {..} and quoted strings alone
      if [[ "$v" =~ ^[A-Za-z_] ]]; then
        v="\"$v\""
      fi
      echo "    .P_$p($v),"
    done
  } > "$params"
  sed -i '$ s/,$//' "$params"   # no trailing comma in Verilog-2005
  {
    echo "module case_$name;"
    echo "  tb_dsp48e2_core #("
    cat "$params"
    echo "  ) core();"
    echo "endmodule"
  } > "$wraps"
  local log="$WORK/log_$name.txt"
  if "$IVERILog" -s "case_$name" -o "$WORK/sim_$name" \
       "$wraps" "$CORE" "$MODEL" "$REF_DSP" "$REF_GLBL" \
       > "$log" 2>&1 && \
     "$VVP" -N "$WORK/sim_$name" >> "$log" 2>&1; then
    if grep -q "GOLDEN_PASS $name" "$log"; then
      PASS=$((PASS + 1))
      echo "PASS $name"
    else
      FAIL=$((FAIL + 1))
      echo "FAIL $name (no GOLDEN_PASS marker)"
      tail -5 "$log"
    fi
  else
    # a non-zero vvp exit with the guard message is the param-legality
    # gate firing (negative cases assert on it themselves)
    if grep -q "GOLDEN_FAIL" "$log"; then
      FAIL=$((FAIL + 1))
      echo "FAIL $name"
      tail -8 "$log"
    else
      FAIL=$((FAIL + 1))
      echo "FAIL $name (compile/run error)"
      tail -8 "$log"
    fi
  fi
}

run_guard() {
  # negative case: an illegal parameter set must abort BOTH models via
  # the model's time-0 legality gate before any comparison happens.
  local name=$1
  shift
  local wraps="$WORK/wrap_$name.v"
  local params="$WORK/params_$name.tmp"
  {
    echo "    .S_NAME(\"$name\"), .S_MODE(\"rand\"),"
    local kv
    for kv in "$@"; do
      local v=${kv#*=}
      if [[ "$v" =~ ^[A-Za-z_] ]]; then
        v="\"$v\""
      fi
      echo "    .P_${kv%%=*}($v),"
    done
  } > "$params"
  sed -i '$ s/,$//' "$params"
  {
    echo "module case_$name;"
    echo "  tb_dsp48e2_core #("
    cat "$params"
    echo "  ) core();"
    echo "endmodule"
  } > "$wraps"
  local log="$WORK/log_$name.txt"
  if "$IVERILog" -s "case_$name" -o "$WORK/sim_$name" \
       "$wraps" "$CORE" "$MODEL" "$REF_DSP" "$REF_GLBL" \
       > "$log" 2>&1 && "$VVP" -N "$WORK/sim_$name" >> "$log" 2>&1; then
    :
  fi
  if grep -q "dsp48e2_func:" "$log"; then
    PASS=$((PASS + 1))
    echo "PASS $name (model legality gate fired)"
  else
    FAIL=$((FAIL + 1))
    echo "FAIL $name (legality gate did not fire)"
    tail -5 "$log"
  fi
}

maybe() { # maybe <name> <mode> [params...] — applies FILTER
  local name=$1
  shift
  if [[ -n "$FILTER" && "$name" != *"$FILTER"* ]]; then
    SKIP=$((SKIP + 1))
    return 0
  fi
  run_case "$name" "$@"
}

# ---------------------------------------------------------------------
# Case battery — Stage-1 bounded subset (feasibility task spec):
# the AREG/BREG/ACASCREG/BCASCREG x USE_SIMD x USE_MULT core with the
# MAC / add / pre-add op classes, plus one case per E2 semantic delta.
# ---------------------------------------------------------------------

# --- register/cascade/SIMD/USE_MULT core -----------------------------
maybe reg_allzero rand \
  AREG=0 ACASCREG=0 BREG=0 BCASCREG=0 CREG=0 DREG=0 ADREG=0 \
  MREG=0 PREG=0 OPMODEREG=0 ALUMODEREG=0 INMODEREG=0 \
  CARRYINREG=0 CARRYINSELREG=0
maybe reg_allone mac
maybe reg_21_cascade cascade_run \
  AREG=2 ACASCREG=1 BREG=2 BCASCREG=1 A_INPUT=CASCADE B_INPUT=CASCADE
maybe reg_22_cascade cascade_run \
  AREG=2 ACASCREG=2 BREG=2 BCASCREG=2 A_INPUT=CASCADE B_INPUT=CASCADE
maybe simd_two24_rand rand USE_SIMD='"TWO24"' USE_MULT=NONE MREG=0
maybe simd_four12_rand rand USE_SIMD=FOUR12 USE_MULT=NONE MREG=0
maybe simd_two24_xor xor_run USE_SIMD='"TWO24"' USE_MULT=NONE MREG=0 \
  USE_WIDEXOR=TRUE
maybe mult_dynamic mac USE_MULT=DYNAMIC
maybe mult_none_preadd preadd_all USE_MULT=NONE MREG=0 \
  AMULTSEL=AD BMULTSEL=AD PREADDINSEL=B
maybe reg_10_mix rand AREG=1 ACASCREG=1 BREG=2 BCASCREG=1 \
  CREG=0 PREG=1 MREG=1

# --- E2 semantic deltas (ARCHITECTURE.md 2.2) ------------------------
maybe delta_opmode9 opmode_all
maybe delta_amultsel_ad preadd_all AMULTSEL=AD BMULTSEL=B
maybe delta_bmultsel_ad preadd_all BMULTSEL=AD
maybe delta_preaddinsel_b preadd_all PREADDINSEL=B \
  AMULTSEL=AD BMULTSEL=AD
maybe delta_dreg preadd_all DREG=1 AMULTSEL=AD BMULTSEL=B
maybe delta_xor12 xor_run USE_WIDEXOR=TRUE XORSIMD=XOR12
maybe delta_xor244896 xor_run USE_WIDEXOR=TRUE \
  XORSIMD=XOR24_48_96
maybe delta_rounding1 patdet_run USE_PATTERN_DETECT=PATDET \
  SEL_MASK=ROUNDING_MODE1 PATTERN=48\'h000000000010 \
  MASK=48\'hFFFFFFFFFFFF
maybe delta_rounding2 patdet_run USE_PATTERN_DETECT=PATDET \
  SEL_MASK=ROUNDING_MODE2 PATTERN=48\'h000000000010 \
  MASK=48\'hFFFFFFFFFFFF
maybe delta_patdet_match patdet_run USE_PATTERN_DETECT=PATDET \
  PREG=1 PATTERN=48\'h00000000FFFF AUTORESET_PATDET=RESET_MATCH
maybe delta_patdet_notmatch patdet_run USE_PATTERN_DETECT=PATDET \
  PREG=1 PATTERN=48\'h00000000FFFF \
  AUTORESET_PATDET=RESET_NOT_MATCH AUTORESET_PRIORITY=CEP
maybe delta_carryinsel8 cin_all CARRYINSELREG=1
maybe delta_alu_logic alu_all ALUMODEREG=1
maybe delta_ctrl_regs rand OPMODEREG=1 ALUMODEREG=1 INMODEREG=1 \
  CARRYINREG=1 CARRYINSELREG=1 MREG=1
maybe delta_reset_inv reset_run \
  IS_RSTA_INVERTED=1\'b1 IS_CLK_INVERTED=1\'b1 \
  IS_OPMODE_INVERTED=9\'h155 IS_ALUMODE_INVERTED=4\'hA \
  IS_INMODE_INVERTED=5\'h1B IS_CARRYIN_INVERTED=1\'b1 \
  IS_RSTP_INVERTED=1\'b1 IS_RSTM_INVERTED=1\'b1
maybe delta_sel_pattern_c patdet_run USE_PATTERN_DETECT=PATDET \
  SEL_PATTERN=C PATTERN=48\'h00000000FFFF

# --- bounded legal cross-product matrix (feasibility task spec: the
#     AREG/BREG/ACASCREG/BCASCREG x USE_SIMD x USE_MULT core, legal
#     pairs only; op class = random controls incl. MAC ops) -----------
# RUN_MATRIX=1 or filter "matrix" runs it (64 configs, ~2 min).
if [[ "${RUN_MATRIX:-0}" == "1" || "$FILTER" == matrix* ]]; then
  for areg in 0 1 2; do
    case $areg in
      0) acasc_list="0" ;;
      1) acasc_list="1" ;;
      2) acasc_list="1 2" ;;
    esac
    for acasc in $acasc_list; do
      for breg in 0 1 2; do
        case $breg in
          0) bcasc_list="0" ;;
          1) bcasc_list="1" ;;
          2) bcasc_list="1 2" ;;
        esac
        for bcasc in $bcasc_list; do
          for combo in "ONE48 MULTIPLY" "ONE48 DYNAMIC" \
                       "TWO24 NONE" "FOUR12 NONE"; do
            read -r simd mult <<< "$combo"
            mreg=1
            [ "$mult" = "NONE" ] && mreg=0
            maybe "matrix_a${areg}c${acasc}_b${breg}c${bcasc}_${simd}_${mult}" \
              rand \
              AREG=$areg ACASCREG=$acasc BREG=$breg BCASCREG=$bcasc \
              USE_SIMD=$simd USE_MULT=$mult MREG=$mreg
          done
        done
      done
    done
  done
fi

# --- negative cases: the model's time-0 legality gate ----------------
if [[ -z "$FILTER" || "$FILTER" == guard* ]]; then
  run_guard guard_cascade_pair AREG=1 ACASCREG=2
  run_guard guard_mult_none_mreg USE_MULT=NONE MREG=1
fi

echo "------------------------------------------------------"
echo "golden-diff: $PASS pass, $FAIL fail, $SKIP filtered out"
echo "logs: $WORK"
[ "$FAIL" -eq 0 ]