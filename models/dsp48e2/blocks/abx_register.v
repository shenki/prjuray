// Copyright 2020-2026 F4PGA Authors
// abx_register.v — DSP48E2 low-level sub-block: dual A/D input registers +
// pre-adder (UG579 Fig 2-5; E2 deltas 2/3/4 — AMULTSEL, PREADDINSEL=B,
// DREG).
//
// Config options (DB feature names):
//   DSP_A_B_DATA_AREG / ACASCREG                 {0,1,2}
//   DSP_A_B_DATA_A_INPUT                         {DIRECT,CASCADE}
//   DSP_PREADD_DATA_ADREG / DREG                 {0,1}
//   DSP_PREADD_DATA_PREADDINSEL                  {A,B}
//   DSP_MULTIPLIER_USE_MULT / AMULTSEL / BMULTSEL
//     (USE_MULT gates the D/AD register force-bypass; the *_MULTSEL pair
//     gates it too — the D path only exists to feed the multiplier)
//   DSP_PREADD_DATA_din{0..26}_{VCC,GND}         per-bit constant ties
//     (ACTIVE, delivered as the din_tie_* vector ports; generator
//     leaf-driver safety-net features, CONFIG_SURFACE §1)
//
// Data conditioning: A ties z->1, D ties z->0 (2020.1 reference).  The
// A1/A2 zero-forcing reset includes AREG==0 while the AD register's reset
// is RSTD-only — reference asymmetries preserved bit-exactly.
//
// SPDX-License-Identifier: Apache-2.0

`default_nettype none
`timescale 1ns / 1ps

module abx_register #(
  parameter integer DSP_A_B_DATA_AREG = 1,       // {0,1,2}
  parameter integer DSP_A_B_DATA_ACASCREG = 1,   // {0,1,2}
  parameter DSP_A_B_DATA_A_INPUT = "DIRECT",     // {DIRECT,CASCADE}
  parameter integer DSP_PREADD_DATA_ADREG = 1,   // {0,1}
  parameter integer DSP_PREADD_DATA_DREG = 1,    // {0,1}
  parameter DSP_PREADD_DATA_PREADDINSEL = "A",   // {A,B}
  parameter DSP_MULTIPLIER_USE_MULT = "MULTIPLY",  // {MULTIPLY,DYNAMIC,NONE}
  parameter DSP_MULTIPLIER_AMULTSEL = "A",       // {A,AD}
  parameter DSP_MULTIPLIER_BMULTSEL = "B"        // {B,AD}
) (
  input [29:0] A,
  input [29:0] ACIN,
  input [26:0] D,
  input [26:0] din_tie_vcc,
  input [26:0] din_tie_gnd,
  input [17:0] B1_reg,
  input [17:0] B_ALU,
  input [4:0] INMODE_mux,
  input clk_in,
  input rst_a,
  input rst_d,
  input ce_a1,
  input ce_a2,
  input ce_ad,
  input ce_d,
  output [29:0] A_ALU,
  output [29:0] ACOUT,
  output [26:0] A_pre,
  output [26:0] AD_DATA,
  output [17:0] B_pre
);

  localparam A_CASC = (DSP_A_B_DATA_A_INPUT == "CASCADE");
  localparam PREADD_B = (DSP_PREADD_DATA_PREADDINSEL == "B");
  localparam MULT_NONE = (DSP_MULTIPLIER_USE_MULT == "NONE");

  // ---------------- D-pin conditioning + constant ties -----------------
  // D ties z->0; the din*_VCC/GND per-bit options (ACTIVE) override the
  // routed pin on the tied bit.
  wire [26:0] D_in;
  wire [26:0] D_tied;
  genvar gi;
  generate
    for (gi = 0; gi < 27; gi = gi + 1) begin : g_din
      assign D_in[gi] = (D[gi] !== 1'bz) && D[gi];
      assign D_tied[gi] = din_tie_vcc[gi] ? 1'b1 :
                          (din_tie_gnd[gi] ? 1'b0 : D_in[gi]);
    end
  endgenerate

  // ---------------- A-pin conditioning (z->1) --------------------------
  wire [29:0] A_in;
  generate
    for (gi = 0; gi < 30; gi = gi + 1)
      assign A_in[gi] = (A[gi] === 1'bz) || A[gi];
  endgenerate

  // ---------------- A1/A2 register stage (reference asymmetry: the
  // zero-forcing reset includes AREG==0) -------------------------------
  reg [29:0] A1_reg = 30'd0;
  reg [29:0] A2_reg = 30'd0;

  always @(posedge clk_in)
    if (rst_a || DSP_A_B_DATA_AREG == 0)
      A1_reg <= 30'd0;
    else if (ce_a1)
      A1_reg <= A_CASC ? ACIN : A_in;

  always @(posedge clk_in)
    if (rst_a || DSP_A_B_DATA_AREG == 0)
      A2_reg <= 30'd0;
    else if (ce_a2) begin
      if (DSP_A_B_DATA_AREG == 2)
        A2_reg <= A1_reg;
      else
        A2_reg <= A_CASC ? ACIN : A_in;
    end

  wire [29:0] A_ALU_w = (DSP_A_B_DATA_AREG != 0) ? A2_reg :
                        (A_CASC ? ACIN : A_in);
  assign A_ALU = A_ALU_w;

  // Cascade tap: cascade-reg depth == input-reg depth -> the ALU input
  // itself is the tap; otherwise the first-stage register feeds the next
  // slice (UG579 Ch.5).
  assign ACOUT = (DSP_A_B_DATA_ACASCREG == DSP_A_B_DATA_AREG)
                 ? A_ALU_w : A1_reg;

  // ---------------- D/AD registers + pre-adder (Fig 2-5) ---------------
  // DREG/ADREG force-bypassed when neither multiplier input takes the
  // pre-add sum or the multiplier is off.
  wire DREG_eff = ((DSP_MULTIPLIER_AMULTSEL == "A" &&
                    DSP_MULTIPLIER_BMULTSEL == "B") || MULT_NONE)
                  ? 0 : DSP_PREADD_DATA_DREG;
  wire ADREG_eff = ((DSP_MULTIPLIER_AMULTSEL == "A" &&
                     DSP_MULTIPLIER_BMULTSEL == "B") || MULT_NONE)
                   ? 0 : DSP_PREADD_DATA_ADREG;

  // Pre-adder operand selects (INMODE decode, UG579 Table 2-2 notes):
  // INMODE[1]A zeroes the A pre-add input (active when PREADDINSEL=A);
  // INMODE[0] taps the A1 stage; INMODE[1]B/INMODE[4] the B-side mirror.
  wire [26:0] A_pre_w = (!PREADD_B && INMODE_mux[1]) ? 27'd0 :
                        (INMODE_mux[0] ? {3'd0, A1_reg[26:0]}
                                       : {3'd0, A_ALU_w[26:0]});
  wire [17:0] B_pre_w = (PREADD_B && INMODE_mux[1]) ? 18'd0 :
                        (INMODE_mux[4] ? B1_reg : B_ALU);
  assign A_pre = A_pre_w;
  assign B_pre = B_pre_w;

  wire [26:0] PREADD_AB = PREADD_B ? {{9{B_pre_w[17]}}, B_pre_w}
                                   : A_pre_w;
  wire [26:0] D_gated = INMODE_mux[2] ? D_DATA : 27'd0;
  wire [26:0] AD_comb = INMODE_mux[3] ? (D_gated - PREADD_AB)
                                      : (D_gated + PREADD_AB);

  reg [26:0] D_DATA_reg = 27'd0;
  reg [26:0] AD_DATA_reg = 27'd0;

  always @(posedge clk_in)
    if (rst_d || DREG_eff == 0)
      D_DATA_reg <= 27'd0;
    else if (ce_d)
      D_DATA_reg <= D_tied;

  // NB: the AD register's reset term is rst_d only (no ADREG zero-force)
  // — reference asymmetry.
  always @(posedge clk_in)
    if (rst_d)
      AD_DATA_reg <= 27'd0;
    else if (ce_ad)
      AD_DATA_reg <= AD_comb;

  wire [26:0] D_DATA = (DREG_eff == 1) ? D_DATA_reg : D_tied;
  wire [26:0] AD_DATA_w = (ADREG_eff == 1) ? AD_DATA_reg : AD_comb;
  assign AD_DATA = AD_DATA_w;

endmodule

`default_nettype wire