// Copyright 2020-2026 F4PGA Authors
// pattern_round.v — DSP48E2 low-level sub-block: pattern detector +
// mask/rounding select + autoreset (UG579 pattern-detection section;
// E2 deltas 6/7).
//
// Config options (DB feature names):
//   DSP_OUTPUT_USE_PATTERN_DETECT              {NO_PATDET,PATDET}
//   DSP_OUTPUT_SEL_PATTERN                     {PATTERN,C}
//   DSP_OUTPUT_SEL_MASK                       {MASK,C,ROUNDING_MODE1,
//                                               ROUNDING_MODE2}
//   DSP_OUTPUT_AUTORESET_PATDET                {NO_RESET,RESET_MATCH,
//                                               RESET_NOT_MATCH}
//   DSP_OUTPUT_AUTORESET_PRIORITY              {RESET,CEP}
//   DSP_OUTPUT_PREG                            {0,1}
// Data options (48-bit per-bit, delivered as ports — ARCHITECTURE §3.1):
//   pattern[] <- DSP_OUTPUT_PATTERN[47:0]
//   mask[]    <- DSP_OUTPUT_MASK[47:0]
//
// Mask selection: NO_PATDET forces an all-bits-compared mask; the
// rounding modes derive C-bar shifted left by 1/2 (convergent rounding);
// SEL_MASK=C uses the (registered) C bus.  The detect pipeline is
// two-deep (the second stage feeds OVERFLOW/UNDERFLOW — "matched last
// cycle" semantics), bypassed by PREG=0.  OVERFLOW/UNDERFLOW are X
// without PATDET (one of the two documented reference X sources).
//
// SPDX-License-Identifier: Apache-2.0

`default_nettype none
`timescale 1ns / 1ps

module pattern_round #(
  parameter DSP_OUTPUT_USE_PATTERN_DETECT = "NO_PATDET",
  parameter DSP_OUTPUT_SEL_PATTERN = "PATTERN",
  parameter DSP_OUTPUT_SEL_MASK = "MASK",
  parameter DSP_OUTPUT_AUTORESET_PATDET = "NO_RESET",
  parameter DSP_OUTPUT_AUTORESET_PRIORITY = "RESET",
  parameter integer DSP_OUTPUT_PREG = 1
) (
  input [47:0] pattern,
  input [47:0] mask,
  input [47:0] ALU_OUT_comb,
  input [47:0] C_DATA,
  input clk_in,
  input rst_p,
  input cep_in,
  output PATTERNDETECT,
  output PATTERNBDETECT,
  output OVERFLOW,
  output UNDERFLOW,
  output auto_reset
);

  localparam MASK_SEL_C = (DSP_OUTPUT_SEL_MASK == "C");
  localparam MASK_RM1 = (DSP_OUTPUT_SEL_MASK == "ROUNDING_MODE1");
  localparam MASK_RM2 = (DSP_OUTPUT_SEL_MASK == "ROUNDING_MODE2");
  localparam PATSEL_C = (DSP_OUTPUT_SEL_PATTERN == "C");
  localparam PATDET_ON =
      (DSP_OUTPUT_USE_PATTERN_DETECT == "PATDET");
  localparam AR_MATCH =
      (DSP_OUTPUT_AUTORESET_PATDET == "RESET_MATCH");
  localparam AR_NOT_MATCH =
      (DSP_OUTPUT_AUTORESET_PATDET == "RESET_NOT_MATCH");
  localparam AR_CEP = (DSP_OUTPUT_AUTORESET_PRIORITY == "CEP");

  // ---------------- pattern + mask selection ---------------------------
  wire [47:0] pattern_sel = PATSEL_C ? C_DATA : pattern;
  wire [47:0] pat_diff = pattern_sel ^ ALU_OUT_comb;

  wire [47:0] mask_sel = !PATDET_ON ? 48'hFFFFFFFFFFFF :
                         MASK_SEL_C ? C_DATA :
                         MASK_RM1 ? {~C_DATA[46:0], 1'b0} :
                         MASK_RM2 ? {~C_DATA[45:0], 2'b0} :
                         mask;

  wire pat_match = ~|(pat_diff & ~mask_sel);   // all compared bits equal
  wire pat_bmatch = &((pat_diff | mask_sel));  // complement match

  // ---------------- detect pipeline (two-deep, PREG-bypassed) ----------
  reg pdet_o_r1 = 1'b0;
  reg pdet_o_r2 = 1'b0;
  reg pdetb_o_r1 = 1'b0;
  reg pdetb_o_r2 = 1'b0;

  wire ar_pri = !AR_CEP || cep_in;  // RESET priority: always armed
  assign auto_reset =
      AR_MATCH ? (ar_pri && pdet_o_mux) :
      AR_NOT_MATCH ? (ar_pri && ovf_data && !pdet_o_mux) : 1'b0;

  always @(posedge clk_in)
    if (rst_p || auto_reset) begin
      pdet_o_r1 <= 1'b0;
      pdet_o_r2 <= 1'b0;
      pdetb_o_r1 <= 1'b0;
      pdetb_o_r2 <= 1'b0;
    end else if (cep_in && DSP_OUTPUT_PREG == 1) begin
      pdet_o_r2 <= pdet_o_r1;
      pdetb_o_r2 <= pdetb_o_r1;
      pdet_o_r1 <= pat_match;
      pdetb_o_r1 <= pat_bmatch;
    end

  wire pdet_o_mux = (DSP_OUTPUT_PREG == 1) ? pdet_o_r1 : pat_match;
  wire pdetb_o_mux = (DSP_OUTPUT_PREG == 1) ? pdetb_o_r1 : pat_bmatch;
  wire ovf_data = (DSP_OUTPUT_PREG == 1) ? pdet_o_r2 : pat_match;
  wire unf_data = (DSP_OUTPUT_PREG == 1) ? pdetb_o_r2 : pat_bmatch;

  assign PATTERNDETECT = pdet_o_mux;
  assign PATTERNBDETECT = pdetb_o_mux;
  // Overflow/underflow only defined in PATDET mode (reference X's them
  // otherwise — documented X source).
  assign OVERFLOW = PATDET_ON ? (!pdet_o_mux && !pdetb_o_mux &&
                                 ovf_data) : 1'bx;
  assign UNDERFLOW = PATDET_ON ? (!pdet_o_mux && !pdetb_o_mux &&
                                  unf_data) : 1'bx;

endmodule

`default_nettype wire