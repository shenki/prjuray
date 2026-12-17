// Copyright 2020-2026 F4PGA Authors
// p_register.v — DSP48E2 low-level sub-block: P-register group + output
// muxes (UG579 Fig 2-2, Ch.5; the cascade muxes ACOUT/BCOUT live in
// abx_register/by_register — dedicated column routing, zero config bits).
//
// Config option (DB feature name):
//   DSP_OUTPUT_PREG                            {0,1}
//
// Registered pair: COUT/ALUMODE10/multsign/ALU_OUT/XOROUT, reset by
// rst_p (RSTP path — IS_RSTP_INVERTED consumed in reset_tree) or the
// pattern-detector autoreset; clocked on cep_in when PREG=1.  P_FDBK is
// the REGISTERED P bus in every mode, independent of PREG.  CARRYCASCOUT:
// registered pair when PREG, else combinational pair.
//
// SPDX-License-Identifier: Apache-2.0

`default_nettype none
`timescale 1ns / 1ps

module p_register #(
  parameter integer DSP_OUTPUT_PREG = 1         // {0,1}
) (
  input [47:0] ALU_OUT_comb,
  input [7:0] XOROUT_comb,
  input [3:0] COUT_comb,
  input alumode_sub,
  input multsign_alu,
  input auto_reset,
  input clk_in,
  input rst_p,
  input cep_in,
  output [47:0] P,
  output [47:0] PCOUT,
  output [7:0] XOROUT,
  output [3:0] CARRYOUT,
  output MULTSIGNOUT,
  output CARRYCASCOUT,
  output [47:0] p_fdbk,
  output ccout_reg
);

  reg [3:0] COUT_reg = 4'd0;
  reg ALUMODE10_reg = 1'b0;
  reg multsign_reg = 1'b0;
  reg [47:0] ALU_OUT_reg = 48'd0;
  reg [7:0] XOROUT_reg = 8'd0;

  always @(posedge clk_in)
    if (rst_p || auto_reset) begin
      COUT_reg <= 4'd0;
      ALUMODE10_reg <= 1'b0;
      multsign_reg <= 1'b0;
      ALU_OUT_reg <= 48'd0;
      XOROUT_reg <= 8'd0;
    end else if (cep_in && DSP_OUTPUT_PREG == 1) begin
      COUT_reg <= COUT_comb;
      ALUMODE10_reg <= alumode_sub;
      multsign_reg <= multsign_alu;
      ALU_OUT_reg <= ALU_OUT_comb;
      XOROUT_reg <= XOROUT_comb;
    end

  wire [47:0] P_sel = (DSP_OUTPUT_PREG == 1) ? ALU_OUT_reg
                                             : ALU_OUT_comb;

  assign P = P_sel;
  assign PCOUT = P_sel;   // PCOUT is the P bus (P_FDBK source)
  assign XOROUT = (DSP_OUTPUT_PREG == 1) ? XOROUT_reg : XOROUT_comb;
  assign CARRYOUT = (DSP_OUTPUT_PREG == 1) ? COUT_reg : COUT_comb;
  assign MULTSIGNOUT =
      (DSP_OUTPUT_PREG == 1) ? multsign_reg : multsign_alu;
  // CARRYCASCOUT: registered pair when PREG, else combinational pair.
  // CCOUT source is the REGISTERED pair only (ALUMODE10_reg/COUT_reg).
  assign ccout_reg = ALUMODE10_reg ^ COUT_reg[3];
  assign CARRYCASCOUT = (DSP_OUTPUT_PREG == 1) ? ccout_reg
                         : (alumode_sub ^ COUT_comb[3]);
  assign p_fdbk = ALU_OUT_reg;

endmodule

`default_nettype wire