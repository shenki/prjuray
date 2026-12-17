// Copyright 2020-2026 F4PGA Authors
// wxz_muxes.v — DSP48E2 low-level sub-block: W/X/Y/Z operand muxes
// (UG579 Tables 2-3..2-6; E2 delta 1 — 9-bit OPMODE).
//
// Config option (DB feature name, data register):
//   DSP_ALU_RND[47:0]                          48-bit per-bit option
//     (delivered as the rnd port — ARCHITECTURE §3.1: data registers are
//     config INPUTS on the sub-blocks, defaulted from the top's options,
//     never internal constants)
//
// The post-register OPMODE inversion is consumed by ctrl_registers at
// the pin (inverter-BEL placement); this block takes the muxed bus.
// P feedback is the REGISTERED P bus in every mode (P_FDBK = ALU_OUT_reg),
// independent of PREG.  The Z mux's two 17-bit right-shift modes place
// PCIN/P[47:17] at the bottom with sign fill above.
//
// SPDX-License-Identifier: Apache-2.0

`default_nettype none
`timescale 1ns / 1ps

module wxz_muxes (
  input [8:0] OPMODE_mux,
  input [47:0] p_fdbk,
  input p_fdbk_47,
  input [47:0] rnd,
  input [47:0] C_DATA,
  input [29:0] A_ALU,
  input [17:0] B_ALU,
  input [44:0] U_alu,
  input [44:0] V_alu,
  input [47:0] PCIN,
  input MULTSIGNIN,
  output [47:0] w_mux,
  output [47:0] x_mux,
  output [47:0] y_mux,
  output [47:0] z_mux
);

  // MAC-extend (OPMODE[6:4]=100) folds MULTSIGNIN into X bit 1.
  wire [47:0] x_mac_cascd =
      (OPMODE_mux[6:4] == 3'b100) ? {46'd0, MULTSIGNIN, 1'b0}
                                  : 48'd0;

  reg [47:0] w_mux_r = 48'd0;
  reg [47:0] x_mux_r = 48'd0;
  reg [47:0] y_mux_r = 48'd0;
  reg [47:0] z_mux_r = 48'd0;

  always @* begin
    case (OPMODE_mux[8:7])
      2'd0:    w_mux_r = 48'd0;
      2'd1:    w_mux_r = p_fdbk;
      2'd2:    w_mux_r = rnd;
      default: w_mux_r = C_DATA;    // 2'd3
    endcase
  end

  always @* begin
    case (OPMODE_mux[1:0])
      2'd0:    x_mux_r = x_mac_cascd;
      2'd1:    x_mux_r = {{3{U_alu[44]}}, U_alu};
      2'd2:    x_mux_r = p_fdbk;
      default: x_mux_r = {A_ALU, B_ALU};  // 2'd3: MAC operands
    endcase
  end

  always @* begin
    case (OPMODE_mux[3:2])
      2'd0:    y_mux_r = 48'd0;
      2'd1:    y_mux_r = {3'd0, V_alu};
      2'd2:    y_mux_r = 48'hFFFFFFFFFFFF;
      default: y_mux_r = C_DATA;    // 2'd3
    endcase
  end

  // Z mux: the two 17-bit right-shift modes place PCIN/P[47:17] at the
  // bottom with sign fill above (the 9/8 split is the reference's
  // bit-exact encoding of "arithmetic shift right by 17").
  always @* begin
    case (OPMODE_mux[6:4])
      3'd0:            z_mux_r = 48'd0;
      3'd1:            z_mux_r = PCIN;
      3'd2, 3'd4:      z_mux_r = p_fdbk;
      3'd3:            z_mux_r = C_DATA;
      3'd5:            z_mux_r = {{9{PCIN[47]}}, {8{PCIN[47]}},
                                  PCIN[47:17]};
      default:         z_mux_r = {{9{p_fdbk_47}}, {8{p_fdbk[47]}},
                                  p_fdbk[47:17]};  // 3'd6, 3'd7
    endcase
  end

  assign w_mux = w_mux_r;
  assign x_mux = x_mux_r;
  assign y_mux = y_mux_r;
  assign z_mux = z_mux_r;

endmodule

`default_nettype wire