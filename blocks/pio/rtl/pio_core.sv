`include "ma_assert.svh"
// Programmable I/O sequencer: one state machine, 12-bit ISA, program and pin
// map as static config inputs (ConfigBits in a FABulous BEL). Sync reset only
// (fabric FFs have no async reset, ADR 0020). ISA and port contract: ADR
// 0030/0031 and docs/design-specs/2026-12-21-pio-design.md; the normative
// cycle-level behavior is blocks/pio/sw/pio_model.py, which the testbench
// diffs against this RTL every cycle.
module pio_core #(
    parameter int unsigned DEPTH = 16,  // program words (pc wraps)
    parameter int unsigned TX_W  = 11,  // OSR / tx_tdata width
    parameter int unsigned ISR_W = 9,   // ISR / RX value width
    parameter int unsigned RX_W  = 4,   // RX beat width
    parameter int unsigned CNT_W = 4,   // X/Y scratch width
    parameter int unsigned DIV_W = 12   // clock divisor width
) (
    input logic clk,
    input logic rst_n,
    input logic en,

    // Static configuration (ConfigBits)
    input logic     [DEPTH*pio_pkg::IW-1:0] cfg_prog,
    input logic     [   DIV_W-1:0] cfg_div,
    input pio_pkg::pio_map_t       cfg_map,

    // Protocol pins (EXTERNAL in the BEL: straight to pads)
    input  logic [pio_pkg::N_PINS-1:0] pin_in,
    output logic [pio_pkg::N_PINS-1:0] pin_out,
    output logic [pio_pkg::N_PINS-1:0] pin_oe,

    // Fabric TX stream -> OSR (PULL)
    input  logic [TX_W-1:0] tx_tdata,
    input  logic            tx_tvalid,
    output logic            tx_tready,

    // ISR -> fabric RX stream (PUSH), RX_W-bit beats, low beat first
    output logic [RX_W-1:0] rx_tdata,
    output logic            rx_tvalid,
    output logic            rx_tlast,
    input  logic            rx_tready,

    output logic irq
);
  // Package names are qualified, not imported: Yosys's native frontend
  // rejects `import` in a module header or body.
  localparam int unsigned IW = pio_pkg::IW;
  localparam int unsigned N_PINS = pio_pkg::N_PINS;

  `MA_ASSERT_ELABOR(DepthPow2UpTo16, DEPTH inside {2, 4, 8, 16})
  `MA_ASSERT_ELABOR(TxWidthHoldsMaxShift, TX_W inside {[8 : 16]})
  `MA_ASSERT_ELABOR(IsrWidthRange, ISR_W inside {[1 : 16]})
  `MA_ASSERT_ELABOR(RxBeatWidthRange, RX_W inside {[1 : 16]} && RX_W <= ISR_W)
  `MA_ASSERT_ELABOR(ScratchHoldsSetImm, CNT_W inside {[4 : 8]})
  `MA_ASSERT_ELABOR(DivWidthRange, DIV_W inside {[1 : 16]})

  localparam int unsigned PC_W = $clog2(DEPTH);
  localparam int unsigned ICNT_W = $clog2(ISR_W + 1);
  localparam int unsigned MAX_BEATS = (ISR_W + RX_W - 1) / RX_W;
  localparam int unsigned BEAT_W = $clog2(MAX_BEATS + 1);

  // pc, x, y lead the struct: the testbench reads them from r's MSBs.
  typedef struct packed {
    logic [PC_W-1:0]   pc;
    logic [CNT_W-1:0]  x;
    logic [CNT_W-1:0]  y;
    logic [TX_W-1:0]   osr;
    logic [ISR_W-1:0]  isr;
    logic [ICNT_W-1:0] isr_cnt;
    logic [2:0]        delay;
    logic [DIV_W-1:0]  div_cnt;
    logic              irq;
    logic [N_PINS-1:0] pin_out;
    logic [N_PINS-1:0] pin_oe;
    logic [N_PINS-1:0] sync1;
    logic [N_PINS-1:0] sync2;
    logic [ISR_W-1:0]  rx_hold;
    logic [BEAT_W-1:0] rx_beats;
  } state_t;

  state_t r, rin;

  function automatic logic pin_at(input logic [N_PINS-1:0] v, input logic [1:0] i);
    pin_at = |(v & (N_PINS'(1) << i));
  endfunction

  // cur with n (<= N_PINS) bits of data written to consecutive pins from
  // base, wrapping. Pin indices are applied with shifts/rotates, never as
  // bit-select indices: Icarus (the FABulous fabric sim) rejects a struct
  // field as an index, and an inout-arg version crashed Verilator 5.052.
  function automatic logic [N_PINS-1:0] rotl(input logic [N_PINS-1:0] v, input logic [1:0] b);
    rotl = N_PINS'(({v, v} << b) >> N_PINS);
  endfunction

  function automatic logic [N_PINS-1:0] put_pins(input logic [N_PINS-1:0] cur,
                                                 input logic [1:0] base, input logic [3:0] n,
                                                 input logic [N_PINS-1:0] data);
    logic [N_PINS-1:0] m;
    m = (n >= 4'(N_PINS)) ? '1 : N_PINS'((5'd1 << n) - 5'd1);
    // Classic assign-to-name form: Yosys's native frontend rejects `return`.
    put_pins = (cur & ~rotl(m, base)) | rotl(data & m, base);
  endfunction

  function automatic logic [7:0] low_mask(input logic [3:0] n);
    low_mask = 8'((9'd1 << n) - 9'd1);
  endfunction

  pio_pkg::pio_instr_t ins;
  logic tick, issuing, stretch_stall;

  assign ins = pio_pkg::pio_instr_t'(cfg_prog[r.pc*IW+:IW]);
  assign tick = (r.div_cnt == '0);
  assign issuing = en && tick && (r.delay == '0);
  // Open-drain side release waits for the line to read high: clock stretching.
  assign stretch_stall = cfg_map.sideset_en && cfg_map.open_drain && ins.b8 &&
                         !pin_at(r.sync2, cfg_map.sideset_pin);

  // always_comb scratch (module scope: Yosys's native frontend does not
  // handle struct variables declared inside a procedural block).
  state_t ex;  // next state if the issued instruction executes
  logic stall;
  logic take;
  logic [3:0] n;  // IN/OUT bit count, 1..8
  logic [7:0] data;
  logic [2:0] idelay;
  logic [ICNT_W:0] cnt_sum;
  logic [N_PINS-1:0] pin_data;  // OUT/SET PINS value (open drain: written inverted to oe)
  logic [1:0] pin_base;
  logic [3:0] pin_n;

  always_comb begin
    rin = r;  // default: hold every field unless overridden below
    rin.sync1 = pin_in;
    rin.sync2 = r.sync1;
    rin.irq = 1'b0;
    if (r.rx_beats != '0 && rx_tready) begin
      rin.rx_hold = r.rx_hold >> RX_W;
      rin.rx_beats = r.rx_beats - 1'b1;
    end

    ex = rin;
    stall = 1'b0;
    take = 1'b0;
    n = {1'b0, ins.arg[2:0]} + 4'd1;
    data = '0;
    idelay = cfg_map.sideset_en ? {1'b0, ins.dly} : {ins.b8, ins.dly};
    cnt_sum = '0;
    pin_data = '0;
    pin_base = '0;
    pin_n = '0;

    if (!en) begin
      rin.pc = '0;
      rin.x = '0;
      rin.y = '0;
      rin.osr = '0;
      rin.isr = '0;
      rin.isr_cnt = '0;
      rin.delay = '0;
      rin.div_cnt = '0;
    end else if (!tick) begin
      rin.div_cnt = r.div_cnt - 1'b1;
    end else if (r.delay != '0) begin
      rin.div_cnt = cfg_div;
      rin.delay = r.delay - 1'b1;
    end else begin
      rin.div_cnt = cfg_div;
      ex.div_cnt = cfg_div;
      ex.pc = r.pc + 1'b1;
      stall = stretch_stall;

      unique case (ins.op)
        pio_pkg::OP_JMP: begin
          unique case (ins.arg[5:4])
            2'd0: take = 1'b1;
            2'd1: take = (r.x == '0);
            2'd2: take = (r.x != '0);
            default: take = pin_at(r.sync2, cfg_map.jmp_pin);
          endcase
          if (ins.arg[5:4] == 2'd2) ex.x = r.x - 1'b1;
          if (take) ex.pc = PC_W'(ins.arg[3:0]);
        end

        pio_pkg::OP_WAIT: stall = stall || (pin_at(r.sync2, ins.arg[1:0]) != ins.arg[5]);

        pio_pkg::OP_IN: begin
          unique case (ins.arg[5:4])
            2'd0: begin
              data = 8'(rotl(r.sync2, 2'(N_PINS) - cfg_map.in_base));  // rotate right
            end
            2'd1: data = 8'(r.x);
            2'd2: data = 8'(r.y);
            default: data = '0;
          endcase
          data = data & low_mask(n);
          if (cfg_map.in_lsb_first) ex.isr = r.isr | ISR_W'((ISR_W + 8)'(data) << r.isr_cnt);
          else ex.isr = ISR_W'(((ISR_W + 8)'(r.isr) << n) | (ISR_W + 8)'(data));
          cnt_sum = (ICNT_W + 1)'(r.isr_cnt) + (ICNT_W + 1)'(n);
          ex.isr_cnt = (cnt_sum > (ICNT_W + 1)'(ISR_W)) ? ICNT_W'(ISR_W) : cnt_sum[ICNT_W-1:0];
        end

        pio_pkg::OP_OUT: begin
          if (cfg_map.out_lsb_first) begin
            data = 8'(r.osr) & low_mask(n);
            ex.osr = r.osr >> n;
          end else begin
            data = 8'(r.osr >> (TX_W - 32'(n))) & low_mask(n);
            ex.osr = r.osr << n;
          end
          unique case (ins.arg[5:4])
            2'd0: begin
              pin_data = data[N_PINS-1:0];
              pin_base = cfg_map.out_base;
              pin_n = n;
            end
            2'd1: ex.pin_oe = put_pins(r.pin_oe, cfg_map.out_base, n, data[N_PINS-1:0]);
            2'd2: ex.x = data[CNT_W-1:0];
            default: ;
          endcase
        end

        pio_pkg::OP_SET: begin
          unique case (ins.arg[5:4])
            2'd0: begin
              pin_data = ins.arg[3:0];
              pin_base = cfg_map.set_base;
              pin_n = {2'b0, cfg_map.set_count_m1} + 4'd1;
            end
            2'd1: ex.pin_oe = ins.arg[3:0];
            2'd2: ex.x = CNT_W'(ins.arg[3:0]);
            default: ex.y = CNT_W'(ins.arg[3:0]);
          endcase
        end

        pio_pkg::OP_PUSHPULL: begin
          if (ins.arg[5]) begin  // PULL
            if (tx_tvalid) ex.osr = tx_tdata;
            else if (ins.arg[4]) stall = 1'b1;
          end else if (r.rx_beats == '0) begin  // PUSH
            ex.rx_hold = r.isr;
            ex.rx_beats = (r.isr_cnt == '0) ? BEAT_W'(1) :
                BEAT_W'((32'(r.isr_cnt) + RX_W - 1) / RX_W);
            ex.isr = '0;
            ex.isr_cnt = '0;
          end else if (ins.arg[4]) begin
            stall = 1'b1;
          end else begin  // noblock PUSH while busy: drop
            ex.isr = '0;
            ex.isr_cnt = '0;
          end
        end

        pio_pkg::OP_IRQ: ex.irq = 1'b1;

        default: ;  // pio_pkg::OP_NOP
      endcase

      // OUT/SET PINS (pin_n == 0 otherwise). Open drain: oe = ~value.
      if (cfg_map.open_drain) ex.pin_oe = put_pins(ex.pin_oe, pin_base, pin_n, ~pin_data[N_PINS-1:0]);
      else ex.pin_out = put_pins(ex.pin_out, pin_base, pin_n, pin_data[N_PINS-1:0]);

      if (!stall) begin
        ex.delay = idelay;
        rin = ex;
      end

      // Side-set: applied on every issue, stalled or not; wins over the
      // instruction's own write to the same pin.
      if (cfg_map.sideset_en) begin
        if (cfg_map.open_drain) rin.pin_oe = put_pins(rin.pin_oe, cfg_map.sideset_pin, 4'd1, N_PINS'(!ins.b8));
        else rin.pin_out = put_pins(rin.pin_out, cfg_map.sideset_pin, 4'd1, N_PINS'(ins.b8));
      end
    end
  end

  always_ff @(posedge clk) begin
    if (!rst_n) begin
      r <= '0;
    end else begin
      r <= rin;
    end
  end

  assign pin_out = r.pin_out;
  assign pin_oe = r.pin_oe;
  assign irq = r.irq;
  // rst_n gate: a beat accepted during reset would be discarded by it.
  assign tx_tready = rst_n && issuing && (ins.op == pio_pkg::OP_PUSHPULL) && ins.arg[5] &&
                     !stretch_stall;
  assign rx_tvalid = (r.rx_beats != '0);
  assign rx_tlast = (r.rx_beats == BEAT_W'(1));
  assign rx_tdata = r.rx_hold[RX_W-1:0];

endmodule : pio_core
