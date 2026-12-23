// The PIO's UART programs against OpenTitan's UART (../opentitan/, unchanged): what one side
// sends, the other must receive, for any data and any gaps. The pattern of ADR 0036: the
// reference is someone else's design, so it does not share our reading of the format.
//
// Both sides run at 16 clocks per bit from one clock (PIO divisor 1). Different baud rates on
// the two sides are outside this proof.
//
// Once a byte starts, everything follows a fixed schedule. f_age counts its clocks, and the
// Aux rules say where each side is at each age. They make the proof inductive, that is,
// unbounded in time; the other rules are what we want to know.

`include "ma_sva.svh"
`include "pio_programs.vh"

// ---------------------------------------------------------------- PIO sends, OpenTitan receives
module uart_tx_vs_opentitan (
    input logic        clk,
    input logic        rst_n,
    input logic [10:0] tx_tdata,
    input logic        tx_tvalid
);
  logic tx_tready;
  logic [3:0] pin_out, pin_oe;
  pio_core dut (
      .clk, .rst_n, .en(1'b1), .cfg_prog(`UART_TX_PROG), .cfg_div(12'd1),
      .cfg_map(pio_pkg::pio_map_t'(`UART_TX_MAP)), .pin_in(4'b0), .pin_out, .pin_oe,
      .tx_tdata, .tx_tvalid, .tx_tready, .rx_tdata(), .rx_tvalid(), .rx_tlast(), .rx_tready(1'b1), .irq());
  wire line = pin_oe[0] ? pin_out[0] : 1'b1;  // pulled up until the PIO drives it

  logic rx_valid, frame_err, rx_idle;
  logic [7:0] rx_data;
  uart_rx ref_rx (
      .clk_i(clk), .rst_ni(rst_n), .rx_enable(1'b1), .tick_baud_x16(1'b1), .parity_enable(1'b0), .parity_odd(1'b0),
      .tick_baud(), .rx_valid, .rx_data, .idle(rx_idle), .frame_err, .rx_parity_err(), .rx(line));

  // verilator lint_off PROCASSINIT
  logic f_first = 1'b1;  // initializer = formal initial state
  // verilator lint_on PROCASSINIT
  always @(posedge clk) f_first <= 1'b0;
  always @(posedge clk) if (f_first) assume (!rst_n);
  wire off = !rst_n || f_first;
  // A byte stays until it is taken.
  `MA_ASSUME_SVA(ByteHeld, !$past(rst_n && tx_tvalid && !tx_tready) || (tx_tvalid && tx_tdata == $past(tx_tdata)),
                 clk, off)

  localparam logic [7:0] END = 8'd164;  // the PIO asks for the next byte after this one
  logic [7:0] f_age;    // clocks since the byte was taken, 0 = none
  logic [7:0] f_byte;   // the byte taken last
  logic       f_owed;   // taken, not yet received
  logic [1:0] f_count;  // bytes received, up to 3
  wire take = tx_tvalid && tx_tready;
  always_ff @(posedge clk)
    if (!rst_n) {f_age, f_byte, f_owed, f_count} <= '0;
    else begin
      if (take) f_age <= 8'd1;
      else if (f_age == END) f_age <= 8'd0;
      else if (f_age != 0) f_age <= f_age + 8'd1;
      if (take) f_byte <= tx_tdata[7:0];
      if (take) f_owed <= 1'b1;
      else if (rx_valid) f_owed <= 1'b0;
      if (rx_valid && f_count != 2'd3) f_count <= f_count + 2'd1;
    end

  // 1. Every byte arrives, unchanged, once and in order: none is received that is not owed,
  //    each comes within 160 clocks, and the next one is not taken before.
  `MA_ASSERT_SVA(ReceivedIsSent, !rx_valid || (f_owed && rx_data == f_byte), clk, off)
  `MA_ASSERT_SVA(EveryByteArrives, !f_owed || (f_age != 0 && f_age < 8'd160), clk, off)
  `MA_ASSERT_SVA(OneAtATime, !take || !f_owed, clk, off)
  // 2. Never a framing error.
  `MA_ASSERT_SVA(NoFramingError, !frame_err, clk, off)
  // 3. The line is high whenever nothing is being sent.
  `MA_ASSERT_SVA(IdleIsHigh, f_owed || line, clk, off)

`ifndef RULES_ONLY
  // ---- Where the PIO is at each age (program: blocks/pio/sw/programs/uart_tx.pio) ----
  wire [3:0] pc = dut.r.pc, x = dut.r.x;
  wire [2:0] delay = dut.r.delay;
  logic [7:0] f_tick;  // PIO ticks since the byte was taken, from the PIO's own state
  always_comb
    case (pc)
      4'd3: f_tick = 8'd1;
      4'd4: f_tick = 8'd2;
      4'd5: f_tick = 8'd10 + {1'b0, 4'd7 - x, 3'b0} - 8'(delay);
      4'd6: f_tick = 8'd17 + {1'b0, 4'd7 - x, 3'b0} - 8'(delay);
      4'd7: f_tick = 8'd74;
      4'd8: f_tick = 8'd82 - 8'(delay);
      default: f_tick = 8'd0;
    endcase
  wire [3:0] sent = f_age < 8'd21 ? 4'd0 : 4'((f_age - 8'd5) >> 4);  // whole data bits before this one, plus 1
  wire [9:0] frame = {1'b1, f_byte, 1'b0};
  `MA_ASSERT_SVA(AuxPio, f_age == 0 ? pc <= 4'd2 && delay == 0
                                    : pc >= 4'd3 && pc <= 4'd8 && f_age == {f_tick[6:0], 1'b0} - 8'(dut.r.div_cnt), clk, off)
  `MA_ASSERT_SVA(AuxDiv, dut.r.div_cnt <= 12'd1 && (pc != 4'd5 && pc != 4'd6 || x <= 4'd7) &&
                 (pc != 4'd5 || x == 4'd7 || delay == 0) && (pc != 4'd6 || delay <= 3'd6) &&
                 ((pc != 4'd3 && pc != 4'd4 && pc != 4'd7) || delay == 0), clk, off)
  `MA_ASSERT_SVA(AuxOsr, (pc != 4'd3 && pc != 4'd4 || dut.r.osr[7:0] == f_byte) &&
                 (pc != 4'd5 || ((dut.r.osr[7:0] ^ (f_byte >> (4'd7 - x))) & (8'hFF >> (4'd7 - x))) == 0) &&
                 (pc != 4'd6 || ((dut.r.osr[7:0] ^ (f_byte >> (4'd8 - x))) & (8'hFF >> (4'd8 - x))) == 0), clk, off)
  `MA_ASSERT_SVA(AuxLine, (pc == 0 || pin_out[0] || f_age >= 8'd5) && (pc <= 4'd1 || pin_oe[0]) &&
                 (pc > 4'd1 || pin_oe == 0) &&
                 line == (f_age < 8'd5 || f_age >= 8'd165 ? 1'b1 : sent > 4'd9 ? 1'b1 : frame[sent]), clk, off)

  // ---- Where the receiver is ----
  wire [3:0] samples = 4'((f_age + 8'd1) >> 4);  // bits it has sampled
  wire receiving = f_age >= 8'd6 && f_age <= 8'd158;
  `MA_ASSERT_SVA(AuxRef, rx_idle == !receiving && (receiving ? ref_rx.bit_cnt_q == 4'd10 - samples &&
                 ref_rx.baud_div_q == 4'(f_age + 8'd2) && ref_rx.tick_baud_q == (f_age[3:0] == 4'd14)
                 : ref_rx.bit_cnt_q == 4'd0), clk, off)
  `MA_ASSERT_SVA(AuxSreg, !(receiving || f_age == 8'd159) ||
                 ref_rx.sreg_q == 11'(({11'b0, frame} & ((21'd1 << samples) - 21'd1)) << (5'd11 - 5'(samples))), clk, off)
  `MA_ASSERT_SVA(AuxValid, rx_valid == (f_age == 8'd159) && f_owed == (f_age != 0 && f_age <= 8'd159), clk, off)
`endif

  // ---- Can it happen at all? ----
`ifdef COVER
  always @(posedge clk) begin  // led: a second byte is offered at once, no third
    assume (rst_n == !f_first && tx_tvalid == (f_count < 2'd2 && !(f_count == 2'd1 && f_age != 0 && f_age < 8'd160)));
    assume (tx_tdata == (f_count == 0 && !f_owed ? 11'h0A6 : 11'h059));
  end
  `MA_COVER_SVA(ReceivesZerosAndOnes, rx_valid && rx_data == 8'hA6, clk, off)
  `MA_COVER_SVA(BackToBack, rx_valid && f_count == 2'd1 && rx_data == 8'h59, clk, off)
  `MA_COVER_SVA(IdleAfterAByte, f_count == 2'd2 && f_age == 0 && $past(f_age == 0) && line, clk, off)
`endif
endmodule : uart_tx_vs_opentitan

// ---------------------------------------------------------------- OpenTitan sends, PIO receives
module uart_rx_vs_opentitan (
    input logic       clk,
    input logic       rst_n,
    input logic       send,      // offer a byte
    input logic [7:0] send_byte,
    input logic       rx_tready
);
  logic line, tx_idle;
  wire wr = send && tx_idle;  // as in OpenTitan's uart_core: only when the transmitter is idle
  uart_tx ref_tx (
      .clk_i(clk), .rst_ni(rst_n), .tx_enable(1'b1), .tick_baud_x16(1'b1), .parity_enable(1'b0),
      .wr, .wr_parity(1'b0), .wr_data(send_byte), .idle(tx_idle), .tx(line));

  logic [3:0] rx_tdata;
  logic rx_tvalid, rx_tlast;
  pio_core dut (
      .clk, .rst_n, .en(1'b1), .cfg_prog(`UART_RX_PROG), .cfg_div(12'd1),
      .cfg_map(pio_pkg::pio_map_t'(`UART_RX_MAP)), .pin_in({3'b0, line}), .pin_out(), .pin_oe(),
      .tx_tdata(11'd0), .tx_tvalid(1'b0), .tx_tready(), .rx_tdata, .rx_tvalid, .rx_tlast, .rx_tready, .irq());

  // verilator lint_off PROCASSINIT
  logic f_first = 1'b1;  // initializer = formal initial state
  // verilator lint_on PROCASSINIT
  always @(posedge clk) f_first <= 1'b0;
  always @(posedge clk) if (f_first) assume (!rst_n);
  wire off = !rst_n || f_first;

  // Received data is read in time: no beat waits longer than 50 clocks (a byte takes 160).
  logic [5:0] f_wait;
  always_ff @(posedge clk)
    if (!rst_n || !rx_tvalid || rx_tready) f_wait <= '0;
    else f_wait <= f_wait + 6'd1;
  `MA_ASSUME_SVA(ReadInTime, f_wait < 6'd50 || rx_tready, clk, off)

  logic [4:0] f_up;       // clocks since reset, up to 31
  logic [7:0] f_age;      // clocks since the start bit began, 1 to 160, 0 = line idle
  logic [7:0] f_next, f_byte;  // written to the transmitter; on the line
  logic       f_loaded;   // f_next waits for the line
  logic       f_owed;     // f_want was sent completely, and is not completely received
  logic [7:0] f_want;
  logic [7:0] f_owed_for; // for how many clocks
  logic       f_half;     // its low half has been received
  logic [1:0] f_count;
  wire start = f_loaded && ref_tx.tick_baud_q;
  wire beat = rx_tvalid && rx_tready;
  always_ff @(posedge clk)
    if (!rst_n) {f_up, f_age, f_next, f_byte, f_loaded, f_owed, f_want, f_owed_for, f_half, f_count} <= '0;
    else begin
      if (f_up != '1) f_up <= f_up + 5'd1;
      if (wr) begin f_next <= send_byte; f_loaded <= 1'b1; end
      else if (start) f_loaded <= 1'b0;
      if (start) begin f_byte <= f_next; f_age <= 8'd1; end
      else if (f_age == 8'd160) f_age <= '0;
      else if (f_age != 0) f_age <= f_age + 8'd1;
      if (f_age == 8'd145) begin f_owed <= 1'b1; f_want <= f_byte; f_owed_for <= 8'd1; f_half <= 1'b0; end
      else begin
        if (f_owed) f_owed_for <= f_owed_for + 8'd1;
        if (beat) f_half <= !f_half;
        if (beat && f_half) begin
          f_owed <= 1'b0;
          if (f_count != 2'd3) f_count <= f_count + 2'd1;
        end
      end
    end

  // 4. Every byte sent is received, unchanged and in order, low half first.
  `MA_ASSERT_SVA(ReceivedIsSent, !rx_tvalid || rx_tdata == (f_half ? f_want[7:4] : f_want[3:0]), clk, off)
  `MA_ASSERT_SVA(HalvesMarked, !rx_tvalid || rx_tlast == f_half, clk, off)
  `MA_ASSERT_SVA(EveryByteArrives, !f_owed || f_owed_for <= 8'd112, clk, off)
  `MA_ASSERT_SVA(NoByteLost, f_age != 8'd145 || !f_owed, clk, off)
  // 5. Nothing is received that was not sent.
  `MA_ASSERT_SVA(NothingInvented, !rx_tvalid || f_owed, clk, off)

`ifndef RULES_ONLY
  // ---- Where the transmitter is at each age ----
  function automatic logic level(input logic [7:0] age, input logic [7:0] data);
    logic [9:0] frame;
    frame = {1'b1, data, 1'b0};
    level = age == 0 || age > 8'd160 ? 1'b1 : frame[4'((age - 8'd1) >> 4)];
  endfunction
  wire [3:0] on_line = 4'((f_age - 8'd1) >> 4);  // the bit on the line, 0 = start, 9 = stop
  `MA_ASSERT_SVA(AuxBaud, (f_up < 5'd16 ? ref_tx.baud_div_q == f_up[3:0] && !ref_tx.tick_baud_q
                                        : ref_tx.tick_baud_q == (ref_tx.baud_div_q == 0)) &&
                 (f_age == 0 || (f_age[3:0] == ref_tx.baud_div_q && f_up > 5'd16)) && f_age <= 8'd160, clk, off)
  `MA_ASSERT_SVA(AuxLoaded, !f_loaded || ((f_age == 0 || f_age > 8'd145) && ref_tx.bit_cnt_q == 4'd10 &&
                 ref_tx.sreg_q == {2'b11, f_next, 1'b0}), clk, off)
  `MA_ASSERT_SVA(AuxTx, f_loaded || (f_age == 0 ? ref_tx.bit_cnt_q == 0 : ref_tx.bit_cnt_q == 4'd9 - on_line &&
                 (ref_tx.bit_cnt_q == 0 || ref_tx.sreg_q == 11'({11'h7FF, 1'b1, f_byte, 1'b0} >> (on_line + 4'd1)))),
                 clk, off)
  `MA_ASSERT_SVA(AuxLine, line == level(f_age, f_byte), clk, off)

  // ---- Where the PIO is (program: blocks/pio/sw/programs/uart_rx.pio) ----
  wire [3:0] pc = dut.r.pc, x = dut.r.x;
  wire [2:0] delay = dut.r.delay;
  logic [7:0] f_tick;  // PIO ticks since it saw the start bit
  always_comb
    case (pc)
      4'd2: f_tick = 8'd1;
      4'd3: f_tick = 8'd9 - 8'(delay);
      4'd4: f_tick = 8'd11 + {1'b0, 4'd7 - x, 3'b0} - 8'(delay);
      4'd5: f_tick = 8'd18 + {1'b0, 4'd7 - x, 3'b0} - 8'(delay);
      4'd6: f_tick = 8'd75;
      4'd7: f_tick = 8'd76;
      default: f_tick = 8'd77;  // 0, after a byte
    endcase
  wire [7:0] f_seen = f_age - ({f_tick[6:0], 1'b0} - 8'(dut.r.div_cnt));  // age when it saw it
  wire on_time = f_seen == 8'd3 || f_seen == 8'd4;
  `MA_ASSERT_SVA(AuxPio, pc <= 4'd7 && dut.r.div_cnt <= 12'd1 && (
                 pc == 4'd1 ? delay == 0 && (f_age <= 8'd3 || (f_age == 8'd4 && dut.r.div_cnt == 0) || f_age >= 8'd158) :
                 pc == 4'd0 ? delay == 0 && (f_age == 0 ? f_up <= 5'd5 : on_time)
                            : f_age != 0 && on_time), clk, off)
  `MA_ASSERT_SVA(AuxX, (pc != 4'd4 && pc != 4'd5 || x <= 4'd7) && (pc != 4'd4 || delay == 0 || (x == 4'd7 && delay == 3'd1)) &&
                 (pc != 4'd5 || delay <= 3'd6) && (pc != 4'd3 || x == 4'd7) &&
                 ((pc != 4'd2 && pc != 4'd6 && pc != 4'd7) || delay == 0), clk, off)
  `MA_ASSERT_SVA(AuxSync, f_up < 5'd2 ||
                 (dut.r.sync1[0] == (f_age <= 8'd1 ? 1'b1 : level(f_age - 8'd1, f_byte)) &&
                  dut.r.sync2[0] == (f_age <= 8'd2 ? 1'b1 : level(f_age - 8'd2, f_byte))), clk, off)
  wire [3:0] got = pc == 4'd4 ? 4'd7 - x : pc == 4'd5 ? 4'd8 - x : pc == 4'd6 ? 4'd8 : 4'd0;  // bits
  `MA_ASSERT_SVA(AuxIsr, dut.r.isr_cnt == got && dut.r.isr == ({1'b0, f_byte} & 9'((10'd1 << got) - 10'd1)), clk, off)

  // ---- The byte between the PIO and the fabric ----
  wire [1:0] beats = dut.r.rx_beats;
  `MA_ASSERT_SVA(AuxOwed, !f_owed || (f_owed_for != 0 && (f_owed_for <= 8'd15 ? f_age == 8'd145 + f_owed_for
                 : f_age == 0 || f_age <= f_owed_for - 8'd15)), clk, off)
  `MA_ASSERT_SVA(AuxBeats, f_wait <= 6'd50 && (
                 beats == 2'd2 ? f_owed && !f_half && dut.r.rx_hold[7:0] == f_want && f_owed_for >= 8'd9 &&
                                 f_owed_for <= 8'd10 + 8'(f_wait) :
                 beats == 2'd1 ? f_owed && f_half && dut.r.rx_hold[3:0] == f_want[7:4] && f_owed_for >= 8'd9 &&
                                 f_owed_for <= 8'd61 + 8'(f_wait) :
                 beats == 2'd0 && !f_half && f_wait == 0 &&
                 (!f_owed || (f_owed_for <= 8'd9 && (pc == 4'd5 || pc == 4'd6)))), clk, off)
  `MA_ASSERT_SVA(AuxPush, (pc != 4'd5 && pc != 4'd6) || f_age < 8'd146 || (f_owed && beats == 0 && f_want == f_byte), clk, off)
`endif

  // ---- Can it happen at all? ----
`ifdef COVER
  always @(posedge clk) begin  // led: two bytes, the second at once, then a third after a gap
    assume (rst_n == !f_first && rx_tready);
    assume (send == (f_up == 5'd3 || f_age == 8'd145 && f_count == 0));
    assume (send_byte == (f_count == 0 && f_age == 0 ? 8'hA6 : 8'h59));
  end
  `MA_COVER_SVA(ReceivesZerosAndOnes, beat && f_half && f_want == 8'hA6, clk, off)
  `MA_COVER_SVA(BackToBack, beat && f_half && f_count == 2'd1 && f_want == 8'h59, clk, off)
  `MA_COVER_SVA(LongIdle, f_count == 2'd2 && f_age == 0 && !rx_tvalid && dut.r.pc == 4'd1, clk, off)
`endif
endmodule : uart_rx_vs_opentitan
