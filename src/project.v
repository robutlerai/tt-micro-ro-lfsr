/*
 * Copyright (c) 2026 Robutler
 * SPDX-License-Identifier: Apache-2.0
 *
 * Test-structure micro tile:
 *   - an enable-gated ring oscillator (one NAND2 plus 30 inverters, 31 inverting stages), divided by 64 in a
 *     ripple divider, clocking an 8-bit edge counter that is read on uo_out after the oscillator is stopped;
 *   - a 16-bit LFSR pattern generator (x^16 + x^14 + x^13 + x^11 + 1, seed 0xACE1) and an 8-bit MISR
 *     (x^8 + x^6 + x^5 + x^4 + 1) that compacts both LFSR bytes every step, so a known number of steps gives a
 *     known signature.
 *
 * ui_in[1:0] select what uo_out shows, ui_in[2] selects the LFSR byte, ui_in[3] runs the oscillator,
 * ui_in[4] steps the LFSR and MISR once per clk. docs/info.md lists the expected values.
 * Sized for a micro tile (about 70 x 52 um): 38 flip-flops.
 */

`default_nettype none

module tt_um_robutler_ro_lfsr (
    input  wire [7:0] ui_in,   // Dedicated inputs
    output wire [7:0] uo_out,  // Dedicated outputs
    input  wire       clk,     // clock
    input  wire       rst_n    // reset_n - low to reset
);

  wire [1:0] mode  = ui_in[1:0];
  wire       hi    = ui_in[2];
  wire       ro_en = ui_in[3];
  wire       step  = ui_in[4];

  // ---------------------------------------------------------------- ring oscillator
  wire ro_clk;
  ring_osc #(.INVERTERS(30)) u_ro (
      .en (ro_en),
      .out(ro_clk)
  );

  // Ripple divide-by-64: only the first flop sees the full oscillator frequency.
  reg [5:0] div;
  always @(posedge ro_clk or negedge rst_n)
    if (!rst_n) div[0] <= 1'b0;
    else        div[0] <= ~div[0];
  genvar k;
  generate
    for (k = 1; k < 6; k = k + 1) begin : g_div
      always @(negedge div[k-1] or negedge rst_n)
        if (!rst_n) div[k] <= 1'b0;
        else        div[k] <= ~div[k];
    end
  endgenerate
  wire ro_div = div[5];

  // Counts rising edges of ro_div (oscillator frequency / 64) while the oscillator runs.
  // Read it after ro_en is low again: the counter is not synchronised to clk.
  reg [7:0] ro_cnt;
  always @(posedge ro_div or negedge rst_n)
    if (!rst_n) ro_cnt <= 8'd0;
    else        ro_cnt <= ro_cnt + 8'd1;

  // ---------------------------------------------------------------- LFSR and MISR
  reg [15:0] lfsr;
  reg [7:0]  misr;
  wire lfsr_fb = lfsr[15] ^ lfsr[13] ^ lfsr[12] ^ lfsr[10];
  wire misr_fb = misr[7] ^ misr[5] ^ misr[4] ^ misr[3];

  always @(posedge clk) begin
    if (!rst_n) begin
      lfsr <= 16'hACE1;
      misr <= 8'h00;
    end else if (step) begin
      lfsr <= {lfsr[14:0], lfsr_fb};
      misr <= {misr[6:0], misr_fb} ^ lfsr[7:0] ^ lfsr[15:8];
    end
  end

  // ---------------------------------------------------------------- readout
  reg [7:0] out;
  always @(*) begin
    case (mode)
      2'd0:    out = ro_cnt;
      2'd1:    out = hi ? lfsr[15:8] : lfsr[7:0];
      2'd2:    out = misr;
      default: out = {ro_div, 7'h2A};
    endcase
  end
  assign uo_out = out;

endmodule

// Enable-gated ring oscillator. In silicon: a NAND2 (the enable) and INVERTERS inverters from the sky130
// library, instantiated by name so synthesis cannot fold the loop. In the RTL testbench (test/Makefile
// defines RO_SIM_MODEL) a delay model stands in, since a zero-delay loop cannot be simulated. The gate-level test
// runs the real cells.
module ring_osc #(
    parameter INVERTERS = 30   // even, so NAND2 plus INVERTERS is an odd number of inversions
) (
    input  wire en,
    output wire out
);
`ifdef RO_SIM_MODEL
  reg q = 1'b1;
  always begin
    #3.1;
    q = en ? ~q : 1'b1;
  end
  assign out = q;
`else
  wire [INVERTERS:0] n;
  (* keep *) sky130_fd_sc_hd__nand2_1 u_nand (
      .A(en),
      .B(n[INVERTERS]),
      .Y(n[0])
  );
  genvar i;
  generate
    for (i = 1; i <= INVERTERS; i = i + 1) begin : g_inv
      (* keep *) sky130_fd_sc_hd__inv_1 u_inv (
          .A(n[i-1]),
          .Y(n[i])
      );
    end
  endgenerate
  assign out = n[INVERTERS];
`endif
endmodule
