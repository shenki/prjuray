// Copyright 2020-2026 F4PGA Authors
// c_register.v — DSP48E2 low-level sub-block: C input register
// (UG579 Fig 2-7).
//
// Config option (DB feature name):
//   DSP_C_DATA_CREG                              {0,1}
//
// C ties z->1 (2020.1 reference); the zero-forcing reset includes
// CREG==0 (reference behaviour).
//
// SPDX-License-Identifier: Apache-2.0

`default_nettype none
`timescale 1ns / 1ps

module c_register #(
  parameter integer DSP_C_DATA_CREG = 1          // {0,1}
) (
  input [47:0] C,
  input clk_in,
  input rst_c,
  input ce_c,
  output [47:0] C_DATA
);

  // C-pin conditioning (z->1, reference tie)
  wire [47:0] C_in;
  genvar gi;
  generate
    for (gi = 0; gi < 48; gi = gi + 1)
      assign C_in[gi] = (C[gi] === 1'bz) || C[gi];
  endgenerate

  reg [47:0] C_reg = 48'd0;

  always @(posedge clk_in)
    if (rst_c || DSP_C_DATA_CREG == 0)
      C_reg <= 48'd0;
    else if (ce_c)
      C_reg <= C_in;

  assign C_DATA = (DSP_C_DATA_CREG == 1) ? C_reg : C_in;

endmodule

`default_nettype wire