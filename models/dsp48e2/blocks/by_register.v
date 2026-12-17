// Copyright 2020-2026 F4PGA Authors
// by_register.v — DSP48E2 low-level sub-block: dual B input register
// (UG579 Fig 2-6).
//
// Config options (DB feature names):
//   DSP_A_B_DATA_BREG / BCASCREG                 {0,1,2}
//   DSP_A_B_DATA_B_INPUT                         {DIRECT,CASCADE}
//
// B ties z->1 (2020.1 reference).  Reference asymmetry preserved: the B2
// register's reset is rst_b ONLY — it does NOT include BREG==0 (a B2
// that is simply never clocked when BREG<2), unlike the A/D side.
//
// SPDX-License-Identifier: Apache-2.0

`default_nettype none
`timescale 1ns / 1ps

module by_register #(
  parameter integer DSP_A_B_DATA_BREG = 1,       // {0,1,2}
  parameter integer DSP_A_B_DATA_BCASCREG = 1,   // {0,1,2}
  parameter DSP_A_B_DATA_B_INPUT = "DIRECT"      // {DIRECT,CASCADE}
) (
  input [17:0] B,
  input [17:0] BCIN,
  input clk_in,
  input rst_b,
  input ce_b1,
  input ce_b2,
  output [17:0] B_ALU,
  output [17:0] B1_reg,
  output [17:0] BCOUT
);

  localparam B_CASC = (DSP_A_B_DATA_B_INPUT == "CASCADE");

  // B-pin conditioning (z->1, reference tie)
  wire [17:0] B_in;
  genvar gi;
  generate
    for (gi = 0; gi < 18; gi = gi + 1)
      assign B_in[gi] = (B[gi] === 1'bz) || B[gi];
  endgenerate

  reg [17:0] B1_reg_w = 18'd0;
  reg [17:0] B2_reg = 18'd0;

  always @(posedge clk_in)
    if (rst_b || DSP_A_B_DATA_BREG == 0)
      B1_reg_w <= 18'd0;
    else if (ce_b1)
      B1_reg_w <= B_CASC ? BCIN : B_in;

  // NB: reset term is rst_b ONLY (no BREG==0 zero-force) — reference.
  always @(posedge clk_in)
    if (rst_b)
      B2_reg <= 18'd0;
    else if (ce_b2) begin
      if (DSP_A_B_DATA_BREG == 2)
        B2_reg <= B1_reg_w;
      else
        B2_reg <= B_CASC ? BCIN : B_in;
    end

  wire [17:0] B_ALU_w = (DSP_A_B_DATA_BREG != 0) ? B2_reg :
                        (B_CASC ? BCIN : B_in);
  assign B_ALU = B_ALU_w;
  assign B1_reg = B1_reg_w;

  // Cascade tap (UG579 Ch.5; mirror of the A side)
  assign BCOUT = (DSP_A_B_DATA_BCASCREG == DSP_A_B_DATA_BREG)
                 ? B_ALU_w : B1_reg_w;

endmodule

`default_nettype wire