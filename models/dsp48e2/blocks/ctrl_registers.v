// Copyright 2020-2026 F4PGA Authors
// ctrl_registers.v — DSP48E2 low-level sub-block: control-bus registration
// (UG579 Fig 2-8: OPMODE/CARRYINSEL/ALUMODE/CARRYIN/INMODE register stages)
// plus the control-pin conditioning that feeds them.
//
// Config options (DB feature names):
//   DSP_ALU_OPMODEREG / ALUMODEREG / CARRYINREG / CARRYINSELREG {0,1}
//   DSP_PREADD_DATA_INMODEREG                       {0,1}
//   DSP_ALU_IS_OPMODE_INVERTED[8:0]                 per-bit inverter
//   DSP_ALU_IS_ALUMODE_INVERTED[3:0]                per-bit inverter
//   DSP_ALU_IS_INMODE_INVERTED[4:0]                 per-bit inverter
//   CARRYIN_IS_CARRYIN_INVERTED                     {0,1} inverter
//   CARRYIN_CARRYIN_LEVEL                           {0,1} INERT
//   DSP_ALU_cinsel{0,1,2}_{VCC,GND}                 per-bit constant ties
//     (ACTIVE: a tied CARRYINSEL bit drives its pin regardless of the
//     routed value — fasm.cc write_const_pins precedent; delivered as
//     the cinsel_tie_* vector ports, per-bit options at the top).
//
// Inversions apply at the PIN (before the register), matching the
// inverter-BEL placement and the golden-proven functional model; the
// INMODE register's reset term includes INMODEREG==0 and CEINMODE is
// the one unconditioned clock-enable — both bit-exact reference
// asymmetries (see dsp48e2_func.v §2 notes).
//
// SPDX-License-Identifier: Apache-2.0

`default_nettype none
`timescale 1ns / 1ps

module ctrl_registers #(
  parameter integer DSP_ALU_OPMODEREG = 1,       // {0,1}
  parameter integer DSP_ALU_ALUMODEREG = 1,      // {0,1}
  parameter integer DSP_ALU_CARRYINREG = 1,      // {0,1}
  parameter integer DSP_ALU_CARRYINSELREG = 1,   // {0,1}
  parameter integer DSP_PREADD_DATA_INMODEREG = 1,  // {0,1}
  parameter [8:0] DSP_ALU_IS_OPMODE_INVERTED = 9'b000000000,
  parameter [3:0] DSP_ALU_IS_ALUMODE_INVERTED = 4'b0000,
  parameter [4:0] DSP_ALU_IS_INMODE_INVERTED = 5'b00000,
  parameter CARRYIN_IS_CARRYIN_INVERTED = 1'b0,
  parameter CARRYIN_CARRYIN_LEVEL = 1'b0         // inert (placement)
) (
  input [8:0] OPMODE,
  input [3:0] ALUMODE,
  input [4:0] INMODE,
  input [2:0] CARRYINSEL,
  input CARRYIN,
  input [2:0] cinsel_tie_vcc,
  input [2:0] cinsel_tie_gnd,
  input clk_in,
  input rst_ctrl,
  input rst_alumode,
  input rst_inmode,
  input rst_carryin,
  input ce_ctrl,
  input ce_alumode,
  input ce_inmode,
  input ce_carryin,
  output [8:0] OPMODE_mux,
  output [2:0] CARRYINSEL_mux,
  output [3:0] ALUMODE_DATA,
  output CARRYIN_mux,
  output [4:0] INMODE_mux
);

  // ---------------- pin conditioning (inversion at the pin) ------------
  wire [8:0] OPMODE_in;
  wire [3:0] ALUMODE_in;
  wire [4:0] INMODE_in;
  wire [2:0] CARRYINSEL_raw;
  wire [2:0] CARRYINSEL_tied;

  genvar gi;
  generate
    for (gi = 0; gi < 9; gi = gi + 1)
      assign OPMODE_in[gi] =
          (OPMODE[gi] !== 1'bz) &&
          (OPMODE[gi] ^ DSP_ALU_IS_OPMODE_INVERTED[gi]);
    for (gi = 0; gi < 4; gi = gi + 1)
      assign ALUMODE_in[gi] =
          (ALUMODE[gi] !== 1'bz) &&
          (ALUMODE[gi] ^ DSP_ALU_IS_ALUMODE_INVERTED[gi]);
    for (gi = 0; gi < 5; gi = gi + 1)
      assign INMODE_in[gi] =
          (INMODE[gi] !== 1'bz) &&
          (INMODE[gi] ^ DSP_ALU_IS_INMODE_INVERTED[gi]);
    for (gi = 0; gi < 3; gi = gi + 1) begin
      assign CARRYINSEL_raw[gi] =
          (CARRYINSEL[gi] !== 1'bz) && CARRYINSEL[gi];
      // constant-tie options (ACTIVE): tied bit wins over the routed pin
      assign CARRYINSEL_tied[gi] = cinsel_tie_vcc[gi] ? 1'b1 :
                                   (cinsel_tie_gnd[gi] ? 1'b0 :
                                    CARRYINSEL_raw[gi]);
    end
  endgenerate

  wire CARRYIN_pre = (CARRYIN !== 1'bz) &&
                     (CARRYIN ^ CARRYIN_IS_CARRYIN_INVERTED);

  // ---------------- register stages (UG579 Fig 2-8) --------------------
  reg [8:0] OPMODE_reg = 9'd0;
  reg [2:0] CARRYINSEL_reg = 3'd0;
  reg [3:0] ALUMODE_reg = 4'd0;
  reg CARRYIN_reg = 1'b0;
  reg [4:0] INMODE_reg = 5'd0;

  always @(posedge clk_in)
    if (rst_ctrl)
      OPMODE_reg <= 9'd0;
    else if (ce_ctrl)
      OPMODE_reg <= OPMODE_in;

  always @(posedge clk_in)
    if (rst_ctrl)
      CARRYINSEL_reg <= 3'd0;
    else if (ce_ctrl)
      CARRYINSEL_reg <= CARRYINSEL_tied;

  always @(posedge clk_in)
    if (rst_alumode)
      ALUMODE_reg <= 4'd0;
    else if (ce_alumode)
      ALUMODE_reg <= ALUMODE_in;

  always @(posedge clk_in)
    if (rst_carryin)
      CARRYIN_reg <= 1'b0;
    else if (ce_carryin)
      CARRYIN_reg <= CARRYIN_pre;

  // NB: the INMODE register's reset term includes INMODEREG==0 (the
  // register is bypassed entirely when INMODEREG=0) — reference asymmetry.
  always @(posedge clk_in)
    if (rst_inmode || DSP_PREADD_DATA_INMODEREG == 0)
      INMODE_reg <= 5'd0;
    else if (ce_inmode)
      INMODE_reg <= INMODE_in;

  // ---------------- register-bypass muxes ------------------------------
  assign OPMODE_mux = (DSP_ALU_OPMODEREG == 1) ? OPMODE_reg : OPMODE_in;
  assign CARRYINSEL_mux =
      (DSP_ALU_CARRYINSELREG == 1) ? CARRYINSEL_reg : CARRYINSEL_tied;
  assign ALUMODE_DATA =
      (DSP_ALU_ALUMODEREG == 1) ? ALUMODE_reg : ALUMODE_in;
  assign CARRYIN_mux =
      (DSP_ALU_CARRYINREG == 1) ? CARRYIN_reg : CARRYIN_pre;
  assign INMODE_mux =
      (DSP_PREADD_DATA_INMODEREG == 1) ? INMODE_reg : INMODE_in;

endmodule

`default_nettype wire