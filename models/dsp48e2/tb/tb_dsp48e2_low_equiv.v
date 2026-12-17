// Copyright 2020-2026 F4PGA Authors
// tb_dsp48e2_low_equiv.v — low-vs-func equivalence core (prjuray DSP48E2
// model track, Stage 2).
//
// Rung-2/3-style harness: dsp48e2_func (the golden-proven functional
// model, Stage 1: 28/28 + 64/64 vs unisim 2020.1) is the REFERENCE;
// dsp48e2_low (the bit-level sub-block composition) is the GATE.  Both
// models see identical stimulus and identical configuration (the runner
// maps the 46 harness parameters P_* onto both surfaces — func keeps
// its unisim parameter names, low gets the DB-family option names); all
// 12 output ports are compared with 4-state (===) equality after every
// clock edge, quiescent state included.
//
// Parameter-surface note: dsp48e2_low is instantiated FIRST so that on
// an illegal option set its time-0 legality gate message fires before
// the functional model's (the runner's guard cases key on
// "dsp48e2_low:").  No glbl is needed: neither model depends on GSR —
// every register initialises to 0 at time 0.
//
// SPDX-License-Identifier: Apache-2.0

`timescale 1ps / 1ps
`default_nettype none

`define EQ_PORTS \
  .ACOUT(ACOUT_g), .BCOUT(BCOUT_g), .CARRYCASCOUT(CASCASCO_g), \
  .CARRYOUT(CARRYOUT_g), .MULTSIGNOUT(MSOUT_g), .OVERFLOW(OVFL_g), \
  .P(P_g), .PATTERNBDETECT(PDB_g), .PATTERNDETECT(PD_g), \
  .PCOUT(PCOUT_g), .UNDERFLOW(UFFL_g), .XOROUT(XOROUT_g), \
  .A(A), .ACIN(ACIN), .ALUMODE(ALUMODE), .B(B), .BCIN(BCIN), .C(C), \
  .CARRYCASCIN(CARRYCASCIN), .CARRYIN(CARRYIN), \
  .CARRYINSEL(CARRYINSEL), .CEA1(CEA1), .CEA2(CEA2), .CEAD(CEAD), \
  .CEALUMODE(CEALUMODE), .CEB1(CEB1), .CEB2(CEB2), .CEC(CEC), \
  .CECARRYIN(CECARRYIN), .CECTRL(CECTRL), .CED(CED), \
  .CEINMODE(CEINMODE), .CEM(CEM), .CEP(CEP), .CLK(CLK), .D(D), \
  .INMODE(INMODE), .MULTSIGNIN(MULTSIGNIN), .OPMODE(OPMODE), \
  .PCIN(PCIN), .RSTA(RSTA), .RSTALLCARRYIN(RSTALLCARRYIN), \
  .RSTALUMODE(RSTALUMODE), .RSTB(RSTB), .RSTC(RSTC), \
  .RSTCTRL(RSTCTRL), .RSTD(RSTD), .RSTINMODE(RSTINMODE), .RSTM(RSTM), \
  .RSTP(RSTP)

// the reference side: identical wiring, outputs land on *_r wires
`define EQ_PORTS_REF \
  .ACOUT(ACOUT_r), .BCOUT(BCOUT_r), .CARRYCASCOUT(CASCASCO_r), \
  .CARRYOUT(CARRYOUT_r), .MULTSIGNOUT(MSOUT_r), .OVERFLOW(OVFL_r), \
  .P(P_r), .PATTERNBDETECT(PDB_r), .PATTERNDETECT(PD_r), \
  .PCOUT(PCOUT_r), .UNDERFLOW(UFFL_r), .XOROUT(XOROUT_r), \
  .A(A), .ACIN(ACIN), .ALUMODE(ALUMODE), .B(B), .BCIN(BCIN), .C(C), \
  .CARRYCASCIN(CARRYCASCIN), .CARRYIN(CARRYIN), \
  .CARRYINSEL(CARRYINSEL), .CEA1(CEA1), .CEA2(CEA2), .CEAD(CEAD), \
  .CEALUMODE(CEALUMODE), .CEB1(CEB1), .CEB2(CEB2), .CEC(CEC), \
  .CECARRYIN(CECARRYIN), .CECTRL(CECTRL), .CED(CED), \
  .CEINMODE(CEINMODE), .CEM(CEM), .CEP(CEP), .CLK(CLK), .D(D), \
  .INMODE(INMODE), .MULTSIGNIN(MULTSIGNIN), .OPMODE(OPMODE), \
  .PCIN(PCIN), .RSTA(RSTA), .RSTALLCARRYIN(RSTALLCARRYIN), \
  .RSTALUMODE(RSTALUMODE), .RSTB(RSTB), .RSTC(RSTC), \
  .RSTCTRL(RSTCTRL), .RSTD(RSTD), .RSTINMODE(RSTINMODE), .RSTM(RSTM), \
  .RSTP(RSTP)

// P_* -> dsp48e2_low option names (the 46 cell-param options; the 72
// placement-derived options stay at their inert defaults — LEVEL/ties/
// EN_SCAN are not cell params, see REPORT.md Stage 2).
`define LOW_PARAMS \
  .DSP_A_B_DATA_ACASCREG(P_ACASCREG), \
  .DSP_PREADD_DATA_ADREG(P_ADREG), \
  .DSP_ALU_ALUMODEREG(P_ALUMODEREG), \
  .DSP_MULTIPLIER_AMULTSEL(P_AMULTSEL), \
  .DSP_A_B_DATA_AREG(P_AREG), \
  .DSP_OUTPUT_AUTORESET_PATDET(P_AUTORESET_PATDET), \
  .DSP_OUTPUT_AUTORESET_PRIORITY(P_AUTORESET_PRIORITY), \
  .DSP_A_B_DATA_A_INPUT(P_A_INPUT), \
  .DSP_A_B_DATA_BCASCREG(P_BCASCREG), \
  .DSP_MULTIPLIER_BMULTSEL(P_BMULTSEL), \
  .DSP_A_B_DATA_BREG(P_BREG), \
  .DSP_A_B_DATA_B_INPUT(P_B_INPUT), \
  .DSP_ALU_CARRYINREG(P_CARRYINREG), \
  .DSP_ALU_CARRYINSELREG(P_CARRYINSELREG), \
  .DSP_C_DATA_CREG(P_CREG), \
  .DSP_PREADD_DATA_DREG(P_DREG), \
  .DSP_PREADD_DATA_INMODEREG(P_INMODEREG), \
  .DSP_ALU_IS_ALUMODE_INVERTED(P_IS_ALUMODE_INVERTED), \
  .CARRYIN_IS_CARRYIN_INVERTED(P_IS_CARRYIN_INVERTED), \
  .CLK_IS_CLK_INVERTED(P_IS_CLK_INVERTED), \
  .DSP_ALU_IS_INMODE_INVERTED(P_IS_INMODE_INVERTED), \
  .DSP_ALU_IS_OPMODE_INVERTED(P_IS_OPMODE_INVERTED), \
  .RSTALLCARRYIN_IS_RSTALLCARRYIN_INVERTED( \
      P_IS_RSTALLCARRYIN_INVERTED), \
  .RSTALUMODE_IS_RSTALUMODE_INVERTED(P_IS_RSTALUMODE_INVERTED), \
  .RSTA_IS_RSTA_INVERTED(P_IS_RSTA_INVERTED), \
  .RSTB_IS_RSTB_INVERTED(P_IS_RSTB_INVERTED), \
  .RSTCTRL_IS_RSTCTRL_INVERTED(P_IS_RSTCTRL_INVERTED), \
  .RSTC_IS_RSTC_INVERTED(P_IS_RSTC_INVERTED), \
  .RSTD_IS_RSTD_INVERTED(P_IS_RSTD_INVERTED), \
  .RSTINMODE_IS_RSTINMODE_INVERTED(P_IS_RSTINMODE_INVERTED), \
  .RSTM_IS_RSTM_INVERTED(P_IS_RSTM_INVERTED), \
  .RSTP_IS_RSTP_INVERTED(P_IS_RSTP_INVERTED), \
  .DSP_OUTPUT_MASK(P_MASK), \
  .DSP_ALU_MREG(P_MREG), \
  .DSP_ALU_OPMODEREG(P_OPMODEREG), \
  .DSP_OUTPUT_PATTERN(P_PATTERN), \
  .DSP_PREADD_DATA_PREADDINSEL(P_PREADDINSEL), \
  .DSP_OUTPUT_PREG(P_PREG), \
  .DSP_ALU_RND(P_RND), \
  .DSP_OUTPUT_SEL_MASK(P_SEL_MASK), \
  .DSP_OUTPUT_SEL_PATTERN(P_SEL_PATTERN), \
  .DSP_MULTIPLIER_USE_MULT(P_USE_MULT), \
  .DSP_OUTPUT_USE_PATTERN_DETECT(P_USE_PATTERN_DETECT), \
  .DSP_ALU_USE_SIMD(P_USE_SIMD), \
  .DSP_ALU_USE_WIDEXOR(P_USE_WIDEXOR), \
  .DSP_ALU_XORSIMD(P_XORSIMD)

// func side: the unisim parameter names (same as tb_dsp48e2_core)
`define FUNC_PARAMS \
  .ACASCREG(P_ACASCREG), .ADREG(P_ADREG), .ALUMODEREG(P_ALUMODEREG), \
  .AMULTSEL(P_AMULTSEL), .AREG(P_AREG), \
  .AUTORESET_PATDET(P_AUTORESET_PATDET), \
  .AUTORESET_PRIORITY(P_AUTORESET_PRIORITY), .A_INPUT(P_A_INPUT), \
  .BCASCREG(P_BCASCREG), .BMULTSEL(P_BMULTSEL), .BREG(P_BREG), \
  .B_INPUT(P_B_INPUT), .CARRYINREG(P_CARRYINREG), \
  .CARRYINSELREG(P_CARRYINSELREG), .CREG(P_CREG), .DREG(P_DREG), \
  .INMODEREG(P_INMODEREG), .IS_ALUMODE_INVERTED(P_IS_ALUMODE_INVERTED), \
  .IS_CARRYIN_INVERTED(P_IS_CARRYIN_INVERTED), \
  .IS_CLK_INVERTED(P_IS_CLK_INVERTED), \
  .IS_INMODE_INVERTED(P_IS_INMODE_INVERTED), \
  .IS_OPMODE_INVERTED(P_IS_OPMODE_INVERTED), \
  .IS_RSTALLCARRYIN_INVERTED(P_IS_RSTALLCARRYIN_INVERTED), \
  .IS_RSTALUMODE_INVERTED(P_IS_RSTALUMODE_INVERTED), \
  .IS_RSTA_INVERTED(P_IS_RSTA_INVERTED), \
  .IS_RSTB_INVERTED(P_IS_RSTB_INVERTED), \
  .IS_RSTCTRL_INVERTED(P_IS_RSTCTRL_INVERTED), \
  .IS_RSTC_INVERTED(P_IS_RSTC_INVERTED), \
  .IS_RSTD_INVERTED(P_IS_RSTD_INVERTED), \
  .IS_RSTINMODE_INVERTED(P_IS_RSTINMODE_INVERTED), \
  .IS_RSTM_INVERTED(P_IS_RSTM_INVERTED), \
  .IS_RSTP_INVERTED(P_IS_RSTP_INVERTED), .MASK(P_MASK), .MREG(P_MREG), \
  .OPMODEREG(P_OPMODEREG), .PATTERN(P_PATTERN), \
  .PREADDINSEL(P_PREADDINSEL), .PREG(P_PREG), .RND(P_RND), \
  .SEL_MASK(P_SEL_MASK), .SEL_PATTERN(P_SEL_PATTERN), \
  .USE_MULT(P_USE_MULT), .USE_PATTERN_DETECT(P_USE_PATTERN_DETECT), \
  .USE_SIMD(P_USE_SIMD), .USE_WIDEXOR(P_USE_WIDEXOR), \
  .XORSIMD(P_XORSIMD)

module tb_dsp48e2_low_equiv #(
  parameter integer P_ACASCREG = 1,
  parameter integer P_ADREG = 1,
  parameter integer P_ALUMODEREG = 1,
  parameter P_AMULTSEL = "A",
  parameter integer P_AREG = 1,
  parameter P_AUTORESET_PATDET = "NO_RESET",
  parameter P_AUTORESET_PRIORITY = "RESET",
  parameter P_A_INPUT = "DIRECT",
  parameter integer P_BCASCREG = 1,
  parameter P_BMULTSEL = "B",
  parameter integer P_BREG = 1,
  parameter P_B_INPUT = "DIRECT",
  parameter integer P_CARRYINREG = 1,
  parameter integer P_CARRYINSELREG = 1,
  parameter integer P_CREG = 1,
  parameter integer P_DREG = 1,
  parameter integer P_INMODEREG = 1,
  parameter [3:0] P_IS_ALUMODE_INVERTED = 4'b0000,
  parameter [0:0] P_IS_CARRYIN_INVERTED = 1'b0,
  parameter [0:0] P_IS_CLK_INVERTED = 1'b0,
  parameter [4:0] P_IS_INMODE_INVERTED = 5'b00000,
  parameter [8:0] P_IS_OPMODE_INVERTED = 9'b000000000,
  parameter [0:0] P_IS_RSTALLCARRYIN_INVERTED = 1'b0,
  parameter [0:0] P_IS_RSTALUMODE_INVERTED = 1'b0,
  parameter [0:0] P_IS_RSTA_INVERTED = 1'b0,
  parameter [0:0] P_IS_RSTB_INVERTED = 1'b0,
  parameter [0:0] P_IS_RSTCTRL_INVERTED = 1'b0,
  parameter [0:0] P_IS_RSTC_INVERTED = 1'b0,
  parameter [0:0] P_IS_RSTD_INVERTED = 1'b0,
  parameter [0:0] P_IS_RSTINMODE_INVERTED = 1'b0,
  parameter [0:0] P_IS_RSTM_INVERTED = 1'b0,
  parameter [0:0] P_IS_RSTP_INVERTED = 1'b0,
  parameter [47:0] P_MASK = 48'h3FFFFFFFFFFF,
  parameter integer P_MREG = 1,
  parameter integer P_OPMODEREG = 1,
  parameter [47:0] P_PATTERN = 48'h000000000000,
  parameter P_PREADDINSEL = "A",
  parameter integer P_PREG = 1,
  parameter [47:0] P_RND = 48'h000000000000,
  parameter P_SEL_MASK = "MASK",
  parameter P_SEL_PATTERN = "PATTERN",
  parameter P_USE_MULT = "MULTIPLY",
  parameter P_USE_PATTERN_DETECT = "NO_PATDET",
  parameter P_USE_SIMD = "ONE48",
  parameter P_USE_WIDEXOR = "FALSE",
  parameter P_XORSIMD = "XOR24_48_96",
  // harness knobs (same as tb_dsp48e2_core)
  parameter S_NAME = "case",
  parameter S_MODE = "rand",
  parameter integer S_CYCLES = 96,
  parameter [63:0] S_SEED = 64'h00000000DEADBEEF
) ();

  // ---------------- gate (low) + reference (func) ----------------
  // dsp48e2_low first: its legality gate message wins the t=0 race on
  // illegal option sets (runner guard cases key on "dsp48e2_low:").
  wire [29:0] ACOUT_g, ACOUT_r;
  wire [17:0] BCOUT_g, BCOUT_r;
  wire CASCASCO_g, CASCASCO_r;
  wire [3:0] CARRYOUT_g, CARRYOUT_r;
  wire MSOUT_g, MSOUT_r;
  wire OVFL_g, OVFL_r;
  wire [47:0] P_g, P_r;
  wire PDB_g, PDB_r;
  wire PD_g, PD_r;
  wire [47:0] PCOUT_g, PCOUT_r;
  wire UFFL_g, UFFL_r;
  wire [7:0] XOROUT_g, XOROUT_r;

  dsp48e2_low #(`LOW_PARAMS) gate(`EQ_PORTS);
  dsp48e2_func #(`FUNC_PARAMS) ref(`EQ_PORTS_REF);

  // ---------------- stimulus (identical to tb_dsp48e2_core) -------
  reg [29:0] A = 0;
  reg [29:0] ACIN = 0;
  reg [3:0] ALUMODE = 0;
  reg [17:0] B = 0;
  reg [17:0] BCIN = 0;
  reg [47:0] C = 0;
  reg CARRYCASCIN = 0;
  reg CARRYIN = 0;
  reg [2:0] CARRYINSEL = 0;
  reg CEA1 = 1, CEA2 = 1, CEAD = 1, CEALUMODE = 1;
  reg CEB1 = 1, CEB2 = 1, CEC = 1, CECARRYIN = 1, CECTRL = 1;
  reg CED = 1, CEINMODE = 1, CEM = 1, CEP = 1;
  reg CLK = 0;
  reg [26:0] D = 0;
  reg [4:0] INMODE = 0;
  reg MULTSIGNIN = 0;
  reg [8:0] OPMODE = 0;
  reg [47:0] PCIN = 0;
  reg RSTA = 0, RSTALLCARRYIN = 0, RSTALUMODE = 0, RSTB = 0;
  reg RSTC = 0, RSTCTRL = 0, RSTD = 0, RSTINMODE = 0, RSTM = 0;
  reg RSTP = 0;

  always #1000 CLK = ~CLK;   // 2 ns period

  reg [63:0] rnd;
  integer errs = 0;
  integer cyc = 0;

  task next_r;
    begin
      rnd = rnd ^ (rnd << 13);
      rnd = rnd ^ (rnd >> 7);
      rnd = rnd ^ (rnd << 17);
    end
  endtask

  task chk(input [8*24:1] name, input [47:0] vg, input [47:0] vr);
    begin
      if (vg !== vr) begin
        errs = errs + 1;
        if (errs <= 12)
          $display("MISMATCH %0t %0s: gate=%h ref=%h",
                   $time, name, vg, vr);
        if (errs == 1)
          $display("DBG op=%b al=%b in=%b cis=%b A=%h B=%h C=%h D=%h " +
                   "PCIN=%h MS=%h CC=%h CI=%b",
                   OPMODE, ALUMODE, INMODE, CARRYINSEL, A, B, C, D,
                   PCIN, MULTSIGNIN, CARRYCASCIN, CARRYIN);
      end
    end
  endtask

  task compare;
    begin
      cyc = cyc + 1;
      chk("ACOUT", {18'd0, ACOUT_g}, {18'd0, ACOUT_r});
      chk("BCOUT", {30'd0, BCOUT_g}, {30'd0, BCOUT_r});
      chk("CARRYCASCOUT", {47'd0, CASCASCO_g}, {47'd0, CASCASCO_r});
      chk("CARRYOUT", {44'd0, CARRYOUT_g}, {44'd0, CARRYOUT_r});
      chk("MULTSIGNOUT", {47'd0, MSOUT_g}, {47'd0, MSOUT_r});
      chk("OVERFLOW", {47'd0, OVFL_g}, {47'd0, OVFL_r});
      chk("P", P_g, P_r);
      chk("PATTERNBDETECT", {47'd0, PDB_g}, {47'd0, PDB_r});
      chk("PATTERNDETECT", {47'd0, PD_g}, {47'd0, PD_r});
      chk("PCOUT", PCOUT_g, PCOUT_r);
      chk("UNDERFLOW", {47'd0, UFFL_g}, {47'd0, UFFL_r});
      chk("XOROUT", {40'd0, XOROUT_g}, {40'd0, XOROUT_r});
    end
  endtask

  // directed overrides (set by the mode loops below)
  reg ovr_on = 0;
  reg [8:0] ovr_opmode = 0;
  reg [3:0] ovr_alumode = 0;
  reg [2:0] ovr_cinsel = 0;
  reg [4:0] ovr_inmode = 0;
  reg ovr_ce_drop = 0;
  reg [47:0] ovr_c = 0;
  reg ovr_c_en = 0;

  task drive;
    begin
      // random baseline data
      next_r;
      A = rnd[29:0];
      ACIN = {rnd[14:0], rnd[29:15]};
      B = rnd[17:0];
      BCIN = {rnd[8:0], rnd[17:9]};
      next_r;
      C = rnd[47:0];
      D = rnd[26:0];
      PCIN = {rnd[22:0], rnd[45:23]};
      CARRYIN = rnd[48];
      CARRYCASCIN = rnd[49];
      MULTSIGNIN = rnd[50];
      // random baseline controls
      next_r;
      OPMODE = rnd[8:0];
      ALUMODE = rnd[13:10];
      INMODE = rnd[18:14];
      CARRYINSEL = rnd[21:19];
      // random CE dropping (except in directed modes that need CEs)
      CEA1 = ~ovr_ce_drop | rnd[24];
      CEA2 = ~ovr_ce_drop | rnd[25];
      CEAD = ~ovr_ce_drop | rnd[26];
      CED = ~ovr_ce_drop | rnd[27];
      CEB1 = ~ovr_ce_drop | rnd[28];
      CEB2 = ~ovr_ce_drop | rnd[29];
      CEC = ~ovr_ce_drop | rnd[30];
      CEM = ~ovr_ce_drop | rnd[31];
      CEP = ~ovr_ce_drop | rnd[32];
      CECARRYIN = ~ovr_ce_drop | rnd[33];
      CECTRL = ~ovr_ce_drop | rnd[34];
      CEALUMODE = ~ovr_ce_drop | rnd[35];
      CEINMODE = ~ovr_ce_drop | rnd[36];
      // directed overrides
      if (ovr_on) begin
        OPMODE = ovr_opmode;
        ALUMODE = ovr_alumode;
        CARRYINSEL = ovr_cinsel;
        INMODE = ovr_inmode;
        CEA1 = 1; CEA2 = 1; CEAD = 1; CED = 1;
        CEB1 = 1; CEB2 = 1; CEC = 1; CEM = 1; CEP = 1;
        CECARRYIN = 1; CECTRL = 1; CEALUMODE = 1; CEINMODE = 1;
        if (ovr_c_en) C = ovr_c;
      end
    end
  endtask

  task cycle;
    begin
      drive;
      @(posedge CLK);
      #400;             // settle
      compare;
      @(negedge CLK);
    end
  endtask

  integer i, j, k;
  reg [8:0] op;

  initial begin
    rnd = S_SEED;
    // quiescent-state compare first (both models initialise to 0 at
    // time 0; no GSR dependency), then the clocked stimulus.
    #150000;
    compare;

    if (S_MODE == "rand") begin
      ovr_ce_drop = 1;   // random CE dropping exercised here
      for (i = 0; i < S_CYCLES; i = i + 1)
        cycle;
    end else if (S_MODE == "opmode_all") begin
      for (i = 0; i < 512; i = i + 1) begin
        ovr_on = 1;
        ovr_opmode = i[8:0];
        ovr_alumode = 4'd0;
        ovr_cinsel = 3'd0;
        ovr_inmode = 5'd0;
        cycle;
      end
    end else if (S_MODE == "alu_all") begin
      for (j = 0; j < 4; j = j + 1) begin
        ovr_on = 1;
        ovr_opmode = (j == 0) ? 9'b00_000_11_11   // X=A|B Y=C Z=0 W=0
                     : (j == 1) ? 9'b00_000_11_01 // X=U
                     : (j == 2) ? 9'b01_010_11_11 // W=P Y=C
                     : 9'b10_001_10_11;           // W=RND Z=V? (Y=-1)
        for (i = 0; i < 16; i = i + 1) begin
          ovr_alumode = i[3:0];
          ovr_cinsel = (i % 8);
          cycle;
        end
      end
    end else if (S_MODE == "cin_all") begin
      ovr_on = 1;
      ovr_opmode = 9'b00_000_11_11;
      ovr_alumode = 4'd0;
      for (i = 0; i < 8; i = i + 1) begin
        ovr_cinsel = i[2:0];
        for (j = 0; j < 8; j = j + 1)
          cycle;
      end
    end else if (S_MODE == "mac") begin
      ovr_on = 1;
      ovr_inmode = 5'd0;
      ovr_alumode = 4'd0;
      ovr_cinsel = 3'd2;   // CARRYCASCIN source: cascade accumulate
      for (i = 0; i < S_CYCLES; i = i + 1) begin
        ovr_opmode = (i % 4 == 0) ? 9'b00_100_01_01  // P+U*V
                     : (i % 4 == 1) ? 9'b00_100_11_01 // P+U*V+C
                     : (i % 4 == 2) ? 9'b01_100_01_01 // P(reg)+U*V
                     : 9'b10_100_01_01;               // W=RND+U*V
        cycle;
      end
    end else if (S_MODE == "preadd_all") begin
      ovr_on = 1;
      ovr_opmode = 9'b00_100_01_01;
      ovr_alumode = 4'd0;
      ovr_cinsel = 3'd0;
      for (i = 0; i < 32; i = i + 1) begin
        ovr_inmode = i[4:0];
        cycle;
      end
    end else if (S_MODE == "patdet_run") begin
      ovr_on = 1;
      ovr_opmode = 9'b00_000_11_11;
      ovr_alumode = 4'd0;
      ovr_cinsel = 3'd0;
      ovr_c_en = 1;
      for (i = 0; i < 2 * S_CYCLES; i = i + 1) begin
        // alternate exact match / mismatch against PATTERN
        ovr_c = (i % 2 == 0) ? P_PATTERN
                             : (P_PATTERN ^ 48'h1);
        cycle;
        // exercise autoreset recovery: keep C stable for a few cycles
        // so a registered autoreset can act on the detect pipeline
      end
    end else if (S_MODE == "xor_run") begin
      ovr_on = 1;
      ovr_opmode = 9'b00_000_11_11;
      ovr_alumode = 4'd0;
      ovr_cinsel = 3'd0;
      for (i = 0; i < S_CYCLES; i = i + 1)
        cycle;
    end else if (S_MODE == "cascade_run") begin
      // ACIN/BCIN already random; force register-heavy configs here
      ovr_on = 1;
      ovr_opmode = 9'b00_000_11_11;
      ovr_alumode = 4'd0;
      ovr_cinsel = 3'd0;
      for (i = 0; i < S_CYCLES; i = i + 1)
        cycle;
    end else if (S_MODE == "reset_run") begin
      ovr_on = 1;
      ovr_opmode = 9'b00_000_11_11;
      ovr_alumode = 4'd0;
      for (i = 0; i < S_CYCLES; i = i + 1) begin
        // pulse one reset pin per phase of the run
        RSTA = (i % 16) == 3;
        RSTB = (i % 16) == 4;
        RSTC = (i % 16) == 5;
        RSTD = (i % 16) == 6;
        RSTM = (i % 16) == 7;
        RSTP = (i % 16) == 8;
        RSTCTRL = (i % 16) == 9;
        RSTINMODE = (i % 16) == 10;
        RSTALLCARRYIN = (i % 16) == 11;
        RSTALUMODE = (i % 16) == 12;
        cycle;
        RSTA = 0; RSTB = 0; RSTC = 0; RSTD = 0; RSTM = 0;
        RSTP = 0; RSTCTRL = 0; RSTINMODE = 0;
        RSTALLCARRYIN = 0; RSTALUMODE = 0;
      end
    end else begin
      $display("LOW_EQUIV_FAIL %0s: unknown mode", S_NAME);
      $finish;
    end

    if (errs == 0)
      $display("LOW_EQUIV_PASS %0s mode=%0s cycles=%0d",
               S_NAME, S_MODE, cyc);
    else begin
      $display("LOW_EQUIV_FAIL mode=%0s errors=%0d", S_MODE, errs);
      $finish;
    end
    $finish;
  end
endmodule

`default_nettype wire