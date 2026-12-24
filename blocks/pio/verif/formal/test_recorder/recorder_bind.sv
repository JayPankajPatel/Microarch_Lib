// Formal rules for the traffic recorder (rtl/recorder.sv with rtl/pin_watch.sv, see recorder_fv.sv). Nothing is assumed
// except reset at the first clock edge: pins, settings, the design's signals and the memory's
// answers are free. The source is the recorder's own description at the top of recorder.sv.
//
// The checker keeps its own account of what was written, from the ports alone.
// Not proven here: the time in each entry (test_recorder.py compares it with a reference).

`include "ma_sva.svh"

module recorder_checker (
    input logic        clk,
    input logic        rst_n,
    input logic        run,
    input logic [8:0]  cfg,
    input logic [7:0]  pins,
    input logic        fab_strobe,
    input logic        fab_trigger,
    input logic [3:0]  fab_data,
    input logic        dump,
    input logic        dump_tick,
    input logic        stop_dump,
    input logic        fill, fill_we, host_bit,
    input logic        sout,
    input logic [7:0]  mem_addr,
    input logic [15:0] mem_wdata,
    input logic        mem_we,
    input logic        mem_re,
    // internals, for the induction only
    input logic [7:0]  r_pins_meta, r_pins, r_prior, r_next, r_left,
    input logic        r_strobe, r_trigger, r_active, r_wrapped, r_triggered, r_frozen, r_dumping,
    input logic [1:0]  r_count,
    input logic [15:0] r_shift
);
  // verilator lint_off PROCASSINIT
  logic f_first = 1'b1;  // initializer = formal initial state
  // verilator lint_on PROCASSINIT
  always @(posedge clk) f_first <= 1'b0;
  always @(posedge clk) if (f_first) assume (!rst_n);

  // Pins one, two and three clocks ago; the design's signals one clock ago.
  logic [7:0] f_p1, f_p2, f_p3;
  logic f_strobe, f_trigger;
  // What has been written since recording began.
  logic       f_on, f_wrapped, f_triggered;
  logic [7:0] f_next, f_after, f_keep;  // f_after: entries since the trigger
  logic [1:0] f_nibbles;
  wire f_frozen = f_triggered && f_after == f_keep;
  wire f_entry = mem_we && rst_n && (f_on || run);
  wire f_store = mem_we && rst_n && !(f_on || run);  // a word from the host
  wire [7:0] f_moved = cfg[6] ? f_p2 & ~f_p3 : f_p3 & ~f_p2;
  wire f_event = cfg[1] && (cfg[5] ? f_trigger : f_moved[cfg[4:2]]);

  always_ff @(posedge clk)
    if (!rst_n) begin
      {f_p1, f_p2, f_p3, f_strobe, f_trigger} <= '0;
      {f_on, f_wrapped, f_triggered, f_next, f_after, f_keep, f_nibbles} <= '0;
    end else begin
      f_p1 <= pins; f_p2 <= f_p1; f_p3 <= f_p2;
      f_strobe <= fab_strobe; f_trigger <= fab_trigger;
      if (run) f_on <= 1'b1;
      if (f_entry) begin
        f_next <= f_next == 8'd254 ? 8'd0 : f_next + 8'd1;
        if (f_next == 8'd254) f_wrapped <= 1'b1;
        if (f_triggered) f_after <= f_after + 8'd1;
      end
      if (f_on && f_event && !f_triggered) begin
        f_triggered <= 1'b1;
        unique case (cfg[8:7])
          2'd0: f_keep <= 8'd63;
          2'd1: f_keep <= 8'd127;
          2'd2: f_keep <= 8'd191;
          2'd3: f_keep <= 8'd254;
        endcase
      end
      if (f_on && cfg[0] && f_strobe && !f_frozen) f_nibbles <= f_nibbles + 2'd1;
    end

  // ---- 5. Entries go to words 0 to 254 in order, then around ----
  `MA_ASSERT_SVA(EntriesInOrder, !f_entry || (mem_addr == f_next && mem_addr <= 8'd254), clk, f_first)

  // ---- 6. Word 255: written by the reset that ends a recording, and by nothing else ----
  `MA_ASSERT_SVA(HeaderOnlyAtTheEnd, !(mem_we && !f_store && mem_addr == 8'd255) || (!rst_n && f_on), clk, f_first)
  `MA_ASSERT_SVA(HeaderAtEveryEnd, !(f_on && !rst_n) || (mem_we && mem_addr == 8'd255 &&
                 mem_wdata == {f_next, f_wrapped, f_triggered, f_frozen, cfg[0], f_nibbles, 2'b01}), clk, f_first)
  // Once: the clock after a reset edge writes nothing while reset is still low.
  `MA_ASSERT_SVA(HeaderOnce, f_first || $past(rst_n) || rst_n || !mem_we, clk, f_first)

  // ---- 7. and 8. Frozen exactly f_keep entries after the trigger ----
  `MA_ASSERT_SVA(NoEntryOnceFrozen, !f_frozen || !f_entry, clk, f_first)
  `MA_ASSERT_SVA(NeverTooMany, !f_triggered || f_after <= f_keep, clk, f_first)

  // ---- 9. Raw: every change of the pins is one entry with the new levels ----
  `MA_ASSERT_SVA(EveryChangeIsAnEntry, !(f_on && rst_n && !cfg[0]) || f_entry == (f_p2 != f_p3 && !f_frozen),
                 clk, f_first)
  `MA_ASSERT_SVA(StartIsAnEntry, !(!f_on && run && rst_n) || f_entry == !cfg[0], clk, f_first)
  `MA_ASSERT_SVA(EntryHasTheLevels, !(f_entry && !cfg[0]) || mem_wdata[7:0] == f_p2, clk, f_first)
  // Fabric mode: every fourth nibble makes an entry.
  `MA_ASSERT_SVA(EveryFourthNibbleIsAnEntry, !(f_on && rst_n && cfg[0]) ||
                 f_entry == (f_strobe && f_nibbles == 2'd3 && !f_frozen), clk, f_first)
  `MA_ASSERT_SVA(IdleWritesNothing, f_on || run || fill_we || !mem_we, clk, f_first)

  // ---- 10. One access per clock ----
  `MA_ASSERT_SVA(ReadOrWrite, !(mem_we && mem_re), clk, f_first)

  // ---- 2. Sends only after the command, not once stopped or recording ----
  logic f_asked;
  always_ff @(posedge clk)
    if (!rst_n || run || f_on) f_asked <= 1'b0;
    else if (dump && !stop_dump && !fill) f_asked <= 1'b1;
    else if (stop_dump || fill) f_asked <= 1'b0;
  `MA_ASSERT_SVA(SendsWhenAsked, !sout || f_asked, clk, f_first)

  // ---- 11. While nothing records, the host fills the memory: ADR 0043 ----
  // A fill ends a read.
  // Its words go to 0, 1 and so on up to 255, further ones nowhere. Each is the last 16 bits that came.
  logic [15:0] f_shift;
  logic [4:0]  f_bits;    // how many of them came since the last recording or reset, up to 16
  logic [8:0]  f_stored;  // words since `fill` was last low, up to 256
  logic        f_filling;  // `fill` was high in the last clock: a read has ended
  always_ff @(posedge clk)
    if (!rst_n || run || f_on) {f_bits, f_stored, f_filling, f_shift} <= '0;
    else begin
      if (dump_tick) f_shift <= {f_shift[14:0], host_bit};
      if (dump_tick && f_bits != 5'd16) f_bits <= f_bits + 5'd1;
      if (!fill) f_stored <= '0;
      else if (f_store) f_stored <= f_stored + 9'd1;
      f_filling <= fill;
    end
  `MA_ASSERT_SVA(StoresInOrder, !f_store || (fill && f_stored != 9'd256 && mem_addr == f_stored[7:0]), clk, f_first)
  `MA_ASSERT_SVA(StoresTheBits, !f_store || f_bits != 5'd16 || mem_wdata == f_shift, clk, f_first)
  `MA_ASSERT_SVA(StoresEveryWord, !(f_filling && fill && fill_we && rst_n && !run && !f_on) || f_store == (f_stored != 9'd256),
                 clk, f_first)

  // ---- How the registers correspond (makes the proof inductive) ----
  `MA_ASSERT_SVA(AuxPins, r_pins_meta == f_p1 && r_pins == f_p2 && r_prior == f_p3 && r_strobe == f_strobe &&
                 r_trigger == f_trigger, clk, f_first)
  `MA_ASSERT_SVA(AuxState, r_active == f_on && (!f_on || r_wrapped == f_wrapped) && r_triggered == f_triggered &&
                 r_count == f_nibbles && (!f_on || r_next == f_next) && f_next <= 8'd254, clk, f_first)
  `MA_ASSERT_SVA(AuxLeft, r_frozen == f_frozen && (f_triggered || f_after == 0) && (!f_triggered || (f_after <= f_keep && f_keep >= 8'd63 &&
                 r_left == f_keep - f_after)) && (f_on || (!f_triggered && !f_wrapped && f_next == 0 && f_nibbles == 0)),
                 clk, f_first)
  `MA_ASSERT_SVA(AuxDump, !r_dumping || (f_asked && !f_on), clk, f_first)
  `MA_ASSERT_SVA(AuxFill, (f_on || ((r_shift ^ f_shift) & ~(16'hFFFF << f_bits)) == '0) && f_bits <= 5'd16 &&
                 (f_on || r_dumping || {r_wrapped, r_next} == f_stored) && (!r_dumping || (f_stored == 0 && !f_filling && !r_wrapped)) &&
                 f_stored <= 9'd256, clk, f_first)

  // ---- Can it happen at all? ----
`ifdef COVER_FULL
  // Far away, so the pins are led: they change on every clock.
  always @(posedge clk) begin
    assume (rst_n == !f_first && run && !dump && !dump_tick && !stop_dump && !fill && !fill_we && !host_bit);
    assume ({fab_strobe, fab_trigger, fab_data} == '0);
    assume (cfg[6:0] == 7'b1_0000_1_0);  // raw, trigger on a rising edge of pin 0
    assume (pins == (f_first ? 8'h00 : ~$past(pins)));
    if (!f_first) assume (cfg[8:7] == $past(cfg[8:7]));
  end
  `MA_COVER_SVA(Wrapped, f_wrapped && f_entry, clk, f_first)
  `MA_COVER_SVA(FrozenAfter63, f_frozen && f_keep == 8'd63, clk, f_first)
  `MA_COVER_SVA(FrozenAfter127, f_frozen && f_keep == 8'd127, clk, f_first)
  `MA_COVER_SVA(FrozenAfter191, f_frozen && f_keep == 8'd191, clk, f_first)
  `MA_COVER_SVA(FrozenAfter254, f_frozen && f_keep == 8'd254, clk, f_first)
`else
  `MA_COVER_SVA(ChangesOnTwoClocksInARow, f_on && !cfg[0] && f_entry && $past(f_on && f_entry), clk, f_first)
  `MA_COVER_SVA(FabricEntry, f_on && cfg[0] && f_entry, clk, f_first)
  `MA_COVER_SVA(HeaderWritten, mem_we && !rst_n && f_triggered && f_next != 0, clk, f_first)
  `MA_COVER_SVA(HostFills, f_store && f_stored == 2, clk, f_first)
  `MA_COVER_SVA(MemoryRead, mem_re && sout && dump_tick, clk, f_first)
  logic f_recorded;
  // verilator lint_off PROCASSINIT
  initial f_recorded = 1'b0;
  // verilator lint_on PROCASSINIT
  always @(posedge clk) if (mem_we && !rst_n) f_recorded <= 1'b1;
  `MA_COVER_SVA(ReadAfterARecording, mem_re && f_recorded, clk, f_first)
`endif
endmodule : recorder_checker

bind recorder_fv recorder_checker u_rec_chk (
    .clk, .rst_n, .run, .cfg, .pins, .fab_strobe, .fab_trigger, .fab_data, .dump, .dump_tick, .stop_dump,
    .fill, .fill_we, .host_bit,
    .sout, .mem_addr, .mem_wdata, .mem_we, .mem_re,
    .r_pins_meta(watch.r.pins_meta), .r_pins(watch.r.pins), .r_prior(watch.r.prior), .r_next(rec.r.next), .r_left(rec.r.left),
    .r_strobe(rec.r.strobe), .r_trigger(watch.r.trigger), .r_active(rec.r.active), .r_wrapped(rec.r.wrapped),
    .r_triggered(rec.r.triggered), .r_frozen(rec.r.frozen), .r_dumping(rec.r.dumping), .r_count(rec.r.count),
    .r_shift({rec.r.nibbles, rec.r.data})
);
