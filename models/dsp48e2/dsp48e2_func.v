// Copyright 2020-2026 F4PGA Authors
// dsp48e2_func.v — behavioural DSP48E2 functional model (prjuray).
//
// Port/parameter surface: AMD XilinxUnisimLibrary DSP48E2.v, Vivado 2020.1
// baseline (Apache-2.0, 2020-07-22 commit), with the XIL_TIMING-gated LOC
// parameter deliberately dropped (placement, not bitstream configuration).
//
// This file is an INDEPENDENT implementation of the documented DSP48E2
// behaviour (UG579 v1.11, "UltraScale Architecture DSP48E2 Slice"); the
// Apache-2.0 unisim DSP48E2.v is compiled as the golden reference under
// tb/ only and no vendor code is reproduced here.  Where the 2020.1
// reference and the guide could disagree, the reference is the contract
// (feasibility REPORT.md key finding 4).  E1->E2 semantic deltas covered
// (relative to the Yosys cells_sim.v DSP48E1 pattern, ISC):
//
//   1.  9-bit OPMODE: [8:7] W-mux, [6:4] Z-mux (incl. the two 17-bit
//       right-shift modes), [3:2] Y-mux, [1:0] X-mux (UG579 Tbl 2-3..2-6)
//   2.  AMULTSEL / BMULTSEL (A|AD and B|AD multiplier inputs)
//   3.  PREADDINSEL = B (D port reaches the pre-adder via the B path)
//   4.  DREG replaces the E1 USE_DPORT; D is always 27-bit
//   5.  Wide XOR: USE_WIDEXOR x XORSIMD (XOR12 / XOR24_48_96) -> XOROUT;
//       NOTE: UG579 v1.10 changed the XOR24_48_96 input-bit mapping
//       (revision history) — the mapping below is pinned to the v1.11
//       tables / 2020.1 reference (the documented drift canary)
//   6.  Rounding: SEL_MASK = MASK/C/ROUNDING_MODE1/ROUNDING_MODE2 with RND
//   7.  Pattern detect: USE_PATTERN_DETECT, SEL_PATTERN, AUTORESET_PATDET,
//       AUTORESET_PRIORITY, PATTERNBDETECT
//   8.  SIMD: ONE48 / TWO24 / FOUR12 slicing of multiply/ALU/XOR/pattern
//   9.  USE_MULT = NONE / DYNAMIC / MULTIPLY
//  10.  Cascade: (AREG,ACASCREG) / (BREG,BCASCREG) pair rules, ACOUT/BCOUT
//       stage tap, CARRYCASC/MULTSIGN cascade as plain wires
//  11.  Register stages AREG/BREG 0/1/2, ADREG, CREG, DREG, MREG, PREG and
//       the control regs (OPMODE/ALUMODE/INMODE/CARRYIN/CARRYINSEL)
//  12.  3-bit CARRYINSEL -> 8-input carry-in mux (UG579 Table 2-8)
//  13.  4-bit ALUMODE two-stage add/sub/logic with 4-input logic and the
//       ADDSUB column pin (UG579 Tables 2-7/2-10)
//
// X-propagation follows the 2020.1 reference exactly: the only X sources
// are the SIMD/multiply-mode CARRYOUT masks and OVERFLOW/UNDERFLOW without
// PATDET (all documented below); everything else is deterministic on
// 0/1 stimulus.  Floating input pins tie per the reference: data A/B/C to
// 1, D and every control/enable/reset pin to 0.
//
// SPDX-License-Identifier: Apache-2.0

`default_nettype none
`timescale 1ns / 1ps

module dsp48e2_func #(
  // ---- 46 configuration parameters (unisim E2 surface = corpus
  //      surface; the feasibility prose's "39" undercounts — see
  //      models/dsp48e2/tests/fixtures.  Legal value sets per UG579
  //      Table 3-3 / build/meta/prims) ----
  parameter integer ACASCREG = 1,          // {0,1,2}
  parameter integer ADREG = 1,             // {0,1}
  parameter integer ALUMODEREG = 1,        // {0,1}
  parameter AMULTSEL = "A",                // {A,AD}
  parameter integer AREG = 1,              // {0,1,2}
  parameter AUTORESET_PATDET = "NO_RESET", // {NO_RESET,RESET_MATCH,
                                           //  RESET_NOT_MATCH}
  parameter AUTORESET_PRIORITY = "RESET",  // {RESET,CEP}
  parameter A_INPUT = "DIRECT",            // {DIRECT,CASCADE}
  parameter integer BCASCREG = 1,          // {0,1,2}
  parameter BMULTSEL = "B",                // {B,AD}
  parameter integer BREG = 1,              // {0,1,2}
  parameter B_INPUT = "DIRECT",            // {DIRECT,CASCADE}
  parameter integer CARRYINREG = 1,        // {0,1}
  parameter integer CARRYINSELREG = 1,     // {0,1}
  parameter integer CREG = 1,              // {0,1}
  parameter integer DREG = 1,              // {0,1}
  parameter integer INMODEREG = 1,         // {0,1}
  parameter [3:0] IS_ALUMODE_INVERTED = 4'b0000,
  parameter [0:0] IS_CARRYIN_INVERTED = 1'b0,
  parameter [0:0] IS_CLK_INVERTED = 1'b0,
  parameter [4:0] IS_INMODE_INVERTED = 5'b00000,
  parameter [8:0] IS_OPMODE_INVERTED = 9'b000000000,
  parameter [0:0] IS_RSTALLCARRYIN_INVERTED = 1'b0,
  parameter [0:0] IS_RSTALUMODE_INVERTED = 1'b0,
  parameter [0:0] IS_RSTA_INVERTED = 1'b0,
  parameter [0:0] IS_RSTB_INVERTED = 1'b0,
  parameter [0:0] IS_RSTCTRL_INVERTED = 1'b0,
  parameter [0:0] IS_RSTC_INVERTED = 1'b0,
  parameter [0:0] IS_RSTD_INVERTED = 1'b0,
  parameter [0:0] IS_RSTINMODE_INVERTED = 1'b0,
  parameter [0:0] IS_RSTM_INVERTED = 1'b0,
  parameter [0:0] IS_RSTP_INVERTED = 1'b0,
  parameter [47:0] MASK = 48'h3FFFFFFFFFFF,   // DATA (48-bit option)
  parameter integer MREG = 1,                 // {0,1}
  parameter integer OPMODEREG = 1,            // {0,1}
  parameter [47:0] PATTERN = 48'h000000000000, // DATA (48-bit option)
  parameter PREADDINSEL = "A",                // {A,B}
  parameter integer PREG = 1,                 // {0,1}
  parameter [47:0] RND = 48'h000000000000,    // DATA (48-bit option)
  parameter SEL_MASK = "MASK",  // {MASK,C,ROUNDING_MODE1,ROUNDING_MODE2}
  parameter SEL_PATTERN = "PATTERN",  // {PATTERN,C}
  parameter USE_MULT = "MULTIPLY",  // {MULTIPLY,DYNAMIC,NONE}
  parameter USE_PATTERN_DETECT = "NO_PATDET",  // {NO_PATDET,PATDET}
  parameter USE_SIMD = "ONE48",     // {ONE48,TWO24,FOUR12}
  parameter USE_WIDEXOR = "FALSE",  // {TRUE,FALSE}
  parameter XORSIMD = "XOR24_48_96"  // {XOR24_48_96,XOR12}
  // NOT parameters (deliberate): EN_SCAN (scan infrastructure, always
  // NO_SCAN in the corpora), LOC (placement), and the synthesis-only
  // properties of build/meta/prims (BLOCK_SYNTH.* etc. — not config bits).
) (
  // ---- outputs (12 ports / 162 primitive pins) ----
  output [29:0] ACOUT,
  output [17:0] BCOUT,
  output CARRYCASCOUT,
  output [3:0] CARRYOUT,
  output MULTSIGNOUT,
  output OVERFLOW,
  output [47:0] P,
  output PATTERNBDETECT,
  output PATTERNDETECT,
  output [47:0] PCOUT,
  output UNDERFLOW,
  output [7:0] XOROUT,
  // ---- inputs (38 ports / 267 primitive pins) ----
  input [29:0] A,
  input [29:0] ACIN,
  input [3:0] ALUMODE,
  input [17:0] B,
  input [17:0] BCIN,
  input [47:0] C,
  input CARRYCASCIN,
  input CARRYIN,
  input [2:0] CARRYINSEL,
  input CEA1,
  input CEA2,
  input CEAD,
  input CEALUMODE,
  input CEB1,
  input CEB2,
  input CEC,
  input CECARRYIN,
  input CECTRL,
  input CED,
  input CEINMODE,
  input CEM,
  input CEP,
  input CLK,
  input [26:0] D,
  input [4:0] INMODE,
  input MULTSIGNIN,
  input [8:0] OPMODE,
  input [47:0] PCIN,
  input RSTA,
  input RSTALLCARRYIN,
  input RSTALUMODE,
  input RSTB,
  input RSTC,
  input RSTCTRL,
  input RSTD,
  input RSTINMODE,
  input RSTM,
  input RSTP
);
  // ================================================================
  // 0. Parameter decoding + legality gates
  // ================================================================
  // Illegal parameter sets abort the simulation at time 0 (the golden-diff
  // harness only ever elaborates legal cross-products; the gate is the
  // model-side guard the mapping layer's LEGALITY_RULES mirror).
  initial begin
    if ((AREG != 0 && AREG != 1 && AREG != 2) ||
        (ACASCREG != 0 && ACASCREG != 1 && ACASCREG != 2) ||
        (BREG != 0 && BREG != 1 && BREG != 2) ||
        (BCASCREG != 0 && BCASCREG != 1 && BCASCREG != 2))
      begin
        $display("dsp48e2_func: illegal REG/CASCREG params (%0d/%0d/%0d/%0d)",
                 AREG, ACASCREG, BREG, BCASCREG);
        $finish;
      end
    if ((AREG == 0 || AREG == 1) && AREG != ACASCREG)
      begin
        $display("dsp48e2_func: AREG=%0d requires ACASCREG=%0d",
                 AREG, ACASCREG);
        $finish;
      end
    if (AREG == 2 && ACASCREG == 0)
      begin
        $display("dsp48e2_func: AREG=2 requires ACASCREG 1 or 2");
        $finish;
      end
    if ((BREG == 0 || BREG == 1) && BREG != BCASCREG)
      begin
        $display("dsp48e2_func: BREG=%0d requires BCASCREG=%0d",
                 BREG, BCASCREG);
        $finish;
      end
    if (BREG == 2 && BCASCREG == 0)
      begin
        $display("dsp48e2_func: BREG=2 requires BCASCREG 1 or 2");
        $finish;
      end
    if (USE_MULT == "NONE" && MREG != 0)
      begin
        $display("dsp48e2_func: USE_MULT=NONE requires MREG=0 (got %0d)",
                 MREG);
        $finish;
      end
  end

  localparam A_CASC = (A_INPUT == "CASCADE");
  localparam B_CASC = (B_INPUT == "CASCADE");
  localparam A_MULT_AD = (AMULTSEL == "AD");
  localparam B_MULT_AD = (BMULTSEL == "AD");
  localparam PREADD_B = (PREADDINSEL == "B");
  localparam MULT_NONE = (USE_MULT == "NONE");
  localparam SIMD_ONE48 = (USE_SIMD == "ONE48");
  localparam SIMD_FOUR12 = (USE_SIMD == "FOUR12");
  localparam WIDEXOR_ON = (USE_WIDEXOR == "TRUE");
  localparam XOR_MODE12 = (XORSIMD == "XOR12");
  localparam MASK_SEL_C = (SEL_MASK == "C");
  localparam MASK_RM1 = (SEL_MASK == "ROUNDING_MODE1");
  localparam MASK_RM2 = (SEL_MASK == "ROUNDING_MODE2");
  localparam PATSEL_C = (SEL_PATTERN == "C");
  localparam PATDET_ON = (USE_PATTERN_DETECT == "PATDET");
  localparam AR_MATCH = (AUTORESET_PATDET == "RESET_MATCH");
  localparam AR_NOT_MATCH = (AUTORESET_PATDET == "RESET_NOT_MATCH");
  localparam AR_CEP = (AUTORESET_PRIORITY == "CEP");

  // ================================================================
  // 1. Input conditioning (reference tie behaviour, delta-free)
  // ================================================================
  // Data A/B/C float-high (z->1), D floats low (z->0); control/enable/
  // reset pins float low.  IS_*_INVERTED are XORed in at the pin (the
  // site realises them as inverter-BEL site-pips, *.SP.D.O features).
  wire [29:0] A_in;
  wire [17:0] B_in;
  wire [47:0] C_in;
  wire [26:0] D_in;
  wire [3:0] ALUMODE_in;
  wire [4:0] INMODE_in;
  wire [8:0] OPMODE_in;
  wire [2:0] CARRYINSEL_in;
  wire CARRYIN_pre, CLK_pre;
  wire RSTA_pre, RSTB_pre, RSTC_pre, RSTD_pre, RSTM_pre, RSTP_pre;
  wire RSTCTRL_pre, RSTINMODE_pre, RSTALLCARRYIN_pre, RSTALUMODE_pre;
  wire CEA1_in, CEA2_in, CEAD_in, CEALUMODE_in, CEB1_in, CEB2_in;
  wire CEC_in, CECARRYIN_in, CECTRL_in, CED_in, CEM_in, CEP_in;

  genvar gi;
  generate
    for (gi = 0; gi < 30; gi = gi + 1)
      assign A_in[gi] = (A[gi] === 1'bz) || A[gi];
    for (gi = 0; gi < 18; gi = gi + 1)
      assign B_in[gi] = (B[gi] === 1'bz) || B[gi];
    for (gi = 0; gi < 48; gi = gi + 1)
      assign C_in[gi] = (C[gi] === 1'bz) || C[gi];
    for (gi = 0; gi < 27; gi = gi + 1)
      assign D_in[gi] = (D[gi] !== 1'bz) && D[gi];
    for (gi = 0; gi < 4; gi = gi + 1)
      assign ALUMODE_in[gi] =
          (ALUMODE[gi] !== 1'bz) &&
          (ALUMODE[gi] ^ IS_ALUMODE_INVERTED[gi]);
    for (gi = 0; gi < 5; gi = gi + 1)
      assign INMODE_in[gi] =
          (INMODE[gi] !== 1'bz) &&
          (INMODE[gi] ^ IS_INMODE_INVERTED[gi]);
    for (gi = 0; gi < 9; gi = gi + 1)
      assign OPMODE_in[gi] =
          (OPMODE[gi] !== 1'bz) &&
          (OPMODE[gi] ^ IS_OPMODE_INVERTED[gi]);
    for (gi = 0; gi < 3; gi = gi + 1)
      assign CARRYINSEL_in[gi] =
          (CARRYINSEL[gi] !== 1'bz) && CARRYINSEL[gi];
  endgenerate

  assign CARRYIN_pre = (CARRYIN !== 1'bz) &&
                       (CARRYIN ^ IS_CARRYIN_INVERTED);
  assign CLK_pre = (CLK !== 1'bz) && (CLK ^ IS_CLK_INVERTED);
  assign RSTA_pre = (RSTA !== 1'bz) && (RSTA ^ IS_RSTA_INVERTED);
  assign RSTB_pre = (RSTB !== 1'bz) && (RSTB ^ IS_RSTB_INVERTED);
  assign RSTC_pre = (RSTC !== 1'bz) && (RSTC ^ IS_RSTC_INVERTED);
  assign RSTD_pre = (RSTD !== 1'bz) && (RSTD ^ IS_RSTD_INVERTED);
  assign RSTM_pre = (RSTM !== 1'bz) && (RSTM ^ IS_RSTM_INVERTED);
  assign RSTP_pre = (RSTP !== 1'bz) && (RSTP ^ IS_RSTP_INVERTED);
  assign RSTCTRL_pre = (RSTCTRL !== 1'bz) &&
                       (RSTCTRL ^ IS_RSTCTRL_INVERTED);
  assign RSTINMODE_pre = (RSTINMODE !== 1'bz) &&
                         (RSTINMODE ^ IS_RSTINMODE_INVERTED);
  assign RSTALLCARRYIN_pre = (RSTALLCARRYIN !== 1'bz) &&
                             (RSTALLCARRYIN ^ IS_RSTALLCARRYIN_INVERTED);
  assign RSTALUMODE_pre = (RSTALUMODE !== 1'bz) &&
                          (RSTALUMODE ^ IS_RSTALUMODE_INVERTED);
  assign CEA1_in = (CEA1 !== 1'bz) && CEA1;
  assign CEA2_in = (CEA2 !== 1'bz) && CEA2;
  assign CEAD_in = (CEAD !== 1'bz) && CEAD;
  assign CEALUMODE_in = (CEALUMODE !== 1'bz) && CEALUMODE;
  assign CEB1_in = (CEB1 !== 1'bz) && CEB1;
  assign CEB2_in = (CEB2 !== 1'bz) && CEB2;
  assign CEC_in = (CEC !== 1'bz) && CEC;
  assign CECARRYIN_in = (CECARRYIN !== 1'bz) && CECARRYIN;
  assign CECTRL_in = (CECTRL !== 1'bz) && CECTRL;
  assign CED_in = (CED !== 1'bz) && CED;
  assign CEM_in = (CEM !== 1'bz) && CEM;
  assign CEP_in = (CEP !== 1'bz) && CEP;
  // The reference ties CEINMODE straight through (no z-conditioning) —
  // preserved bit-exactly.
  wire CEINMODE_in = CEINMODE;

  wire CLK_in = CLK_pre;

  // ================================================================
  // 2. Control register stages (OPMODE/CARRYINSEL/ALUMODE/CARRYIN/
  //    INMODE — UG579 Fig 2-8; IS_*_INVERTED applied at the pin above,
  //    i.e. BEFORE the register, matching the inverter-BEL placement)
  // ================================================================
  reg [8:0] OPMODE_reg = 9'd0;
  reg [2:0] CARRYINSEL_reg = 3'd0;
  reg [3:0] ALUMODE_reg = 4'd0;
  reg CARRYIN_reg = 1'b0;
  reg [4:0] INMODE_reg = 5'd0;

  always @(posedge CLK_in)
    if (RSTCTRL_pre)
      OPMODE_reg <= 9'd0;
    else if (CECTRL_in)
      OPMODE_reg <= OPMODE_in;

  always @(posedge CLK_in)
    if (RSTCTRL_pre)
      CARRYINSEL_reg <= 3'd0;
    else if (CECTRL_in)
      CARRYINSEL_reg <= CARRYINSEL_in;

  always @(posedge CLK_in)
    if (RSTALUMODE_pre)
      ALUMODE_reg <= 4'd0;
    else if (CEALUMODE_in)
      ALUMODE_reg <= ALUMODE_in;

  always @(posedge CLK_in)
    if (RSTALLCARRYIN_pre)
      CARRYIN_reg <= 1'b0;
    else if (CECARRYIN_in)
      CARRYIN_reg <= CARRYIN_pre;

  // NB: the INMODE register's reset term includes INMODEREG==0 (the
  // register is bypassed entirely when INMODEREG=0), matching the
  // reference; its clock enable (CEINMODE) is the one un-conditioned pin.
  always @(posedge CLK_in)
    if (RSTINMODE_pre || INMODEREG == 0)
      INMODE_reg <= 5'd0;
    else if (CEINMODE_in)
      INMODE_reg <= INMODE_in;

  wire [8:0] OPMODE_mux = (OPMODEREG == 1) ? OPMODE_reg : OPMODE_in;
  wire [2:0] CARRYINSEL_mux =
      (CARRYINSELREG == 1) ? CARRYINSEL_reg : CARRYINSEL_in;
  wire [3:0] ALUMODE_DATA =
      (ALUMODEREG == 1) ? ALUMODE_reg : ALUMODE_in;
  wire CARRYIN_mux = (CARRYINREG == 1) ? CARRYIN_reg : CARRYIN_pre;
  wire [4:0] INMODE_mux =
      (INMODEREG == 1) ? INMODE_reg : INMODE_in;

  // ================================================================
  // 3. Input data register stages + cascade taps (UG579 Fig 2-5..2-7)
  // ================================================================
  // A path: two-stage A/D register.  NOTE the reference asymmetry: the
  // A1/A2 zero-forcing reset includes AREG==0, but the B2 register's
  // reset does NOT include BREG==0 (a B2 that is simply never clocked
  // when BREG<2) — reproduced bit-exactly (dynamic-register revision
  // history, unisim 2020.1).
  reg [29:0] A1_reg = 30'd0;
  reg [29:0] A2_reg = 30'd0;
  reg [17:0] B1_reg = 18'd0;
  reg [17:0] B2_reg = 18'd0;
  reg [47:0] C_reg = 48'd0;

  always @(posedge CLK_in)
    if (RSTA_pre || AREG == 0)
      A1_reg <= 30'd0;
    else if (CEA1_in)
      A1_reg <= A_CASC ? ACIN : A_in;

  always @(posedge CLK_in)
    if (RSTA_pre || AREG == 0)
      A2_reg <= 30'd0;
    else if (CEA2_in) begin
      if (AREG == 2)
        A2_reg <= A1_reg;
      else
        A2_reg <= A_CASC ? ACIN : A_in;
    end

  always @(posedge CLK_in)
    if (RSTB_pre || BREG == 0)
      B1_reg <= 18'd0;
    else if (CEB1_in)
      B1_reg <= B_CASC ? BCIN : B_in;

  always @(posedge CLK_in)
    if (RSTB_pre)
      B2_reg <= 18'd0;
    else if (CEB2_in) begin
      if (BREG == 2)
        B2_reg <= B1_reg;
      else
        B2_reg <= B_CASC ? BCIN : B_in;
    end

  always @(posedge CLK_in)
    if (RSTC_pre || CREG == 0)
      C_reg <= 48'd0;
    else if (CEC_in)
      C_reg <= C_in;

  wire [29:0] A_ALU = (AREG != 0) ? A2_reg :
                      (A_CASC ? ACIN : A_in);
  wire [17:0] B_ALU = (BREG != 0) ? B2_reg :
                      (B_CASC ? BCIN : B_in);
  wire [47:0] C_DATA = (CREG == 1) ? C_reg : C_in;

  // Cascade taps: when the cascade-reg depth equals the input-reg depth
  // the ALU input itself is the tap (zero extra latency); otherwise the
  // first-stage register feeds the next slice (UG579 Ch.5).
  assign ACOUT = (ACASCREG == AREG) ? A_ALU : A1_reg;
  assign BCOUT = (BCASCREG == BREG) ? B_ALU : B1_reg;

  // ================================================================
  // 4. Pre-adder + D/AD registers (UG579 Fig 2-5; deltas 2/3/4)
  // ================================================================
  // DREG/ADREG are force-bypassed when neither multiplier input takes
  // the pre-add sum (AMULTSEL=A and BMULTSEL=B) or the multiplier is
  // off — the D path only exists to feed the multiplier then.
  wire DREG_eff = (!(AMULTSEL == "A" && BMULTSEL == "B") &&
                   !MULT_NONE) ? DREG : 0;
  wire ADREG_eff = (!(AMULTSEL == "A" && BMULTSEL == "B") &&
                    !MULT_NONE) ? ADREG : 0;

  // Pre-adder operand selects (INMODE decode, UG579 Table 2-2 notes):
  //   A side: INMODE[1]A zeroes the A pre-add input — active when
  //           PREADDINSEL=A; INMODE[0] taps the A1 stage instead of
  //           the ALU-facing A.
  //   B side: INMODE[1]B zeroes it — active when PREADDINSEL=B;
  //           INMODE[4] taps the B1 stage.
  wire [26:0] A_pre = (!PREADD_B && INMODE_mux[1]) ? 27'd0 :
                      (INMODE_mux[0] ? {3'd0, A1_reg[26:0]}
                                     : {3'd0, A_ALU[26:0]});
  wire [17:0] B_pre = (PREADD_B && INMODE_mux[1]) ? 18'd0 :
                      (INMODE_mux[4] ? B1_reg : B_ALU);

  wire [26:0] PREADD_AB = PREADD_B ? {{9{B_pre[17]}}, B_pre} : A_pre;
  wire [26:0] D_gated = INMODE_mux[2] ? D_DATA : 27'd0;
  wire [26:0] AD_comb = INMODE_mux[3] ? (D_gated - PREADD_AB)
                                      : (D_gated + PREADD_AB);

  reg [26:0] D_DATA_reg = 27'd0;
  reg [26:0] AD_DATA_reg = 27'd0;

  always @(posedge CLK_in)
    if (RSTD_pre || DREG_eff == 0)
      D_DATA_reg <= 27'd0;
    else if (CED_in)
      D_DATA_reg <= D_in;

  // NB: the AD register's reset term is RSTD only (no ADREG zero-force),
  // matching the reference.
  always @(posedge CLK_in)
    if (RSTD_pre)
      AD_DATA_reg <= 27'd0;
    else if (CEAD_in)
      AD_DATA_reg <= AD_comb;

  wire [26:0] D_DATA = (DREG_eff == 1) ? D_DATA_reg : D_in;
  wire [26:0] AD_DATA = (ADREG_eff == 1) ? AD_DATA_reg : AD_comb;

  // ================================================================
  // 5. Multiplier (27x18 two's-complement, UG579 Fig 2-12/2-13)
  // ================================================================
  wire [26:0] a_mult = A_MULT_AD ? AD_DATA : A_pre;
  // BMULTSEL=AD takes the low 18 bits of the pre-adder sum (the
  // reference truncates the 27-bit AD bus into the 18-bit B-multiplier
  // operand).
  wire [17:0] b_mult = B_MULT_AD ? AD_DATA[17:0] : B_pre;

  wire [44:0] mult_prod = MULT_NONE ? 45'd0
                                    : ({{18{a_mult[26]}}, a_mult} *
                                       {{27{b_mult[17]}}, b_mult});

  // U/V split: U carries the odd partial products with a forced sign
  // bit, V the even ones with the inverted product sign (the E2
  // MAC-cascade encoding).
  wire [44:0] U_comb = {1'b1, mult_prod[43:0] & 44'h55555555555};
  wire [44:0] V_comb = {~mult_prod[44],
                        mult_prod[43:0] & 44'haaaaaaaaaaa};

  reg [44:0] U_reg = 45'd0;
  reg [44:0] V_reg = 45'd0;

  always @(posedge CLK_in)
    if (RSTM_pre || MREG == 0) begin
      U_reg <= 45'd0;
      V_reg <= 45'd0;
    end else if (CEM_in) begin
      U_reg <= U_comb;
      V_reg <= V_comb;
    end

  wire [44:0] U_data = (MREG == 1) ? U_reg : U_comb;
  wire [44:0] V_data = (MREG == 1) ? V_reg : V_comb;

  // Outside ONE48 the U/V buses carry the fixed 2^44 marker instead of
  // the multiplier result (SIMD modes forbid the multiplier).
  wire [44:0] U_alu = SIMD_ONE48 ? U_data : (45'd1 << 44);
  wire [44:0] V_alu = SIMD_ONE48 ? V_data : (45'd1 << 44);

  // Multiplier-sign carry (CARRYINSEL=110 source): sign of the product,
  // optionally registered with MREG via the internal carry register.
  wire mult_sign = ~(a_mult[26] ^ b_mult[17]);
  reg q_mult_carry = 1'b0;

  always @(posedge CLK_in)
    if (RSTALLCARRYIN_pre)
      q_mult_carry <= 1'b0;
    else if (CEM_in)
      q_mult_carry <= mult_sign;

  wire mult_carry_data = (MREG == 1) ? q_mult_carry : mult_sign;
  // ================================================================
  // 6. W/X/Y/Z input muxes (UG579 Tables 2-3..2-6; delta 1)
  // ================================================================
  // P feedback is the REGISTERED P bus in every mode (P_FDBK =
  // ALU_OUT_reg), independent of PREG.
  wire [47:0] P_fdbk = ALU_OUT_reg;
  wire P_fdbk_47 = ALU_OUT_reg[47];

  // MAC-extend (OPMODE[6:4]=100) folds MULTSIGNIN into X bit 1.
  wire [47:0] x_mac_cascd =
      (OPMODE_mux[6:4] == 3'b100) ? {46'd0, MULTSIGNIN, 1'b0}
                                  : 48'd0;

  reg [47:0] w_mux = 48'd0;
  reg [47:0] x_mux = 48'd0;
  reg [47:0] y_mux = 48'd0;
  reg [47:0] z_mux = 48'd0;

  always @* begin
    case (OPMODE_mux[8:7])
      2'd0:    w_mux = 48'd0;
      2'd1:    w_mux = P_fdbk;
      2'd2:    w_mux = RND;
      default: w_mux = C_DATA;    // 2'd3
    endcase
  end

  always @* begin
    case (OPMODE_mux[1:0])
      2'd0:    x_mux = x_mac_cascd;
      2'd1:    x_mux = {{3{U_alu[44]}}, U_alu};
      2'd2:    x_mux = P_fdbk;
      default: x_mux = {A_ALU, B_ALU};    // 2'd3: MAC operands
    endcase
  end

  always @* begin
    case (OPMODE_mux[3:2])
      2'd0:    y_mux = 48'd0;
      2'd1:    y_mux = {3'd0, V_alu};
      2'd2:    y_mux = 48'hFFFFFFFFFFFF;
      default: y_mux = C_DATA;    // 2'd3
    endcase
  end

  // Z mux: the two 17-bit right-shift modes place PCIN/P[47:17] at the
  // bottom with sign fill above (the 9/8 split is the reference's
  // bit-exact encoding of "arithmetic shift right by 17").
  always @* begin
    case (OPMODE_mux[6:4])
      3'd0:            z_mux = 48'd0;
      3'd1:            z_mux = PCIN;
      3'd2, 3'd4:      z_mux = P_fdbk;
      3'd3:            z_mux = C_DATA;
      3'd5:            z_mux = {{9{PCIN[47]}}, {8{PCIN[47]}},
                                 PCIN[47:17]};
      default:         z_mux = {{9{P_fdbk_47}}, {8{P_fdbk[47]}},
                                 P_fdbk[47:17]};  // 3'd6, 3'd7
    endcase
  end

  // ================================================================
  // 7. CARRYINSEL 8-input mux + carry-in gating (Table 2-8; delta 12)
  // ================================================================
  // CCOUT source is the REGISTERED pair only (ALUMODE10_reg/COUT_reg).
  wire CCOUT_reg = ALUMODE10_reg ^ COUT_reg[3];

  reg cin_b;
  always @* begin
    case (CARRYINSEL_mux)
      3'd0: cin_b = ~CARRYIN_mux;
      3'd1: cin_b = PCIN[47];
      3'd2: cin_b = ~CARRYCASCIN;
      3'd3: cin_b = ~PCIN[47];
      3'd4: cin_b = ~CCOUT_reg;
      3'd5: cin_b = P_fdbk_47;
      3'd6: cin_b = ~mult_carry_data;
      default: cin_b = ~P_fdbk_47;    // 3'd7
    endcase
  end

  // Logic operations (ALUMODE[3:2] != 00) force the carry-in low.
  wire logic_mode = ALUMODE_DATA[3] || ALUMODE_DATA[2];
  wire cin = logic_mode ? 1'b0 : ~cin_b;

  // ================================================================
  // 8. ALU: carry-save first stage + final adder (Tables 2-7/2-10;
  //    delta 13 — incl. 4-input logic and SIMD carry gating)
  // ================================================================
  // SUBTRACT (ALUMODE[0]) inverts Z; the two-stage full-adder tree
  // accumulates W + X + Y + Z(inv) + cin.
  wire [47:0] z_optinv = {48{ALUMODE_DATA[0]}} ^ z_mux;
  wire [47:0] sum_cs = z_optinv ^ x_mux ^ y_mux;
  wire [47:0] carry_cs = (x_mux & y_mux) | (z_optinv & y_mux) |
                         (x_mux & z_optinv);

  // ALUMODE[2]: force the carry path off; ALUMODE[3]: swap sum/carry —
  // together they select the 4-input AND/OR/NAND/NOR logic forms.
  wire [47:0] co_m = ALUMODE_DATA[2] ? 48'd0 : carry_cs;
  wire [47:0] s_m = ALUMODE_DATA[3] ? carry_cs : sum_cs;

  // SIMD carry-boundary gating: bit 35/11 dies in FOUR12, bit 23
  // survives only in ONE48 (the 48/24/12-bit slice boundaries).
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

  // ADDSUB column pin equivalent: subtraction corrects the carry-out
  // polarity of every 12-bit slice.
  wire alumode_sub = ALUMODE_DATA[0] & ALUMODE_DATA[1];

  // Final adder: 4 x 12-bit slices with per-SIMD carry injection.
  wire [48:0] adder_a = {co_w, cin};
  wire [12:0] sum0 = adder_a[11:0] + sum_w[11:0];
  wire cout0 = alumode_sub ^ (adder_a[12] ^ sum0[12] ^ co_m[11]);
  wire intc1 = !SIMD_FOUR12 && sum0[12];
  wire lsb1 = !SIMD_FOUR12 && adder_a[12];
  wire [12:0] sum1 = {adder_a[23:13], lsb1} + sum_w[23:12] +
                     {12'd0, intc1};
  wire cout1 = alumode_sub ^ (adder_a[24] ^ sum1[12] ^ co_m[23]);
  wire intc2 = SIMD_ONE48 && sum1[12];
  wire lsb2 = SIMD_ONE48 && adder_a[24];
  wire [12:0] sum2 = {adder_a[35:25], lsb2} + sum_w[35:24] +
                     {12'd0, intc2};
  wire cout2 = alumode_sub ^ (adder_a[36] ^ sum2[12] ^ co_m[35]);
  wire intc3 = !SIMD_FOUR12 && sum2[12];
  wire lsb3 = !SIMD_FOUR12 && adder_a[36];
  wire [13:0] sum3 = {adder_a[48:37], lsb3} +
                     {co_simd[47], sum_w[47:36]} + {12'd0, intc3};
  wire cout3 = alumode_sub ^ sum3[12];
  wire multsign_alu = sum3[13];

  // CARRYOUT masking (the reference's only structural X sources):
  // multiply / 4-input-logic modes X-out CARRYOUT[2:0]; each remaining
  // bit survives only its SIMD slice.
  wire mult_or_logic = (OPMODE_mux[3:0] == 4'b0101) ||
                       (ALUMODE_DATA[3:2] != 2'b00);
  wire cout0_m = mult_or_logic ? 1'bx : cout0;
  wire cout1_m = mult_or_logic ? 1'bx : cout1;
  wire cout2_m = mult_or_logic ? 1'bx : cout2;
  wire [3:0] COUT_comb = {
    cout3,
    SIMD_FOUR12 ? cout2_m : 1'bx,
    SIMD_ONE48 ? 1'bx : cout1_m,
    SIMD_FOUR12 ? cout0_m : 1'bx
  };

  // ALUMODE[1] (two's-complement output / ADDSUB) XORs the result.
  wire [47:0] ALU_OUT_comb = {48{ALUMODE_DATA[1]}} ^
                             {sum3[11:0], sum2[11:0], sum1[11:0],
                              sum0[11:0]};
  // ================================================================
  // 9. Wide XOR tree (USE_WIDEXOR x XORSIMD; delta 5)
  // ================================================================
  // Eight 6-bit XOR groups over the FIRST-STAGE sum (not the final
  // adder output), gated by USE_WIDEXOR.  UG579 v1.10 changed the
  // XOR24_48_96 input-bit mapping; the combination below is pinned to
  // the v1.11 tables / the 2020.1 reference (drift canary — a newer
  // unisim re-diff must treat XOROUT as the first suspect).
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
  // [6]=XOR24d, [7]=XOR12h — the documented mapping-change location;
  // golden-diff-pinned against the 2020.1 reference (drift canary).
  wire [7:0] XOROUT_comb = XOR_MODE12
      ? {x12_7, x12_6, x12_5, x12_4, x12_3, x12_2, x12_1, x12_0}
      : {x12_7, x24_3, x48_1, x24_2, x96_0, x24_1, x48_0, x24_0};

  // ================================================================
  // 10. Pattern detector + mask/rounding + autoreset (deltas 6/7)
  // ================================================================
  wire [47:0] pattern_sel = PATSEL_C ? C_DATA : PATTERN;
  wire [47:0] pat_diff = pattern_sel ^ ALU_OUT_comb;

  // Mask selection: NO_PATDET forces an all-bits-compared mask; the
  // rounding modes derive C-bar shifted left by 1/2 (convergent
  // rounding); SEL_MASK=C uses the (registered) C bus.
  wire [47:0] mask_sel = !PATDET_ON ? 48'hFFFFFFFFFFFF :
                         MASK_SEL_C ? C_DATA :
                         MASK_RM1 ? {~C_DATA[46:0], 1'b0} :
                         MASK_RM2 ? {~C_DATA[45:0], 2'b0} :
                         MASK;

  wire pat_match = ~|(pat_diff & ~mask_sel);   // all compared bits equal
  wire pat_bmatch = &((pat_diff | mask_sel));  // complement match

  // Detect pipeline: two-deep register chain (the second stage feeds
  // OVERFLOW/UNDERFLOW — "matched last cycle" semantics); bypassed by
  // PREG=0.  The reference gates these outputs through a constant-valid
  // flag (opmode_valid_flag_dou = 1, marked TODO in the 2020.1 file),
  // so no X ever appears here — reproduced.
  reg pdet_o_r1 = 1'b0;
  reg pdet_o_r2 = 1'b0;
  reg pdetb_o_r1 = 1'b0;
  reg pdetb_o_r2 = 1'b0;

  wire ar_pri = !AR_CEP || CEP_in;   // RESET priority: always armed
  wire auto_reset =
      AR_MATCH ? (ar_pri && pdet_o_mux) :
      AR_NOT_MATCH ? (ar_pri && ovf_data && !pdet_o_mux) : 1'b0;

  always @(posedge CLK_in)
    if (RSTP_pre || auto_reset) begin
      pdet_o_r1 <= 1'b0;
      pdet_o_r2 <= 1'b0;
      pdetb_o_r1 <= 1'b0;
      pdetb_o_r2 <= 1'b0;
    end else if (CEP_in && PREG == 1) begin
      pdet_o_r2 <= pdet_o_r1;
      pdetb_o_r2 <= pdetb_o_r1;
      pdet_o_r1 <= pat_match;
      pdetb_o_r1 <= pat_bmatch;
    end

  wire pdet_o_mux = (PREG == 1) ? pdet_o_r1 : pat_match;
  wire pdetb_o_mux = (PREG == 1) ? pdetb_o_r1 : pat_bmatch;
  wire ovf_data = (PREG == 1) ? pdet_o_r2 : pat_match;
  wire unf_data = (PREG == 1) ? pdetb_o_r2 : pat_bmatch;

  // ================================================================
  // 11. P-register group + outputs (UG579 Fig 2-2; delta 10/11)
  // ================================================================
  reg [3:0] COUT_reg = 4'd0;
  reg ALUMODE10_reg = 1'b0;
  reg multsign_reg = 1'b0;
  reg [47:0] ALU_OUT_reg = 48'd0;
  reg [7:0] XOROUT_reg = 8'd0;

  always @(posedge CLK_in)
    if (RSTP_pre || auto_reset) begin
      COUT_reg <= 4'd0;
      ALUMODE10_reg <= 1'b0;
      multsign_reg <= 1'b0;
      ALU_OUT_reg <= 48'd0;
      XOROUT_reg <= 8'd0;
    end else if (CEP_in && PREG == 1) begin
      COUT_reg <= COUT_comb;
      ALUMODE10_reg <= alumode_sub;
      multsign_reg <= multsign_alu;
      ALU_OUT_reg <= ALU_OUT_comb;
      XOROUT_reg <= XOROUT_comb;
    end

  wire [47:0] P_sel = (PREG == 1) ? ALU_OUT_reg : ALU_OUT_comb;

  assign P = P_sel;
  assign PCOUT = P_sel;   // PCOUT is the P bus (P_FDBK source)
  assign XOROUT = (PREG == 1) ? XOROUT_reg : XOROUT_comb;
  assign CARRYOUT = (PREG == 1) ? COUT_reg : COUT_comb;
  assign MULTSIGNOUT = (PREG == 1) ? multsign_reg : multsign_alu;
  // CARRYCASCOUT: registered pair when PREG, else combinational pair.
  assign CARRYCASCOUT = (PREG == 1) ? CCOUT_reg
                                    : (alumode_sub ^ COUT_comb[3]);
  assign PATTERNDETECT = pdet_o_mux;
  assign PATTERNBDETECT = pdetb_o_mux;
  // Overflow/underflow only defined in PATDET mode (reference X's them
  // otherwise — one of the two documented X sources).
  assign OVERFLOW = PATDET_ON ? (!pdet_o_mux && !pdetb_o_mux &&
                                 ovf_data) : 1'bx;
  assign UNDERFLOW = PATDET_ON ? (!pdet_o_mux && !pdetb_o_mux &&
                                  unf_data) : 1'bx;

endmodule

`default_nettype wire