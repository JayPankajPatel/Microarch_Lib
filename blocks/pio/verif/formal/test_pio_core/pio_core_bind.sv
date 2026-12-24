// Formal hookup for pio_core: environment (reset at step 0, configuration
// static after it), AXI-Stream checkers on the TX (PULL) and RX (PUSH)
// streams, and pio_core_checker's transition rules. pio_core.sv itself
// contains no verification code. See docs/adr/0025 and 0031.
//
// The program, divisor and pin map are free but static, so every property
// is proved for every program and map, not just the four protocols.
//
// Slang subset (ADR 0025): boolean bodies plus $past only; "a |-> ##1 b" is
// written !$past(rst_n && a) || b.

`include "ma_sva.svh"

module pio_core_formal_env #(
    parameter int unsigned CFG_W = 1
) (
    input logic             clk,
    input logic             rst_n,
    input logic [CFG_W-1:0] cfg
);
  // verilator lint_off PROCASSINIT
  logic f_past_valid = 1'b0;  // initializer = formal initial state
  // verilator lint_on PROCASSINIT
  always @(posedge clk) f_past_valid <= 1'b1;
  always @(posedge clk) if (!f_past_valid) assume (!rst_n);
  // ConfigBits are written once, before the fabric leaves reset.
  `MA_ASSUME_SVA(ConfigStatic, !f_past_valid || cfg == $past(cfg), clk, 1'b0)
endmodule : pio_core_formal_env

module pio_core_checker #(
    parameter int unsigned TX_W  = 11,
    parameter int unsigned CNT_W = 4,
    parameter int unsigned DIV_W = 12
) (
    input logic             clk,
    input logic             rst_n,
    input logic             en,
    input logic             issuing,
    input logic             tick,
    input logic [2:0]       op,
    input logic             b8,
    input logic             sideset_en,
    input logic             open_drain,
    input logic [1:0]       sideset_pin,
    input logic [3:0]       pc,
    input logic [CNT_W-1:0] x,
    input logic [CNT_W-1:0] y,
    input logic [TX_W-1:0]  osr,
    input logic [2:0]       delay,
    input logic [DIV_W-1:0] div_cnt,
    input logic [3:0]       pin_out,
    input logic [3:0]       pin_oe,
    input logic             stretch_stall,
    input logic [TX_W-1:0]  tx_tdata,
    input logic             tx_tvalid,
    input logic             tx_tready,
    input logic             rx_tvalid,
    input logic             irq
);
  logic [CNT_W*2+4-1:0] arch;  // pc, x, y
  assign arch = {pc, x, y};

  // en low holds the state machine in reset but leaves the pins alone.
  `MA_ASSERT_SVA(EnLowResetsSm,
                 !$past(rst_n && !en) || (arch == '0 && delay == '0 && div_cnt == '0),
                 clk, !rst_n)
  `MA_ASSERT_SVA(EnLowHoldsPins,
                 !$past(rst_n && !en) || (pin_out == $past(pin_out) && pin_oe == $past(pin_oe)),
                 clk, !rst_n)

  // Between divider ticks nothing architectural moves; the divider counts down.
  `MA_ASSERT_SVA(NoTickNoChange,
                 !$past(rst_n && en && !tick) ||
                 (arch == $past(arch) && osr == $past(osr) && pin_out == $past(pin_out) &&
                  pin_oe == $past(pin_oe) && div_cnt == $past(div_cnt) - 1'b1),
                 clk, !rst_n)

  // A delay tick only counts the delay down.
  `MA_ASSERT_SVA(DelayTickOnlyCounts,
                 !$past(rst_n && en && tick && delay != '0) ||
                 (arch == $past(arch) && osr == $past(osr) && pin_out == $past(pin_out) &&
                  pin_oe == $past(pin_oe) && delay == $past(delay) - 1'b1),
                 clk, !rst_n)

  // No TX beat is accepted while in reset (the beat would be discarded).
  `MA_ASSERT_SVA(NoTxReadyInReset, rst_n || !tx_tready, clk, 1'b0)

  // An accepted TX beat lands in the OSR.
  `MA_ASSERT_SVA(PullLoadsOsr,
                 !$past(rst_n && tx_tvalid && tx_tready) || osr == $past(tx_tdata),
                 clk, !rst_n)

  // irq is a one-cycle pulse caused only by an issued IRQ that did not stall.
  `MA_ASSERT_SVA(IrqOnlyFromIrqOp,
                 !irq || $past(rst_n && issuing && op == 3'(pio_pkg::OP_IRQ) && !stretch_stall),
                 clk, !rst_n)

  // Open drain never drives a 1: pin_out stays at its reset value 0.
  `MA_ASSERT_SVA(OpenDrainNeverDrivesHigh, !open_drain || pin_out == '0, clk, !rst_n)

  // Side-set lands on every issue, stalled or not, and wins over the
  // instruction's own pin write.
  `MA_ASSERT_SVA(SideSetApplied,
                 !$past(rst_n && issuing && sideset_en) ||
                 (open_drain ? (pin_oe[sideset_pin] == !$past(b8))
                             : (pin_out[sideset_pin] == $past(b8))),
                 clk, !rst_n)

  `MA_COVER_SVA(PushReachable, !$past(rx_tvalid) && rx_tvalid, clk, !rst_n)
  `MA_COVER_SVA(IrqReachable, irq, clk, !rst_n)
  `MA_COVER_SVA(StretchStallReachable, issuing && stretch_stall, clk, !rst_n)
  `MA_COVER_SVA(OpenDrainPinDrivenLow, open_drain && pin_oe != '0 && $past(rst_n && pin_oe == '0),
                clk, !rst_n)
endmodule : pio_core_checker

bind pio_core pio_core_formal_env #(
    .CFG_W(DEPTH * pio_pkg::IW + DIV_W + 16)
) u_formal_env (
    .clk(clk), .rst_n(rst_n), .cfg({cfg_prog, cfg_div, cfg_map})
);

bind pio_core ma_axis_checker #(
    .payload_t(logic [TX_W-1:0]),
    .DUT_IS_TX(1'b0)
) u_tx_chk (
    .clk(clk), .rst_n(rst_n),
    .tvalid(tx_tvalid), .tready(tx_tready), .payload(tx_tdata)
);

bind pio_core ma_axis_checker #(
    .payload_t(logic [RX_W:0]),
    .DUT_IS_TX(1'b1)
) u_rx_chk (
    .clk(clk), .rst_n(rst_n),
    .tvalid(rx_tvalid), .tready(rx_tready), .payload({rx_tlast, rx_tdata})
);

bind pio_core pio_core_checker #(
    .TX_W(TX_W), .CNT_W(CNT_W), .DIV_W(DIV_W)
) u_core_chk (
    .clk(clk), .rst_n(rst_n), .en(en), .issuing(issuing), .tick(tick),
    .op(ins.op), .b8(ins.b8), .sideset_en(cfg_map.sideset_en),
    .open_drain(cfg_map.open_drain), .sideset_pin(cfg_map.sideset_pin),
    .pc(r.pc), .x(r.x), .y(r.y), .osr(r.osr), .delay(r.delay), .div_cnt(r.div_cnt),
    .pin_out(pin_out), .pin_oe(pin_oe), .stretch_stall(stretch_stall),
    .tx_tdata(tx_tdata), .tx_tvalid(tx_tvalid), .tx_tready(tx_tready),
    .rx_tvalid(rx_tvalid), .irq(irq)
);
