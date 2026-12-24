// Formal rules for the design's memory stream (rtl/mem_stream.sv). The source is ADR 0043.
//
// Assumed: reset at the first clock edge; what the chip guarantees and test_tt_top proves (the start address stands
// still while `enable` is high, once it falls it stays low until a reset, `run` comes at least 4 clocks
// after it); and that the memory keeps what is written.
//
// f_spot is any of the 1024 addresses of 4 bits and f_held its content. The spot is free but never
// changes, so what is proven for it holds for all.

`include "ma_sva.svh"

module mem_stream_checker (
    input logic        clk,
    input logic        rst_n,
    input logic        enable, run,
    input logic [7:0]  start,
    input logic [3:0]  nibble,
    input logic        write, next, set, rewind,
    input logic [3:0]  q,
    input logic [7:0]  mem_addr,
    input logic [15:0] mem_wdata,
    input logic [3:0]  mem_mask,
    input logic        mem_we, mem_re,
    input logic [15:0] mem_rdata,
    // internals, for the induction only
    input logic [3:0]  r_data,
    input logic        r_write, r_next, r_set, r_rewind, r_active, r_look, r_coming,
    input logic [9:0]  r_address,
    input logic [1:0]  r_coming_part
);
  // verilator lint_off PROCASSINIT
  logic f_first = 1'b1;  // initializer = formal initial state
  // verilator lint_on PROCASSINIT
  always @(posedge clk) f_first <= 1'b0;
  always @(posedge clk) if (f_first) assume (!rst_n);

  // ---- The surroundings ----
  logic [2:0] f_on;  // clocks with enable since the reset, up to 7
  always_ff @(posedge clk)
    if (!rst_n) f_on <= '0;
    else if (enable && f_on != '1) f_on <= f_on + 3'd1;
  always @(posedge clk) if (!f_first) begin
    if ($past(rst_n) && f_on != 0 && !$past(enable)) assume (!enable);
    if ($past(enable) && enable) assume (start == $past(start));
    assume (!run || (enable && f_on >= 3'd4));
  end

  logic [9:0] f_spot;
  always @(posedge clk) f_spot <= f_spot;
  logic [3:0] f_held;
  wire f_hit = mem_we && mem_addr == f_spot[9:2] && mem_mask[2'd3 - f_spot[1:0]];
  always_ff @(posedge clk) if (f_hit) f_held <= mem_wdata[4 * (2'd3 - f_spot[1:0]) +: 4];
  logic f_read;
  logic [7:0] f_from;
  logic [3:0] f_was;  // the spot's content when the word was read
  always_ff @(posedge clk) begin f_read <= mem_re; f_from <= mem_addr; f_was <= f_held; end
  always @(posedge clk) if (!f_first && f_read && f_from == f_spot[9:2])
    assume (mem_rdata[4 * (2'd3 - f_spot[1:0]) +: 4] == f_was);

  // ---- What should happen: the strobes one clock ago, the first of four counts ----
  logic [3:0] f_nibble;
  logic f_rewind, f_set, f_write, f_next;
  logic [9:0] f_at;  // the address
  always_ff @(posedge clk)
    if (!rst_n) {f_rewind, f_set, f_write, f_next} <= '0;
    else begin
      f_rewind <= run && rewind;
      f_set <= run && !rewind && set;
      f_write <= run && !rewind && !set && write;
      f_next <= run && !rewind && !set && !write && next;
      f_nibble <= nibble;
    end
  always_ff @(posedge clk)
    if (enable && f_on == 0) f_at <= {start, 2'd0};
    else if (f_rewind) f_at <= {start, 2'd0};
    else if (f_set) f_at <= {f_at[5:2], f_nibble, 2'd0};
    else if (f_write || f_next) f_at <= f_at + 10'd1;
  wire f_strobe = f_rewind || f_set || f_write || f_next;
  wire [9:0] f_to = f_rewind || f_on == 0 ? {start, 2'd0} : f_set ? {f_at[5:2], f_nibble, 2'd0} :
                    f_write || f_next ? f_at + 10'd1 : f_at;

  // ---- 6. and 8. A write: at the address, only its 4 bits, and only when asked ----
  `MA_ASSERT_SVA(WritesWhenAsked, mem_we == (enable && f_write), clk, f_first || !rst_n)
  `MA_ASSERT_SVA(WritesItsOwnBits, !mem_we || (mem_addr == f_at[9:2] && mem_mask == 4'b1000 >> f_at[1:0] &&
                 mem_wdata[4 * (2'd3 - f_at[1:0]) +: 4] == f_nibble), clk, f_first)
  // ---- 6. and 7. Every other strobe reads the new address, in the same clock ----
  `MA_ASSERT_SVA(ReadsTheNewAddress, !(enable && (f_rewind || f_set || f_next || f_on == 0)) || (mem_re && mem_addr == f_to[9:2]),
                 clk, f_first || !rst_n)
  // After a write one clock later, if that is free.
  `MA_ASSERT_SVA(ReadsAfterAWrite, f_first || !$past(rst_n && f_write) || !enable || f_strobe ||
                 (mem_re && mem_addr == f_at[9:2]), clk, f_first || !rst_n)

  // ---- 7. The bits come 3 clocks after the strobe (its own clock is the first) and then stay ----
  // One stage per clock: the strobe is seen, the memory answers, q shows it.
  logic f_go1, f_go2;
  logic [3:0] f_v1, f_v2;
  always_ff @(posedge clk) begin
    f_go1 <= rst_n && mem_re && f_to == f_spot;
    f_v1 <= f_held;
    f_go2 <= rst_n && f_go1;
    f_v2 <= f_v1;
  end
  `MA_ASSERT_SVA(BitsAtTheAddress, !f_go2 || q == f_v2, clk, f_first || !rst_n)
  `MA_ASSERT_SVA(BitsStay, f_first || !$past(rst_n) || $past(f_read) || q == $past(q), clk, f_first || !rst_n)
  `MA_ASSERT_SVA(ReadyAtTheStart, !(run && f_on == 4 && f_at == f_spot) || q == f_held, clk, f_first || !rst_n)

  // ---- 11. and 12. One access per clock, none without enable or for a strobe before run ----
  `MA_ASSERT_SVA(ReadOrWrite, !(mem_we && mem_re), clk, f_first)
  `MA_ASSERT_SVA(OffMeansOff, enable || !(mem_we || mem_re), clk, f_first)
  `MA_ASSERT_SVA(NoWriteBeforeRun, f_first || !mem_we || $past(run), clk, f_first)

  // ---- How the registers correspond (makes the proof inductive) ----
  `MA_ASSERT_SVA(AuxStrobes, r_rewind == f_rewind && (r_rewind || r_set == f_set) && (r_rewind || r_set || r_write == f_write) &&
                 (r_rewind || r_set || r_write || r_next == f_next) && (!f_strobe || r_data == f_nibble), clk, f_first)
  `MA_ASSERT_SVA(AuxAddress, (f_on == 0 && enable) || f_on == 0 || !(enable || $past(enable)) || r_address == f_at, clk, f_first || !rst_n)
  `MA_ASSERT_SVA(AuxActive, (r_active == (f_on != 0) || !enable) && (!f_strobe || f_on >= 5), clk, f_first)
  `MA_ASSERT_SVA(AuxLook, f_first || (r_look == $past(rst_n && f_write)), clk, f_first)
  `MA_ASSERT_SVA(AuxRead, r_coming == (f_read && $past(rst_n)) , clk, f_first)
  `MA_ASSERT_SVA(AuxPipe, f_first || !f_go1 || (r_coming && r_coming_part == f_spot[1:0] && f_from == f_spot[9:2] && f_was == f_v1), clk, f_first)
  `MA_ASSERT_SVA(AuxStart, f_on != 1 || (f_read && f_from == start && f_at == {start, 2'd0}), clk, f_first || !rst_n || !enable)
  `MA_ASSERT_SVA(AuxStart2, !(f_on inside {3'd1, 3'd2, 3'd3, 3'd4}) || (f_at == {start, 2'd0} && !f_strobe), clk, f_first || !rst_n || !enable)
  `MA_ASSERT_SVA(AuxStart3, !(f_on >= 3 && f_on <= 4 && f_at == f_spot) || q == f_held, clk, f_first || !rst_n || !enable)

  // ---- Can it happen at all? ----
  logic [9:0] f_steps;
  always_ff @(posedge clk) f_steps <= !rst_n || f_on == 0 ? '0 : f_steps + 10'(f_next);
  `MA_COVER_SVA(Rewinds, f_rewind && f_at != {start, 2'd0}, clk, f_first)
  `MA_COVER_SVA(SetInTwoStrobes, f_at == 10'h297 && start == 8'h00 && f_on == '1, clk, f_first)
  `MA_COVER_SVA(WrapsToWord0, f_on == '1 && start == 8'hFF && f_steps == 5 && f_at == 10'd1, clk, f_first)
  `MA_COVER_SVA(ReadsInARow, f_next && $past(f_next) && $past(f_next, 2), clk, f_first)
  `MA_COVER_SVA(ReadAfterAWrite, f_go2 && $past(r_look, 2) && f_v2 == 4'h6, clk, f_first)
  `MA_COVER_SVA(WriteInTheMiddle, mem_we && mem_mask == 4'b0010, clk, f_first)
  `MA_COVER_SVA(SeveralAtOnce, r_rewind && r_set && r_write && r_next, clk, f_first)
  `MA_COVER_SVA(ReadsWhatItWrote, f_go2 && f_at == f_spot && q == 4'hB && f_v2 == 4'hB && $past(f_hit, 5) && $past(f_rewind, 2), clk, f_first)
endmodule : mem_stream_checker

bind mem_stream mem_stream_checker u_stream_chk (
    .clk, .rst_n, .enable, .run, .start, .nibble, .write, .next, .set, .rewind, .q,
    .mem_addr, .mem_wdata, .mem_mask, .mem_we, .mem_re, .mem_rdata,
    .r_data(r.data), .r_write(r.write), .r_next(r.next), .r_set(r.set), .r_rewind(r.rewind), .r_active(r.active),
    .r_look(r.look), .r_coming(r.coming), .r_address({r.word, r.part}), .r_coming_part(r.coming_part)
);
