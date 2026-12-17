// Copyright 2020-2026 F4PGA Authors
// carryinsel_mux.v — DSP48E2 low-level sub-block: 8-input carry-in
// select (UG579 Fig 2-9, Table 2-8; E2 delta 12).
//
// Config options: none consumed here directly — the CARRYINSEL pin ties
// (DSP_ALU_cinsel{0,1,2}_{VCC,GND}) and the CARRYIN pin conditioning
// (CARRYIN_IS_CARRYIN_INVERTED, CARRYIN_CARRYIN_LEVEL) are consumed by
// ctrl_registers (they sit at the pin, ahead of the CARRYINSEL/CARRYIN
// register stages); this block takes the post-register muxed buses.
//
// Logic operations (ALUMODE[3:2] != 00) force the carry-in low.
//
// SPDX-License-Identifier: Apache-2.0

`default_nettype none
`timescale 1ns / 1ps

module carryinsel_mux (
  input [2:0] CARRYINSEL_mux,
  input CARRYIN_mux,
  input [47:0] PCIN,
  input CARRYCASCIN,
  input ccout_reg,
  input p_fdbk_47,
  input mult_carry_data,
  input [3:0] ALUMODE_DATA,
  output cin
);

  reg cin_b;
  always @* begin
    case (CARRYINSEL_mux)
      3'd0: cin_b = ~CARRYIN_mux;
      3'd1: cin_b = PCIN[47];
      3'd2: cin_b = ~CARRYCASCIN;
      3'd3: cin_b = ~PCIN[47];
      3'd4: cin_b = ~ccout_reg;
      3'd5: cin_b = p_fdbk_47;
      3'd6: cin_b = ~mult_carry_data;
      default: cin_b = ~p_fdbk_47;    // 3'd7
    endcase
  end

  // Logic operations force the carry-in low.
  wire logic_mode = ALUMODE_DATA[3] || ALUMODE_DATA[2];
  assign cin = logic_mode ? 1'b0 : ~cin_b;

endmodule

`default_nettype wire