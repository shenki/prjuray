// Copyright 2020-2026 F4PGA Authors
// m_register.v — DSP48E2 low-level sub-block: multiplier output register
// (UG579 Fig 2-13) + the multiplier-sign carry register + the SIMD
// 2^44 marker gating of the U/V buses.
//
// Config options (DB feature names):
//   DSP_ALU_MREG                                {0,1}
//   DSP_ALU_USE_SIMD                           {ONE48,TWO24,FOUR12}
//     (outside ONE48 the U/V buses carry the fixed 2^44 marker — SIMD
//     modes forbid the multiplier)
//   DSP_M_DATA_EN_SCAN                          "NO_SCAN"  FLAGGED:
//     exposed-but-inert; the corpora never exercised anything else
//     (generator gap, CONFIG_SURFACE §4; the DB does not name it —
//     param2feature.DB_UNNAMED_PAIRS).
//
// The sign-carry register resets on rst_carryin (RSTALLCARRYIN path) and
// clocks on ce_m — reference behaviour.
//
// SPDX-License-Identifier: Apache-2.0

`default_nettype none
`timescale 1ns / 1ps

module m_register #(
  parameter integer DSP_ALU_MREG = 1,           // {0,1}
  parameter DSP_ALU_USE_SIMD = "ONE48",         // {ONE48,TWO24,FOUR12}
  parameter DSP_M_DATA_EN_SCAN = "NO_SCAN"      // inert, flagged
) (
  input [44:0] U_comb,
  input [44:0] V_comb,
  input mult_sign,
  input clk_in,
  input rst_m,
  input rst_carryin,
  input ce_m,
  output [44:0] U_alu,
  output [44:0] V_alu,
  output mult_carry_data
);

  localparam SIMD_ONE48 = (DSP_ALU_USE_SIMD == "ONE48");

  reg [44:0] U_reg = 45'd0;
  reg [44:0] V_reg = 45'd0;

  always @(posedge clk_in)
    if (rst_m || DSP_ALU_MREG == 0) begin
      U_reg <= 45'd0;
      V_reg <= 45'd0;
    end else if (ce_m) begin
      U_reg <= U_comb;
      V_reg <= V_comb;
    end

  wire [44:0] U_data = (DSP_ALU_MREG == 1) ? U_reg : U_comb;
  wire [44:0] V_data = (DSP_ALU_MREG == 1) ? V_reg : V_comb;

  // Outside ONE48 the U/V buses carry the fixed 2^44 marker instead of
  // the multiplier result (SIMD modes forbid the multiplier).
  assign U_alu = SIMD_ONE48 ? U_data : (45'd1 << 44);
  assign V_alu = SIMD_ONE48 ? V_data : (45'd1 << 44);

  // Multiplier-sign carry, optionally registered with MREG via the
  // internal carry register.
  reg q_mult_carry = 1'b0;

  always @(posedge clk_in)
    if (rst_carryin)
      q_mult_carry <= 1'b0;
    else if (ce_m)
      q_mult_carry <= mult_sign;

  assign mult_carry_data =
      (DSP_ALU_MREG == 1) ? q_mult_carry : mult_sign;

endmodule

`default_nettype wire