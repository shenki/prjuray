// Copyright 2020-2026 F4PGA Authors
// dsp48e2_low.v — low-level, bit-level DSP48E2 model (prjuray).
//
// Structural composition of the 13 UG579 sub-blocks (ARCHITECTURE.md
// §3.1, one module per block under blocks/): every configuration bit of
// the DSP48E2 site is a named, settable option whose legal-value domain
// is the prjuray DB feature-name domain (CONFIG_SURFACE.md §1, naming
// convention ARCHITECTURE.md §3.3, frozen in mapping/param2feature.py's
// FAMILIES tables).  The option surface is exactly param2feature's
// LOW_OPTIONS inventory (118 options); the option-visibility tests in
// tests/test_dsp48e2_model.py pin the two together.
//
// Option-surface decisions (Stage-2 report records the deltas):
//   * Option names are <FAMILY>_<FEATURE> in the canonical raw-name form
//     with the DB's family attribution (site-level RSTA..RSTP/CARRYIN
//     families for the reset/carry-in layer — NOT the cfg-dump grouping;
//     the skeleton stub's cfg-family spellings are superseded).
//   * Five features the DB names under TWO families (MREG, USE_MULT,
//     AMULTSEL, BMULTSEL, IS_CLK_INVERTED) are ONE option each under the
//     first PARAM_FAMILY spelling; Stage-3 emission duplicates the FASM
//     line for the second spelling (one bit, two DB names).
//   * Inversions (IS_*_INVERTED) are options consumed inside sub-blocks
//     at the pin (inverter-BEL / *.SP.D.O realization) — never `~` on a
//     port.  Data registers PATTERN/MASK/RND are 48-bit per-bit options
//     delivered as config INPUT ports on their sub-blocks (defaulted
//     from these options, never internal constants).
//   * Constant ties (din{0..26}_{VCC,GND}, cinsel{0,1,2}_{VCC,GND}) are
//     per-bit options, ACTIVE (a tied bit drives its pin; fasm.cc
//     write_const_pins precedent), default FALSE = untied.
//   * *_LEVEL features (RSTA_LEVEL..CARRYIN_CARRYIN_LEVEL) are
//     observations of the pin polarity as placed (inverter-BEL or
//     routed net); the configurable part is IS_*_INVERTED, consumed
//     at the pin — exposed with their DB domain {0,1}, INERT (no
//     second datapath effect; flagged for the rung-6 audit).
//   * EN_SCAN is exposed-but-inert, default "NO_SCAN" — FLAGGED:
//     unexercised beyond NO_SCAN (corpora gap; the DB does not name it,
//     param2feature.DB_UNNAMED_PAIRS).  din{3,13,23}_VCC are legal
//     options no sampled site exercised (param2feature.TABLE_DB_GAPS).
//   * Clock distribution (RCLK_DSP_INTF) lives in another tile's DB —
//     out of scope here; CLK is a plain port (documented, not dropped).
//
// Semantics: bit-exact with dsp48e2_func.v (the golden-proven functional
// model) across the legal cross-product — the low-vs-func equivalence
// harness (tb/tb_dsp48e2_low_equiv.v + tb/run_low_equiv.sh) is the
// Stage-2 gate; the time-0 legality gate below mirrors the same DRCs the
// functional model enforces (mapping-layer LEGALITY_RULES shared source).
//
// SPDX-License-Identifier: Apache-2.0

`default_nettype none
`timescale 1ns / 1ps

module dsp48e2_low #(
  // ============ 118 config options: one per DB feature ================
  // (family groups in FAMILIES-table order; domains verbatim from
  //  param2feature.py — the frozen-naming contract)
  // --- CLK (1 option) ---
  parameter CLK_IS_CLK_INVERTED = 1'b0,
  // --- RSTA (2 options) ---
  parameter RSTA_IS_RSTA_INVERTED = 1'b0,
  parameter RSTA_RSTA_LEVEL = 1'b0,
  // --- RSTB (2 options) ---
  parameter RSTB_IS_RSTB_INVERTED = 1'b0,
  parameter RSTB_RSTB_LEVEL = 1'b0,
  // --- RSTC (2 options) ---
  parameter RSTC_IS_RSTC_INVERTED = 1'b0,
  parameter RSTC_RSTC_LEVEL = 1'b0,
  // --- RSTD (2 options) ---
  parameter RSTD_IS_RSTD_INVERTED = 1'b0,
  parameter RSTD_RSTD_LEVEL = 1'b0,
  // --- RSTM (2 options) ---
  parameter RSTM_IS_RSTM_INVERTED = 1'b0,
  parameter RSTM_RSTM_LEVEL = 1'b0,
  // --- RSTP (2 options) ---
  parameter RSTP_IS_RSTP_INVERTED = 1'b0,
  parameter RSTP_RSTP_LEVEL = 1'b0,
  // --- RSTCTRL (2 options) ---
  parameter RSTCTRL_IS_RSTCTRL_INVERTED = 1'b0,
  parameter RSTCTRL_RSTCTRL_LEVEL = 1'b0,
  // --- RSTINMODE (2 options) ---
  parameter RSTINMODE_IS_RSTINMODE_INVERTED = 1'b0,
  parameter RSTINMODE_RSTINMODE_LEVEL = 1'b0,
  // --- RSTALLCARRYIN (2 options) ---
  parameter RSTALLCARRYIN_IS_RSTALLCARRYIN_INVERTED = 1'b0,
  parameter RSTALLCARRYIN_RSTALLCARRYIN_LEVEL = 1'b0,
  // --- RSTALUMODE (2 options) ---
  parameter RSTALUMODE_IS_RSTALUMODE_INVERTED = 1'b0,
  parameter RSTALUMODE_RSTALUMODE_LEVEL = 1'b0,
  // --- CARRYIN (2 options) ---
  parameter CARRYIN_IS_CARRYIN_INVERTED = 1'b0,
  parameter CARRYIN_CARRYIN_LEVEL = 1'b0,
  // --- DSP_A_B_DATA (6 options) ---
  parameter integer DSP_A_B_DATA_AREG = 1,
  parameter DSP_A_B_DATA_A_INPUT = "DIRECT",
  parameter integer DSP_A_B_DATA_ACASCREG = 1,
  parameter integer DSP_A_B_DATA_BREG = 1,
  parameter DSP_A_B_DATA_B_INPUT = "DIRECT",
  parameter integer DSP_A_B_DATA_BCASCREG = 1,
  // --- DSP_C_DATA (1 option) ---
  parameter integer DSP_C_DATA_CREG = 1,
  // --- DSP_M_DATA (1 option) ---
  parameter DSP_M_DATA_EN_SCAN = "NO_SCAN",
  // --- DSP_MULTIPLIER (3 options) ---
  parameter DSP_MULTIPLIER_USE_MULT = "MULTIPLY",
  parameter DSP_MULTIPLIER_AMULTSEL = "A",
  parameter DSP_MULTIPLIER_BMULTSEL = "B",
  // --- DSP_PREADD_DATA (58 options) ---
  parameter integer DSP_PREADD_DATA_ADREG = 1,
  parameter integer DSP_PREADD_DATA_DREG = 1,
  parameter integer DSP_PREADD_DATA_INMODEREG = 1,
  parameter DSP_PREADD_DATA_PREADDINSEL = "A",
  parameter DSP_PREADD_DATA_din0_VCC = 1'b0,
  parameter DSP_PREADD_DATA_din0_GND = 1'b0,
  parameter DSP_PREADD_DATA_din1_VCC = 1'b0,
  parameter DSP_PREADD_DATA_din1_GND = 1'b0,
  parameter DSP_PREADD_DATA_din2_VCC = 1'b0,
  parameter DSP_PREADD_DATA_din2_GND = 1'b0,
  parameter DSP_PREADD_DATA_din3_VCC = 1'b0,
  parameter DSP_PREADD_DATA_din3_GND = 1'b0,
  parameter DSP_PREADD_DATA_din4_VCC = 1'b0,
  parameter DSP_PREADD_DATA_din4_GND = 1'b0,
  parameter DSP_PREADD_DATA_din5_VCC = 1'b0,
  parameter DSP_PREADD_DATA_din5_GND = 1'b0,
  parameter DSP_PREADD_DATA_din6_VCC = 1'b0,
  parameter DSP_PREADD_DATA_din6_GND = 1'b0,
  parameter DSP_PREADD_DATA_din7_VCC = 1'b0,
  parameter DSP_PREADD_DATA_din7_GND = 1'b0,
  parameter DSP_PREADD_DATA_din8_VCC = 1'b0,
  parameter DSP_PREADD_DATA_din8_GND = 1'b0,
  parameter DSP_PREADD_DATA_din9_VCC = 1'b0,
  parameter DSP_PREADD_DATA_din9_GND = 1'b0,
  parameter DSP_PREADD_DATA_din10_VCC = 1'b0,
  parameter DSP_PREADD_DATA_din10_GND = 1'b0,
  parameter DSP_PREADD_DATA_din11_VCC = 1'b0,
  parameter DSP_PREADD_DATA_din11_GND = 1'b0,
  parameter DSP_PREADD_DATA_din12_VCC = 1'b0,
  parameter DSP_PREADD_DATA_din12_GND = 1'b0,
  parameter DSP_PREADD_DATA_din13_VCC = 1'b0,
  parameter DSP_PREADD_DATA_din13_GND = 1'b0,
  parameter DSP_PREADD_DATA_din14_VCC = 1'b0,
  parameter DSP_PREADD_DATA_din14_GND = 1'b0,
  parameter DSP_PREADD_DATA_din15_VCC = 1'b0,
  parameter DSP_PREADD_DATA_din15_GND = 1'b0,
  parameter DSP_PREADD_DATA_din16_VCC = 1'b0,
  parameter DSP_PREADD_DATA_din16_GND = 1'b0,
  parameter DSP_PREADD_DATA_din17_VCC = 1'b0,
  parameter DSP_PREADD_DATA_din17_GND = 1'b0,
  parameter DSP_PREADD_DATA_din18_VCC = 1'b0,
  parameter DSP_PREADD_DATA_din18_GND = 1'b0,
  parameter DSP_PREADD_DATA_din19_VCC = 1'b0,
  parameter DSP_PREADD_DATA_din19_GND = 1'b0,
  parameter DSP_PREADD_DATA_din20_VCC = 1'b0,
  parameter DSP_PREADD_DATA_din20_GND = 1'b0,
  parameter DSP_PREADD_DATA_din21_VCC = 1'b0,
  parameter DSP_PREADD_DATA_din21_GND = 1'b0,
  parameter DSP_PREADD_DATA_din22_VCC = 1'b0,
  parameter DSP_PREADD_DATA_din22_GND = 1'b0,
  parameter DSP_PREADD_DATA_din23_VCC = 1'b0,
  parameter DSP_PREADD_DATA_din23_GND = 1'b0,
  parameter DSP_PREADD_DATA_din24_VCC = 1'b0,
  parameter DSP_PREADD_DATA_din24_GND = 1'b0,
  parameter DSP_PREADD_DATA_din25_VCC = 1'b0,
  parameter DSP_PREADD_DATA_din25_GND = 1'b0,
  parameter DSP_PREADD_DATA_din26_VCC = 1'b0,
  parameter DSP_PREADD_DATA_din26_GND = 1'b0,
  // --- DSP_ALU (18 options) ---
  parameter integer DSP_ALU_ALUMODEREG = 1,
  parameter integer DSP_ALU_OPMODEREG = 1,
  parameter integer DSP_ALU_CARRYINREG = 1,
  parameter integer DSP_ALU_CARRYINSELREG = 1,
  parameter integer DSP_ALU_MREG = 1,
  parameter DSP_ALU_USE_SIMD = "ONE48",
  parameter DSP_ALU_USE_WIDEXOR = "FALSE",
  parameter DSP_ALU_XORSIMD = "XOR24_48_96",
  parameter [47:0] DSP_ALU_RND = 48'h000000000000,
  parameter [3:0] DSP_ALU_IS_ALUMODE_INVERTED = 4'b0000,
  parameter [8:0] DSP_ALU_IS_OPMODE_INVERTED = 9'b000000000,
  parameter [4:0] DSP_ALU_IS_INMODE_INVERTED = 5'b00000,
  parameter DSP_ALU_cinsel0_VCC = 1'b0,
  parameter DSP_ALU_cinsel0_GND = 1'b0,
  parameter DSP_ALU_cinsel1_VCC = 1'b0,
  parameter DSP_ALU_cinsel1_GND = 1'b0,
  parameter DSP_ALU_cinsel2_VCC = 1'b0,
  parameter DSP_ALU_cinsel2_GND = 1'b0,
  // --- DSP_OUTPUT (8 options) ---
  parameter integer DSP_OUTPUT_PREG = 1,
  parameter DSP_OUTPUT_USE_PATTERN_DETECT = "NO_PATDET",
  parameter DSP_OUTPUT_SEL_PATTERN = "PATTERN",
  parameter DSP_OUTPUT_SEL_MASK = "MASK",
  parameter DSP_OUTPUT_AUTORESET_PATDET = "NO_RESET",
  parameter DSP_OUTPUT_AUTORESET_PRIORITY = "RESET",
  parameter [47:0] DSP_OUTPUT_PATTERN = 48'h000000000000,
  parameter [47:0] DSP_OUTPUT_MASK = 48'h3FFFFFFFFFFF
) (
  // ---- outputs (12 ports / 162 primitive pins) ----
  output [29:0] ACOUT,
  output [17:0] BCOUT,
  output CARRYCASCOUT,
  output [3:0] CARRYOUT,
  output MULTSIGNOUT,
  output OVERFLOW,
  output [47:0] P,
  output PATTERNBDETECT,
  output PATTERNDETECT,
  output [47:0] PCOUT,
  output UNDERFLOW,
  output [7:0] XOROUT,
  // ---- inputs (38 ports / 267 primitive pins) ----
  input [29:0] A,
  input [29:0] ACIN,
  input [3:0] ALUMODE,
  input [17:0] B,
  input [17:0] BCIN,
  input [47:0] C,
  input CARRYCASCIN,
  input CARRYIN,
  input [2:0] CARRYINSEL,
  input CEA1,
  input CEA2,
  input CEAD,
  input CEALUMODE,
  input CEB1,
  input CEB2,
  input CEC,
  input CECARRYIN,
  input CECTRL,
  input CED,
  input CEINMODE,
  input CEM,
  input CEP,
  input CLK,
  input [26:0] D,
  input [4:0] INMODE,
  input MULTSIGNIN,
  input [8:0] OPMODE,
  input [47:0] PCIN,
  input RSTA,
  input RSTALLCARRYIN,
  input RSTALUMODE,
  input RSTB,
  input RSTC,
  input RSTCTRL,
  input RSTD,
  input RSTINMODE,
  input RSTM,
  input RSTP
);

  // ================================================================
  // 0. Legality gate — mirrors dsp48e2_func.v / unisim 2020.1 DRCs
  //    (the mapping layer's check_legality shares the same rules).
  // ================================================================
  initial begin
    if ((DSP_A_B_DATA_AREG != 0 && DSP_A_B_DATA_AREG != 1 &&
         DSP_A_B_DATA_AREG != 2) ||
        (DSP_A_B_DATA_ACASCREG != 0 && DSP_A_B_DATA_ACASCREG != 1 &&
         DSP_A_B_DATA_ACASCREG != 2) ||
        (DSP_A_B_DATA_BREG != 0 && DSP_A_B_DATA_BREG != 1 &&
         DSP_A_B_DATA_BREG != 2) ||
        (DSP_A_B_DATA_BCASCREG != 0 && DSP_A_B_DATA_BCASCREG != 1 &&
         DSP_A_B_DATA_BCASCREG != 2))
      begin
        $display("dsp48e2_low: illegal REG/CASCREG options " +
                 "(%0d/%0d/%0d/%0d)",
                 DSP_A_B_DATA_AREG, DSP_A_B_DATA_ACASCREG,
                 DSP_A_B_DATA_BREG, DSP_A_B_DATA_BCASCREG);
        $finish;
      end
    if ((DSP_A_B_DATA_AREG == 0 || DSP_A_B_DATA_AREG == 1) &&
        DSP_A_B_DATA_AREG != DSP_A_B_DATA_ACASCREG)
      begin
        $display("dsp48e2_low: AREG=%0d requires ACASCREG=%0d",
                 DSP_A_B_DATA_AREG, DSP_A_B_DATA_ACASCREG);
        $finish;
      end
    if (DSP_A_B_DATA_AREG == 2 && DSP_A_B_DATA_ACASCREG == 0)
      begin
        $display("dsp48e2_low: AREG=2 requires ACASCREG 1 or 2");
        $finish;
      end
    if ((DSP_A_B_DATA_BREG == 0 || DSP_A_B_DATA_BREG == 1) &&
        DSP_A_B_DATA_BREG != DSP_A_B_DATA_BCASCREG)
      begin
        $display("dsp48e2_low: BREG=%0d requires BCASCREG=%0d",
                 DSP_A_B_DATA_BREG, DSP_A_B_DATA_BCASCREG);
        $finish;
      end
    if (DSP_A_B_DATA_BREG == 2 && DSP_A_B_DATA_BCASCREG == 0)
      begin
        $display("dsp48e2_low: BREG=2 requires BCASCREG 1 or 2");
        $finish;
      end
    if (DSP_MULTIPLIER_USE_MULT == "NONE" && DSP_ALU_MREG != 0)
      begin
        $display("dsp48e2_low: USE_MULT=NONE requires MREG=0 (got %0d)",
                 DSP_ALU_MREG);
        $finish;
      end
  end

  // ================================================================
  // 1. Constant-tie vectors (per-bit options concatenated, bit 26..0 /
  //    bit 2..0 — the DB names these per bit: din<i>_{VCC,GND},
  //    cinsel<i>_{VCC,GND})
  // ================================================================
  wire [26:0] din_tie_vcc = {
    DSP_PREADD_DATA_din26_VCC, DSP_PREADD_DATA_din25_VCC, DSP_PREADD_DATA_din24_VCC, DSP_PREADD_DATA_din23_VCC, DSP_PREADD_DATA_din22_VCC,
    DSP_PREADD_DATA_din21_VCC, DSP_PREADD_DATA_din20_VCC, DSP_PREADD_DATA_din19_VCC, DSP_PREADD_DATA_din18_VCC, DSP_PREADD_DATA_din17_VCC,
    DSP_PREADD_DATA_din16_VCC, DSP_PREADD_DATA_din15_VCC, DSP_PREADD_DATA_din14_VCC, DSP_PREADD_DATA_din13_VCC, DSP_PREADD_DATA_din12_VCC,
    DSP_PREADD_DATA_din11_VCC, DSP_PREADD_DATA_din10_VCC, DSP_PREADD_DATA_din9_VCC, DSP_PREADD_DATA_din8_VCC, DSP_PREADD_DATA_din7_VCC,
    DSP_PREADD_DATA_din6_VCC, DSP_PREADD_DATA_din5_VCC, DSP_PREADD_DATA_din4_VCC, DSP_PREADD_DATA_din3_VCC, DSP_PREADD_DATA_din2_VCC,
    DSP_PREADD_DATA_din1_VCC, DSP_PREADD_DATA_din0_VCC
  };
  wire [26:0] din_tie_gnd = {
    DSP_PREADD_DATA_din26_GND, DSP_PREADD_DATA_din25_GND, DSP_PREADD_DATA_din24_GND, DSP_PREADD_DATA_din23_GND, DSP_PREADD_DATA_din22_GND,
    DSP_PREADD_DATA_din21_GND, DSP_PREADD_DATA_din20_GND, DSP_PREADD_DATA_din19_GND, DSP_PREADD_DATA_din18_GND, DSP_PREADD_DATA_din17_GND,
    DSP_PREADD_DATA_din16_GND, DSP_PREADD_DATA_din15_GND, DSP_PREADD_DATA_din14_GND, DSP_PREADD_DATA_din13_GND, DSP_PREADD_DATA_din12_GND,
    DSP_PREADD_DATA_din11_GND, DSP_PREADD_DATA_din10_GND, DSP_PREADD_DATA_din9_GND, DSP_PREADD_DATA_din8_GND, DSP_PREADD_DATA_din7_GND,
    DSP_PREADD_DATA_din6_GND, DSP_PREADD_DATA_din5_GND, DSP_PREADD_DATA_din4_GND, DSP_PREADD_DATA_din3_GND, DSP_PREADD_DATA_din2_GND,
    DSP_PREADD_DATA_din1_GND, DSP_PREADD_DATA_din0_GND
  };
  wire [2:0] cinsel_tie_vcc = {
    DSP_ALU_cinsel2_VCC, DSP_ALU_cinsel1_VCC, DSP_ALU_cinsel0_VCC
  };
  wire [2:0] cinsel_tie_gnd = {
    DSP_ALU_cinsel2_GND, DSP_ALU_cinsel1_GND, DSP_ALU_cinsel0_GND
  };

  // ================================================================
  // 2. Sub-block interconnect wires (UG579 internal-signal names)
  // ================================================================
  // reset_tree / clock-enable tree
  wire clk_in;
  wire rst_a, rst_b, rst_c, rst_d, rst_m, rst_p;
  wire rst_ctrl, rst_inmode, rst_carryin, rst_alumode;
  wire ce_a1, ce_a2, ce_ad, ce_alumode, ce_b1, ce_b2, ce_c;
  wire ce_carryin, ce_ctrl, ce_d, ce_inmode, ce_m, ce_p;
  // control buses (post-register muxes)
  wire [8:0] OPMODE_mux;
  wire [2:0] CARRYINSEL_mux;
  wire [3:0] ALUMODE_DATA;
  wire CARRYIN_mux;
  wire [4:0] INMODE_mux;
  // input data registers / pre-adder
  wire [29:0] A_ALU;
  wire [26:0] A_pre, AD_DATA;
  wire [17:0] B_pre, B_ALU, B1_reg_w;
  wire [47:0] C_DATA;
  // multiplier
  wire [26:0] a_mult;
  wire [17:0] b_mult;
  wire [44:0] U_comb, V_comb, U_alu, V_alu;
  wire mult_sign, mult_carry_data;
  // carry-in
  wire cin;
  // ALU operands + results
  wire [47:0] w_mux, x_mux, y_mux, z_mux;
  wire [47:0] ALU_OUT_comb, sum_cs, carry_cs, p_fdbk;
  wire [3:0] COUT_comb;
  wire alumode_sub, multsign_alu, p_fdbk_47, ccout_reg;
  wire [7:0] XOROUT_comb;
  wire auto_reset;

  // ================================================================
  // 3. Sub-block composition (UG579 Fig 2-1..2-14; ARCHITECTURE §3.1)
  // ================================================================
  reset_tree #(
    .CLK_IS_CLK_INVERTED(CLK_IS_CLK_INVERTED),
    .RSTA_IS_RSTA_INVERTED(RSTA_IS_RSTA_INVERTED),
    .RSTB_IS_RSTB_INVERTED(RSTB_IS_RSTB_INVERTED),
    .RSTC_IS_RSTC_INVERTED(RSTC_IS_RSTC_INVERTED),
    .RSTD_IS_RSTD_INVERTED(RSTD_IS_RSTD_INVERTED),
    .RSTM_IS_RSTM_INVERTED(RSTM_IS_RSTM_INVERTED),
    .RSTP_IS_RSTP_INVERTED(RSTP_IS_RSTP_INVERTED),
    .RSTCTRL_IS_RSTCTRL_INVERTED(RSTCTRL_IS_RSTCTRL_INVERTED),
    .RSTINMODE_IS_RSTINMODE_INVERTED(RSTINMODE_IS_RSTINMODE_INVERTED),
    .RSTALLCARRYIN_IS_RSTALLCARRYIN_INVERTED(
        RSTALLCARRYIN_IS_RSTALLCARRYIN_INVERTED),
    .RSTALUMODE_IS_RSTALUMODE_INVERTED(RSTALUMODE_IS_RSTALUMODE_INVERTED),
    // *_LEVEL: placement-derived observations, INERT (exposed options;
    // the block's parameter names drop the redundant family prefix)
    .RSTA_LEVEL(RSTA_RSTA_LEVEL),
    .RSTB_LEVEL(RSTB_RSTB_LEVEL),
    .RSTC_LEVEL(RSTC_RSTC_LEVEL),
    .RSTD_LEVEL(RSTD_RSTD_LEVEL),
    .RSTM_LEVEL(RSTM_RSTM_LEVEL),
    .RSTP_LEVEL(RSTP_RSTP_LEVEL),
    .RSTCTRL_LEVEL(RSTCTRL_RSTCTRL_LEVEL),
    .RSTINMODE_LEVEL(RSTINMODE_RSTINMODE_LEVEL),
    .RSTALLCARRYIN_LEVEL(RSTALLCARRYIN_RSTALLCARRYIN_LEVEL),
    .RSTALUMODE_LEVEL(RSTALUMODE_RSTALUMODE_LEVEL)
  ) u_reset_tree (
    .CLK(CLK), .RSTA(RSTA), .RSTB(RSTB), .RSTC(RSTC), .RSTD(RSTD),
    .RSTM(RSTM), .RSTP(RSTP), .RSTCTRL(RSTCTRL), .RSTINMODE(RSTINMODE),
    .RSTALLCARRYIN(RSTALLCARRYIN), .RSTALUMODE(RSTALUMODE),
    .CEA1(CEA1), .CEA2(CEA2), .CEAD(CEAD), .CEALUMODE(CEALUMODE),
    .CEB1(CEB1), .CEB2(CEB2), .CEC(CEC), .CECARRYIN(CECARRYIN),
    .CECTRL(CECTRL), .CED(CED), .CEINMODE(CEINMODE), .CEM(CEM),
    .CEP(CEP),
    .clk_in(clk_in),
    .rst_a(rst_a), .rst_b(rst_b), .rst_c(rst_c), .rst_d(rst_d),
    .rst_m(rst_m), .rst_p(rst_p), .rst_ctrl(rst_ctrl),
    .rst_inmode(rst_inmode), .rst_carryin(rst_carryin),
    .rst_alumode(rst_alumode),
    .ce_a1(ce_a1), .ce_a2(ce_a2), .ce_ad(ce_ad),
    .ce_alumode(ce_alumode), .ce_b1(ce_b1), .ce_b2(ce_b2),
    .ce_c(ce_c), .ce_carryin(ce_carryin), .ce_ctrl(ce_ctrl),
    .ce_d(ce_d), .ce_inmode(ce_inmode), .ce_m(ce_m), .ce_p(ce_p)
  );

  ctrl_registers #(
    .DSP_ALU_OPMODEREG(DSP_ALU_OPMODEREG),
    .DSP_ALU_ALUMODEREG(DSP_ALU_ALUMODEREG),
    .DSP_ALU_CARRYINREG(DSP_ALU_CARRYINREG),
    .DSP_ALU_CARRYINSELREG(DSP_ALU_CARRYINSELREG),
    .DSP_PREADD_DATA_INMODEREG(DSP_PREADD_DATA_INMODEREG),
    .DSP_ALU_IS_OPMODE_INVERTED(DSP_ALU_IS_OPMODE_INVERTED),
    .DSP_ALU_IS_ALUMODE_INVERTED(DSP_ALU_IS_ALUMODE_INVERTED),
    .DSP_ALU_IS_INMODE_INVERTED(DSP_ALU_IS_INMODE_INVERTED),
    .CARRYIN_IS_CARRYIN_INVERTED(CARRYIN_IS_CARRYIN_INVERTED),
    .CARRYIN_CARRYIN_LEVEL(CARRYIN_CARRYIN_LEVEL)  // inert (placement)
  ) u_ctrl_registers (
    .OPMODE(OPMODE), .ALUMODE(ALUMODE), .INMODE(INMODE),
    .CARRYINSEL(CARRYINSEL), .CARRYIN(CARRYIN),
    .cinsel_tie_vcc(cinsel_tie_vcc), .cinsel_tie_gnd(cinsel_tie_gnd),
    .clk_in(clk_in), .rst_ctrl(rst_ctrl), .rst_alumode(rst_alumode),
    .rst_inmode(rst_inmode), .rst_carryin(rst_carryin),
    .ce_ctrl(ce_ctrl), .ce_alumode(ce_alumode),
    .ce_inmode(ce_inmode), .ce_carryin(ce_carryin),
    .OPMODE_mux(OPMODE_mux), .CARRYINSEL_mux(CARRYINSEL_mux),
    .ALUMODE_DATA(ALUMODE_DATA), .CARRYIN_mux(CARRYIN_mux),
    .INMODE_mux(INMODE_mux)
  );

  by_register #(
    .DSP_A_B_DATA_BREG(DSP_A_B_DATA_BREG),
    .DSP_A_B_DATA_BCASCREG(DSP_A_B_DATA_BCASCREG),
    .DSP_A_B_DATA_B_INPUT(DSP_A_B_DATA_B_INPUT)
  ) u_by_register (
    .B(B), .BCIN(BCIN), .clk_in(clk_in), .rst_b(rst_b),
    .ce_b1(ce_b1), .ce_b2(ce_b2),
    .B_ALU(B_ALU), .B1_reg(B1_reg_w), .BCOUT(BCOUT)
  );

  abx_register #(
    .DSP_A_B_DATA_AREG(DSP_A_B_DATA_AREG),
    .DSP_A_B_DATA_ACASCREG(DSP_A_B_DATA_ACASCREG),
    .DSP_A_B_DATA_A_INPUT(DSP_A_B_DATA_A_INPUT),
    .DSP_PREADD_DATA_ADREG(DSP_PREADD_DATA_ADREG),
    .DSP_PREADD_DATA_DREG(DSP_PREADD_DATA_DREG),
    .DSP_PREADD_DATA_PREADDINSEL(DSP_PREADD_DATA_PREADDINSEL),
    .DSP_MULTIPLIER_USE_MULT(DSP_MULTIPLIER_USE_MULT),
    .DSP_MULTIPLIER_AMULTSEL(DSP_MULTIPLIER_AMULTSEL),
    .DSP_MULTIPLIER_BMULTSEL(DSP_MULTIPLIER_BMULTSEL)
  ) u_abx_register (
    .A(A), .ACIN(ACIN), .D(D),
    .din_tie_vcc(din_tie_vcc), .din_tie_gnd(din_tie_gnd),
    .B1_reg(B1_reg_w), .B_ALU(B_ALU), .INMODE_mux(INMODE_mux),
    .clk_in(clk_in), .rst_a(rst_a), .rst_d(rst_d),
    .ce_a1(ce_a1), .ce_a2(ce_a2), .ce_ad(ce_ad), .ce_d(ce_d),
    .A_ALU(A_ALU), .ACOUT(ACOUT), .A_pre(A_pre), .AD_DATA(AD_DATA),
    .B_pre(B_pre)
  );

  c_register #(
    .DSP_C_DATA_CREG(DSP_C_DATA_CREG)
  ) u_c_register (
    .C(C), .clk_in(clk_in), .rst_c(rst_c), .ce_c(ce_c),
    .C_DATA(C_DATA)
  );

  mult27x18 #(
    .DSP_MULTIPLIER_USE_MULT(DSP_MULTIPLIER_USE_MULT),
    .DSP_MULTIPLIER_AMULTSEL(DSP_MULTIPLIER_AMULTSEL),
    .DSP_MULTIPLIER_BMULTSEL(DSP_MULTIPLIER_BMULTSEL)
  ) u_mult27x18 (
    .A_pre(A_pre), .AD_DATA(AD_DATA), .B_pre(B_pre),
    .a_mult(a_mult), .b_mult(b_mult),
    .U_comb(U_comb), .V_comb(V_comb), .mult_sign(mult_sign)
  );

  m_register #(
    .DSP_ALU_MREG(DSP_ALU_MREG),
    .DSP_ALU_USE_SIMD(DSP_ALU_USE_SIMD),
    .DSP_M_DATA_EN_SCAN(DSP_M_DATA_EN_SCAN)  // inert, FLAGGED
  ) u_m_register (
    .U_comb(U_comb), .V_comb(V_comb), .mult_sign(mult_sign),
    .clk_in(clk_in), .rst_m(rst_m), .rst_carryin(rst_carryin),
    .ce_m(ce_m),
    .U_alu(U_alu), .V_alu(V_alu), .mult_carry_data(mult_carry_data)
  );

  carryinsel_mux u_carryinsel_mux (
    .CARRYINSEL_mux(CARRYINSEL_mux), .CARRYIN_mux(CARRYIN_mux),
    .PCIN(PCIN), .CARRYCASCIN(CARRYCASCIN), .ccout_reg(ccout_reg),
    .p_fdbk_47(p_fdbk_47), .mult_carry_data(mult_carry_data),
    .ALUMODE_DATA(ALUMODE_DATA), .cin(cin)
  );

  wxz_muxes u_wxz_muxes (
    .OPMODE_mux(OPMODE_mux), .p_fdbk(p_fdbk), .p_fdbk_47(p_fdbk_47),
    .rnd(DSP_ALU_RND), .C_DATA(C_DATA), .A_ALU(A_ALU),
    .B_ALU(B_ALU), .U_alu(U_alu), .V_alu(V_alu), .PCIN(PCIN),
    .MULTSIGNIN(MULTSIGNIN),
    .w_mux(w_mux), .x_mux(x_mux), .y_mux(y_mux), .z_mux(z_mux)
  );

  alu #(
    .DSP_ALU_USE_SIMD(DSP_ALU_USE_SIMD)
  ) u_alu (
    .w_mux(w_mux), .x_mux(x_mux), .y_mux(y_mux), .z_mux(z_mux),
    .OPMODE_mux_low(OPMODE_mux[3:0]), .cin(cin),
    .ALUMODE_DATA(ALUMODE_DATA),
    .ALU_OUT_comb(ALU_OUT_comb), .COUT_comb(COUT_comb),
    .alumode_sub(alumode_sub), .multsign_alu(multsign_alu),
    .sum_cs(sum_cs), .carry_cs(carry_cs)
  );

  xorout #(
    .DSP_ALU_USE_WIDEXOR(DSP_ALU_USE_WIDEXOR),
    .DSP_ALU_XORSIMD(DSP_ALU_XORSIMD)
  ) u_xorout (
    .sum_cs(sum_cs), .XOROUT_comb(XOROUT_comb)
  );

  pattern_round #(
    .DSP_OUTPUT_USE_PATTERN_DETECT(DSP_OUTPUT_USE_PATTERN_DETECT),
    .DSP_OUTPUT_SEL_PATTERN(DSP_OUTPUT_SEL_PATTERN),
    .DSP_OUTPUT_SEL_MASK(DSP_OUTPUT_SEL_MASK),
    .DSP_OUTPUT_AUTORESET_PATDET(DSP_OUTPUT_AUTORESET_PATDET),
    .DSP_OUTPUT_AUTORESET_PRIORITY(DSP_OUTPUT_AUTORESET_PRIORITY),
    .DSP_OUTPUT_PREG(DSP_OUTPUT_PREG)
  ) u_pattern_round (
    .pattern(DSP_OUTPUT_PATTERN), .mask(DSP_OUTPUT_MASK),
    .ALU_OUT_comb(ALU_OUT_comb), .C_DATA(C_DATA),
    .clk_in(clk_in), .rst_p(rst_p), .cep_in(ce_p),
    .PATTERNDETECT(PATTERNDETECT), .PATTERNBDETECT(PATTERNBDETECT),
    .OVERFLOW(OVERFLOW), .UNDERFLOW(UNDERFLOW),
    .auto_reset(auto_reset)
  );

  p_register #(
    .DSP_OUTPUT_PREG(DSP_OUTPUT_PREG)
  ) u_p_register (
    .ALU_OUT_comb(ALU_OUT_comb), .XOROUT_comb(XOROUT_comb),
    .COUT_comb(COUT_comb), .alumode_sub(alumode_sub),
    .multsign_alu(multsign_alu), .auto_reset(auto_reset),
    .clk_in(clk_in), .rst_p(rst_p), .cep_in(ce_p),
    .P(P), .PCOUT(PCOUT), .XOROUT(XOROUT), .CARRYOUT(CARRYOUT),
    .MULTSIGNOUT(MULTSIGNOUT), .CARRYCASCOUT(CARRYCASCOUT),
    .p_fdbk(p_fdbk), .ccout_reg(ccout_reg)
  );

  assign p_fdbk_47 = p_fdbk[47];

endmodule

`default_nettype wire
