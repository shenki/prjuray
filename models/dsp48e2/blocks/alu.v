// Copyright 2020-2026 F4PGA Authors
// alu.v — DSP48E2 low-level sub-block: carry-save first stage + final
// adder (UG579 Fig 2-9, Tables 2-7/2-10; E2 delta 13 — two-stage
// add/sub/logic, 4-input logic, SIMD carry gating, ADDSUB column-pin
// equivalent).
//
// Config option (DB feature name):
//   DSP_ALU_USE_SIMD                           {ONE48,TWO24,FOUR12}
//     (carry-boundary gating: bit 35/11 dies in FOUR12, bit 23 survives
//     only in ONE48)
//
// The CARRYOUT X-mask is two-layer (reference-exact): multiply /
// 4-input-logic modes X-out cout0/1/2, then the per-SIMD-slice gates
// apply.  ALUMODE inversion (DSP_ALU_IS_ALUMODE_INVERTED) is consumed
// at the pin in ctrl_registers.
//
// SPDX-License-Identifier: Apache-2.0

`default_nettype none
`timescale 1ns / 1ps

module alu #(
  parameter DSP_ALU_USE_SIMD = "ONE48"          // {ONE48,TWO24,FOUR12}
) (
  input [47:0] w_mux,
  input [47:0] x_mux,
  input [47:0] y_mux,
  input [47:0] z_mux,
  input [3:0] OPMODE_mux_low,
  input cin,
  input [3:0] ALUMODE_DATA,
  output [47:0] ALU_OUT_comb,
  output [3:0] COUT_comb,
  output alumode_sub,
  output multsign_alu,
  output [47:0] sum_cs,
  output [47:0] carry_cs
);

  localparam SIMD_ONE48 = (DSP_ALU_USE_SIMD == "ONE48");
  localparam SIMD_FOUR12 = (DSP_ALU_USE_SIMD == "FOUR12");

  // SUBTRACT (ALUMODE[0]) inverts Z; the two-stage full-adder tree
  // accumulates W + X + Y + Z(inv) + cin.
  wire [47:0] z_optinv = {48{ALUMODE_DATA[0]}} ^ z_mux;
  assign sum_cs = z_optinv ^ x_mux ^ y_mux;
  assign carry_cs = (x_mux & y_mux) | (z_optinv & y_mux) |
                    (x_mux & z_optinv);

  // ALUMODE[2]: force the carry path off; ALUMODE[3]: swap sum/carry —
  // together they select the 4-input AND/OR/NAND/NOR logic forms.
  wire [47:0] co_m = ALUMODE_DATA[2] ? 48'd0 : carry_cs;
  wire [47:0] s_m = ALUMODE_DATA[3] ? carry_cs : sum_cs;

  // SIMD carry-boundary gating (the 48/24/12-bit slice boundaries).
  wire [47:0] co_simd = {
    co_m[47:36],
    co_m[35] && !SIMD_FOUR12,
    co_m[34:24],
    co_m[23] && SIMD_ONE48,
    co_m[22:12],
    co_m[11] && !SIMD_FOUR12,
    co_m[10:0]
  };

  // Second leg: fold W into the (sum,carry-shifted) pair.
  wire [47:0] co_sh = {co_simd[46:0], 1'b0};
  wire [47:0] sum_w = s_m ^ co_sh ^ w_mux;
  wire [47:0] co_w = (s_m & co_sh) | (w_mux & co_sh) | (s_m & w_mux);

  // ADDSUB column-pin equivalent: subtraction corrects the carry-out
  // polarity of every 12-bit slice.
  wire alumode_sub_w = ALUMODE_DATA[0] & ALUMODE_DATA[1];
  assign alumode_sub = alumode_sub_w;

  // Final adder: 4 x 12-bit slices with per-SIMD carry injection.
  wire [48:0] adder_a = {co_w, cin};
  wire [12:0] sum0 = adder_a[11:0] + sum_w[11:0];
  wire cout0 = alumode_sub_w ^ (adder_a[12] ^ sum0[12] ^ co_m[11]);
  wire intc1 = !SIMD_FOUR12 && sum0[12];
  wire lsb1 = !SIMD_FOUR12 && adder_a[12];
  wire [12:0] sum1 = {adder_a[23:13], lsb1} + sum_w[23:12] +
                     {12'd0, intc1};
  wire cout1 = alumode_sub_w ^ (adder_a[24] ^ sum1[12] ^ co_m[23]);
  wire intc2 = SIMD_ONE48 && sum1[12];
  wire lsb2 = SIMD_ONE48 && adder_a[24];
  wire [12:0] sum2 = {adder_a[35:25], lsb2} + sum_w[35:24] +
                     {12'd0, intc2};
  wire cout2 = alumode_sub_w ^ (adder_a[36] ^ sum2[12] ^ co_m[35]);
  wire intc3 = !SIMD_FOUR12 && sum2[12];
  wire lsb3 = !SIMD_FOUR12 && adder_a[36];
  wire [13:0] sum3 = {adder_a[48:37], lsb3} +
                     {co_simd[47], sum_w[47:36]} + {12'd0, intc3};
  wire cout3 = alumode_sub_w ^ sum3[12];
  assign multsign_alu = sum3[13];

  // CARRYOUT masking (the reference's structural X sources):
  // multiply (OPMODE[3:0]=0101) / 4-input-logic modes X-out cout0/1/2,
  // then the per-SIMD-slice gates apply.
  wire mult_or_logic = (OPMODE_mux_low == 4'b0101) ||
                       (ALUMODE_DATA[3:2] != 2'b00);
  wire cout0_m = mult_or_logic ? 1'bx : cout0;
  wire cout1_m = mult_or_logic ? 1'bx : cout1;
  wire cout2_m = mult_or_logic ? 1'bx : cout2;
  assign COUT_comb = {
    cout3,
    SIMD_FOUR12 ? cout2_m : 1'bx,
    SIMD_ONE48 ? 1'bx : cout1_m,
    SIMD_FOUR12 ? cout0_m : 1'bx
  };

  // ALUMODE[1] (two's-complement output / ADDSUB) XORs the result.
  assign ALU_OUT_comb = {48{ALUMODE_DATA[1]}} ^
                        {sum3[11:0], sum2[11:0], sum1[11:0],
                         sum0[11:0]};

endmodule

`default_nettype wire