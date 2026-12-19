// Copyright 2020-2026 F4PGA Authors
// reset_tree.v — DSP48E2 low-level sub-block: clock / reset / clock-enable
// pin conditioning (UG579 Ch.3 pin table, Fig 2-5..2-8 EN/RST/CE pins).
//
// Config options (DB feature names, ARCHITECTURE.md §3.3):
//   CLK_IS_CLK_INVERTED                {0,1}      active (inverter-BEL)
//   RSTA_IS_RSTA_INVERTED .. RSTALUMODE_IS_*  {0,1}  active
//   RSTA_LEVEL .. RSTALUMODE_LEVEL     {0,1}      INERT (see below)
//
// IS_*_INVERTED are options consumed here — never `~` on a port: the
// site realises them as inverter-BEL site-pips (*.SP.D.O features).
// *_LEVEL features are observations of the pin polarity as placed
// (inverter-BEL or routed net); the configurable part is
// IS_*_INVERTED, consumed here at the pin, so LEVEL carries no
// second datapath effect (flagged for the rung-6 audit — REPORT.md
// Stage 2).
//
// Floating-pin ties follow the 2020.1 reference: data pins tie z->1
// elsewhere; every control/reset/CE pin here ties z->0.  CEINMODE is
// the one unconditioned clock-enable in the reference — passed through
// raw (bit-exact preservation).
//
// SPDX-License-Identifier: Apache-2.0

`default_nettype none
`timescale 1ns / 1ps

module reset_tree #(
  parameter CLK_IS_CLK_INVERTED = 1'b0,   // CLK domain {0,1}
  // reset pins: IS_*_INVERTED {0,1} active; *_LEVEL {0,1} inert
  parameter RSTA_IS_RSTA_INVERTED = 1'b0,
  parameter RSTB_IS_RSTB_INVERTED = 1'b0,
  parameter RSTC_IS_RSTC_INVERTED = 1'b0,
  parameter RSTD_IS_RSTD_INVERTED = 1'b0,
  parameter RSTM_IS_RSTM_INVERTED = 1'b0,
  parameter RSTP_IS_RSTP_INVERTED = 1'b0,
  parameter RSTCTRL_IS_RSTCTRL_INVERTED = 1'b0,
  parameter RSTINMODE_IS_RSTINMODE_INVERTED = 1'b0,
  parameter RSTALLCARRYIN_IS_RSTALLCARRYIN_INVERTED = 1'b0,
  parameter RSTALUMODE_IS_RSTALUMODE_INVERTED = 1'b0,
  parameter RSTA_LEVEL = 1'b0,       // inert (placement-derived)
  parameter RSTB_LEVEL = 1'b0,       // inert
  parameter RSTC_LEVEL = 1'b0,       // inert
  parameter RSTD_LEVEL = 1'b0,       // inert
  parameter RSTM_LEVEL = 1'b0,       // inert
  parameter RSTP_LEVEL = 1'b0,       // inert
  parameter RSTCTRL_LEVEL = 1'b0,    // inert
  parameter RSTINMODE_LEVEL = 1'b0,  // inert
  parameter RSTALLCARRYIN_LEVEL = 1'b0,  // inert
  parameter RSTALUMODE_LEVEL = 1'b0      // inert
) (
  input CLK,
  input RSTA,
  input RSTB,
  input RSTC,
  input RSTD,
  input RSTM,
  input RSTP,
  input RSTCTRL,
  input RSTINMODE,
  input RSTALLCARRYIN,
  input RSTALUMODE,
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
  output clk_in,
  output rst_a,
  output rst_b,
  output rst_c,
  output rst_d,
  output rst_m,
  output rst_p,
  output rst_ctrl,
  output rst_inmode,
  output rst_carryin,
  output rst_alumode,
  output ce_a1,
  output ce_a2,
  output ce_ad,
  output ce_alumode,
  output ce_b1,
  output ce_b2,
  output ce_c,
  output ce_carryin,
  output ce_ctrl,
  output ce_d,
  output ce_inmode,
  output ce_m,
  output ce_p
);

  // clock + resets: z-tie low, then the inverter-BEL option XOR
  assign clk_in = (CLK !== 1'bz) && (CLK ^ CLK_IS_CLK_INVERTED);

  assign rst_a = (RSTA !== 1'bz) &&
                 (RSTA ^ RSTA_IS_RSTA_INVERTED);
  assign rst_b = (RSTB !== 1'bz) &&
                 (RSTB ^ RSTB_IS_RSTB_INVERTED);
  assign rst_c = (RSTC !== 1'bz) &&
                 (RSTC ^ RSTC_IS_RSTC_INVERTED);
  assign rst_d = (RSTD !== 1'bz) &&
                 (RSTD ^ RSTD_IS_RSTD_INVERTED);
  assign rst_m = (RSTM !== 1'bz) &&
                 (RSTM ^ RSTM_IS_RSTM_INVERTED);
  assign rst_p = (RSTP !== 1'bz) &&
                 (RSTP ^ RSTP_IS_RSTP_INVERTED);
  assign rst_ctrl = (RSTCTRL !== 1'bz) &&
                    (RSTCTRL ^ RSTCTRL_IS_RSTCTRL_INVERTED);
  assign rst_inmode = (RSTINMODE !== 1'bz) &&
                      (RSTINMODE ^ RSTINMODE_IS_RSTINMODE_INVERTED);
  assign rst_carryin = (RSTALLCARRYIN !== 1'bz) &&
                       (RSTALLCARRYIN ^ RSTALLCARRYIN_IS_RSTALLCARRYIN_INVERTED);
  assign rst_alumode = (RSTALUMODE !== 1'bz) &&
                       (RSTALUMODE ^ RSTALUMODE_IS_RSTALUMODE_INVERTED);

  // clock enables: z-tie low (CEINMODE deliberately raw — reference)
  assign ce_a1 = (CEA1 !== 1'bz) && CEA1;
  assign ce_a2 = (CEA2 !== 1'bz) && CEA2;
  assign ce_ad = (CEAD !== 1'bz) && CEAD;
  assign ce_alumode = (CEALUMODE !== 1'bz) && CEALUMODE;
  assign ce_b1 = (CEB1 !== 1'bz) && CEB1;
  assign ce_b2 = (CEB2 !== 1'bz) && CEB2;
  assign ce_c = (CEC !== 1'bz) && CEC;
  assign ce_carryin = (CECARRYIN !== 1'bz) && CECARRYIN;
  assign ce_ctrl = (CECTRL !== 1'bz) && CECTRL;
  assign ce_d = (CED !== 1'bz) && CED;
  assign ce_inmode = CEINMODE;
  assign ce_m = (CEM !== 1'bz) && CEM;
  assign ce_p = (CEP !== 1'bz) && CEP;

endmodule

`default_nettype wire