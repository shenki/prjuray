// Copyright 2020-2026 F4PGA Authors
// mult27x18.v — DSP48E2 low-level sub-block: pre-adder-aware 27x18
// two's-complement multiplier + the U/V MAC-cascade split (UG579
// Fig 2-12/2-13).
//
// Config options (DB feature names):
//   DSP_MULTIPLIER_USE_MULT                      {MULTIPLY,DYNAMIC,NONE}
//     (NONE gates the multiplier — the pre-adder stays usable as an adder)
//   DSP_MULTIPLIER_AMULTSEL                     {A,AD}
//   DSP_MULTIPLIER_BMULTSEL                     {B,AD}
//
// BMULTSEL=AD takes the low 18 bits of the pre-adder sum (the reference
// truncates the 27-bit AD bus into the 18-bit B operand).  U carries the
// odd partial products with a forced sign bit, V the even ones with the
// inverted product sign (the E2 MAC-cascade encoding).
//
// SPDX-License-Identifier: Apache-2.0

`default_nettype none
`timescale 1ns / 1ps

module mult27x18 #(
  parameter DSP_MULTIPLIER_USE_MULT = "MULTIPLY",  // {MULTIPLY,DYNAMIC,NONE}
  parameter DSP_MULTIPLIER_AMULTSEL = "A",       // {A,AD}
  parameter DSP_MULTIPLIER_BMULTSEL = "B"        // {B,AD}
) (
  input [26:0] A_pre,
  input [26:0] AD_DATA,
  input [17:0] B_pre,
  output [26:0] a_mult,
  output [17:0] b_mult,
  output [44:0] U_comb,
  output [44:0] V_comb,
  output mult_sign
);

  localparam A_MULT_AD = (DSP_MULTIPLIER_AMULTSEL == "AD");
  localparam B_MULT_AD = (DSP_MULTIPLIER_BMULTSEL == "AD");
  localparam MULT_NONE = (DSP_MULTIPLIER_USE_MULT == "NONE");

  wire [26:0] a_mult_w = A_MULT_AD ? AD_DATA : A_pre;
  wire [17:0] b_mult_w = B_MULT_AD ? AD_DATA[17:0] : B_pre;
  assign a_mult = a_mult_w;
  assign b_mult = b_mult_w;

  wire [44:0] mult_prod = MULT_NONE ? 45'd0
                                    : ({{18{a_mult_w[26]}}, a_mult_w} *
                                       {{27{b_mult_w[17]}}, b_mult_w});

  // U/V split: odd partial products with forced sign bit / even ones
  // with the inverted product sign.
  assign U_comb = {1'b1, mult_prod[43:0] & 44'h55555555555};
  assign V_comb = {~mult_prod[44],
                   mult_prod[43:0] & 44'haaaaaaaaaaa};

  // Multiplier-sign carry (CARRYINSEL=110 source): sign of the product.
  assign mult_sign = ~(a_mult_w[26] ^ b_mult_w[17]);

endmodule

`default_nettype wire