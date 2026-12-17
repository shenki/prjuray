// Copyright 2020-2026 F4PGA Authors
// xorout.v — DSP48E2 low-level sub-block: wide XOR tree (UG579 §ALU,
// Table 2-11; E2 delta 5 — USE_WIDEXOR x XORSIMD).
//
// Config options (DB feature names):
//   DSP_ALU_USE_WIDEXOR                        {TRUE,FALSE}
//   DSP_ALU_XORSIMD                           {XOR12,XOR24_48_96}
//
// Eight 6-bit XOR groups over the FIRST-STAGE sum (not the final adder
// output), gated by USE_WIDEXOR.  UG579 v1.10 changed the
// XOR24_48_96 input-bit mapping (revision history); the combination
// below is pinned to the v1.11 tables / the golden-proven functional
// model (drift canary — a newer-unisim re-diff treats XOROUT as the
// first suspect).
//
// SPDX-License-Identifier: Apache-2.0

`default_nettype none
`timescale 1ns / 1ps

module xorout #(
  parameter DSP_ALU_USE_WIDEXOR = "FALSE",   // {TRUE,FALSE}
  parameter DSP_ALU_XORSIMD = "XOR24_48_96"  // {XOR24_48_96,XOR12}
) (
  input [47:0] sum_cs,
  output [7:0] XOROUT_comb
);

  localparam WIDEXOR_ON = (DSP_ALU_USE_WIDEXOR == "TRUE");
  localparam XOR_MODE12 = (DSP_ALU_XORSIMD == "XOR12");

  wire x12_0 = WIDEXOR_ON ? ^sum_cs[5:0] : 1'b0;
  wire x12_1 = WIDEXOR_ON ? ^sum_cs[11:6] : 1'b0;
  wire x12_2 = WIDEXOR_ON ? ^sum_cs[17:12] : 1'b0;
  wire x12_3 = WIDEXOR_ON ? ^sum_cs[23:18] : 1'b0;
  wire x12_4 = WIDEXOR_ON ? ^sum_cs[29:24] : 1'b0;
  wire x12_5 = WIDEXOR_ON ? ^sum_cs[35:30] : 1'b0;
  wire x12_6 = WIDEXOR_ON ? ^sum_cs[41:36] : 1'b0;
  wire x12_7 = WIDEXOR_ON ? ^sum_cs[47:42] : 1'b0;

  wire x24_0 = x12_0 ^ x12_1;
  wire x24_1 = x12_2 ^ x12_3;
  wire x24_2 = x12_4 ^ x12_5;
  wire x24_3 = x12_6 ^ x12_7;
  wire x48_0 = x24_0 ^ x24_1;
  wire x48_1 = x24_2 ^ x24_3;
  wire x96_0 = x48_0 ^ x48_1;

  // XOR12: eight independent 12-bit results.
  // XOR24_48_96 (v1.11 Table 2-11 order, lsb first): [0]=XOR24a,
  // [1]=XOR48a, [2]=XOR24b, [3]=XOR96, [4]=XOR24c, [5]=XOR48b,
  // [6]=XOR24d, [7]=XOR12h.
  assign XOROUT_comb = XOR_MODE12
      ? {x12_7, x12_6, x12_5, x12_4, x12_3, x12_2, x12_1, x12_0}
      : {x12_7, x24_3, x48_1, x24_2, x96_0, x24_1, x48_0, x24_0};

endmodule

`default_nettype wire