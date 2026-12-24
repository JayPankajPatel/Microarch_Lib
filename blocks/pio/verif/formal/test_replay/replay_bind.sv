// Formal rules for the player (rtl/replay.sv with rtl/pin_watch.sv, see replay_fv.sv). The source is ADR 0043; the pin rules are ADR 0040's.
//
// Assumed: reset at the first clock edge; what the chip guarantees and test_tt_top proves (the settings stand
// still from `enable` to the reset, and once it falls it stays low until then); and that the
// memory gives the same content every time a word is read (nobody writes it during a replay).
//
// f_word is any entry's address and f_entry that entry. Both are free but never change, so what is
// proven for them holds for every entry. f_n counts plain clocks; AuxTime ties the player's
// floating-point age to it, so waits of 507,904 clocks are covered without running them.

`include "ma_sva.svh"

module replay_checker (
    input logic        clk,
    input logic        rst_n,
    input logic        enable, run, loop, open_drain,
    input logic [6:1]  cfg,
    input logic [7:0]  pins,
    input logic        fab_trigger,
    input logic [7:0]  mask, pin_out, pin_oe,
    input logic [7:0]  mem_addr,
    input logic        mem_re,
    input logic [15:0] mem_rdata,
    input logic        play,        // an entry goes to the pins at the next clock edge
    // internals, for the induction only
    input logic [7:0]  r_pins_meta, r_pins, r_prior, r_last, r_index, r_age, r_levels,
    input logic        r_trigger, r_asked, r_ready, r_here, r_over, r_primed, r_started, r_driving,
    input logic [13:0] r_part
);
  function automatic logic [19:0] clocks(input logic [7:0] code);
    clocks = code[7:4] == 0 ? 20'(code[3:0]) : 20'({1'b1, code[3:0]}) << (code[7:4] - 4'd1);
  endfunction

  // verilator lint_off PROCASSINIT
  logic f_first = 1'b1;  // initializer = formal initial state
  // verilator lint_on PROCASSINIT
  always @(posedge clk) f_first <= 1'b0;
  always @(posedge clk) if (f_first) assume (!rst_n);

  // ---- The surroundings ----
  logic f_was_on;  // enable has been high since the reset
  always_ff @(posedge clk)
    if (!rst_n) f_was_on <= 1'b0;
    else if (enable) f_was_on <= 1'b1;
  always @(posedge clk) if (!f_first) begin
    if ($past(rst_n) && f_was_on && !$past(enable)) assume (!enable);
    if ($past(rst_n) && ($past(enable) || f_was_on)) assume ({loop, open_drain, cfg} == $past({loop, open_drain, cfg}));
    assume (enable || !run);
  end

  logic [7:0]  f_word;
  logic [15:0] f_entry;
  always @(posedge clk) begin f_word <= f_word; f_entry <= f_entry; end
  always @(posedge clk) if (f_first) assume (f_word != 8'd255);
  logic       f_read;  // the word at f_from is on mem_rdata
  logic [7:0] f_from;
  always_ff @(posedge clk) begin f_read <= mem_re && rst_n; f_from <= mem_addr; end
  always @(posedge clk) if (!f_first && f_read) begin
    if (f_from == f_word) assume (mem_rdata == f_entry);
    if ($past(f_read) && f_from == $past(f_from)) assume (mem_rdata == $past(mem_rdata));
  end

  // ---- What should happen ----
  logic [2:0]  f_on;      // clocks with enable, up to 7
  logic [7:0]  f_p1, f_p2, f_p3;
  logic        f_t1;
  logic        f_header;  // read
  logic [7:0]  f_mask, f_last;
  logic        f_started;
  logic [8:0]  f_k;       // the entry to play next; f_last + 1: none is left
  logic        f_any;     // one has been played
  logic        f_round;   // entry 0 has been played again
  logic [19:0] f_n;       // clocks since the last entry, or since the start; stops at the longest wait

  wire [7:0] f_moved = cfg[6] ? f_p2 & ~f_p3 : f_p3 & ~f_p2;
  wire f_event = !cfg[1] || (cfg[5] ? f_t1 : f_moved[cfg[4:2]]);
  wire f_going = f_started || (run && f_on >= 3'd4 && f_event);
  wire f_over = f_header && f_k == 9'(f_last) + 9'd1;
  // Time 0: at once for entry 0. Later entries always see f_n >= 1.
  wire f_due = f_n >= clocks(f_entry[15:8]);
  wire f_mine = f_k == 9'(f_word);
  function automatic logic [8:0] after(input logic [8:0] k);
    after = loop && k == 9'(f_last) ? 9'd0 : k + 9'd1;
  endfunction

  always_ff @(posedge clk)
    if (!rst_n) begin
      {f_on, f_p1, f_p2, f_p3, f_t1, f_header, f_mask, f_last} <= '0;
      {f_started, f_k, f_any, f_round, f_n} <= '0;
    end else begin
      if (enable && f_on != '1) f_on <= f_on + 3'd1;
      f_p1 <= pins; f_p2 <= f_p1; f_p3 <= f_p2; f_t1 <= fab_trigger;
      if (f_read && f_from == 8'd255) begin
        f_header <= 1'b1;
        f_mask <= mem_rdata[15:8];
        f_last <= mem_rdata[7:0] == 8'd255 ? 8'd254 : mem_rdata[7:0];
      end
      if (f_going) begin
        f_started <= 1'b1;
        if (f_n != 20'd507904) f_n <= f_n + 20'd1;
      end
      if (play) begin
        f_n <= 20'd1;
        f_k <= after(f_k);
        f_any <= 1'b1;
        if (f_any && f_k == 0) f_round <= 1'b1;
      end
    end

  // ---- 1. Every entry exactly clocks(time) after the one before ----
  `MA_ASSERT_SVA(NeverEarly, !(play && f_mine) || f_due, clk, f_first)
  `MA_ASSERT_SVA(NeverLate, !(enable && rst_n && f_going && f_mine && !f_over && f_due) || play, clk, f_first)
  // ... and with it, not a clock later: f_n has not gone past the time (0 counts as 1 after entry 0).
  `MA_ASSERT_SVA(ExactlyOnTime, !(play && f_mine) || f_n == clocks(f_entry[15:8]) ||
                 (f_entry[15:8] == 0 && f_any && f_n == 1), clk, f_first)

  // ---- 2. In order, never word 255, and the end ----
  `MA_ASSERT_SVA(PlaysOnlyEntries, !play || (f_header && !f_over && f_k <= 9'(f_last) && f_last <= 8'd254), clk, f_first)
  `MA_ASSERT_SVA(HeaderReadFirstAndOnce, !mem_re || !rst_n || (mem_addr == 8'd255) == (f_on == 0), clk, f_first)
  `MA_ASSERT_SVA(HoldsBetweenEntriesAndAtTheEnd, f_first || !$past(rst_n && enable && !play && f_any) ||
                 (pin_oe == $past(pin_oe) && pin_out == $past(pin_out)), clk, f_first)

  // ---- 3. What an entry does to the pins ----
  `MA_ASSERT_SVA(PushPull, f_first || !$past(rst_n && enable && play && f_mine && !open_drain) ||
                 (pin_oe == f_mask && pin_out == f_entry[7:0]), clk, f_first)
  `MA_ASSERT_SVA(OpenDrain, f_first || !$past(rst_n && enable && play && f_mine && open_drain) ||
                 (pin_oe == (f_mask & ~f_entry[7:0]) && pin_out == '0), clk, f_first)
  `MA_ASSERT_SVA(OpenDrainNeverHigh, !(open_drain && enable) || pin_out == '0, clk, f_first)
  `MA_ASSERT_SVA(OnlyMaskedPins, (pin_oe & ~f_mask) == '0 && mask == f_mask, clk, f_first)

  // ---- 4. An enable never changes together with its value (ADR 0040) ----
  `MA_ASSERT_SVA(LevelBeforeEnable, f_first || !$past(rst_n) || (pin_oe & ~$past(pin_oe) & (pin_out ^ $past(pin_out))) == '0,
                 clk, f_first)
  `MA_ASSERT_SVA(EnableGoesOffAlone, f_first || !$past(rst_n && !enable) ||
                 (pin_oe == '0 && pin_out == $past(pin_out)), clk, f_first)

  // ---- 5. The start: not before the trigger, and then at once ----
  `MA_ASSERT_SVA(NothingBeforeTheStart, (f_started || pin_oe == '0) && (!play || f_going), clk, f_first)
  // The other direction: entry 0 with time 0 plays in the very clock in which the trigger is seen,
  // two clocks after the first edge that samples the pin's new level, one for fab_trigger.
  `MA_ASSERT_SVA(StartsAtOnce, !(enable && rst_n && f_going && !f_any && f_word == 0 && f_entry[15:8] == 0) || play,
                 clk, f_first)

  // ---- How the registers correspond (makes the proof inductive) ----
  wire f_dead = f_on != 0 && !enable;  // until the reset nothing matters but the pins
  logic [13:0] f_step;
  always_comb f_step = r_age[7:4] <= 4'd1 ? 14'd0 : (14'd1 << (r_age[7:4] - 4'd1)) - 14'd1;
  `MA_ASSERT_SVA(AuxTime, f_n == clocks(r_age) + 20'(r_part) && r_part <= f_step && (r_age != 8'hFF || r_part == 0),
                 clk, f_first)
  `MA_ASSERT_SVA(AuxPins, r_pins_meta == f_p1 && r_pins == f_p2 && r_prior == f_p3 && r_trigger == f_t1, clk, f_first)
  `MA_ASSERT_SVA(AuxStart, r_started == f_started && (f_started || (f_n == 0 && f_k == 0 && !f_any)) &&
                 (f_n != 0 || !f_any) && (!f_started || f_on >= 4), clk, f_first)
  `MA_ASSERT_SVA(AuxHeader, r_asked == (f_on != 0) && r_ready == f_header && r_last == f_last && f_last != 8'd255 &&
                 f_header == (f_on >= 2) && (f_on != 1 || (f_read && f_from == 8'd255)) && r_here == (f_on >= 3),
                 clk, f_first || f_dead)
  `MA_ASSERT_SVA(AuxWasOn, f_was_on == (f_on != 0), clk, f_first)
  // The memory's output is the entry to play next, in every clock.
  `MA_ASSERT_SVA(AuxHere, f_dead || f_on < 3 || f_over || (f_read && f_from == f_k[7:0]), clk, f_first)
  `MA_ASSERT_SVA(AuxIndex, f_dead || (f_on < 2 ? f_k == 0 && r_index == 0 && !r_over :
                 f_k <= 9'(f_last) + 9'd1 && r_over == f_over && r_index == (f_over ? 8'd0 : f_k[7:0])), clk, f_first)
  `MA_ASSERT_SVA(AuxPrimed, f_dead || r_primed == (f_on >= 4), clk, f_first)
  `MA_ASSERT_SVA(AuxPrimedLevels, f_dead || f_any || f_on < 4 || r_levels == mem_rdata[7:0], clk, f_first)
  `MA_ASSERT_SVA(AuxDriven, r_driving == (f_any && ($past(enable) || r_driving)) && (!r_driving || f_any), clk, f_first || f_dead)
  `MA_ASSERT_SVA(AuxOff, enable || f_on == 0 || $past(enable) || !r_driving, clk, f_first || !$past(rst_n))
  `MA_ASSERT_SVA(AuxQuiet, f_on >= 4 || (r_levels == '0 && !r_driving), clk, f_first)

  // ---- Can it happen at all? ----
`ifdef COVER_FULL
  // 255 entries, one per clock: too far for a free search, so the memory is led.
  always @(posedge clk) begin
    assume (rst_n == !f_first && enable == !f_first && run == (f_on == '1) && !open_drain && cfg == '0);
    assume (pins == '0 && !fab_trigger);
`ifdef COVER_STOP
    assume (!loop);
`else
    assume (loop);
`endif
    assume (f_word == 8'd254 && f_entry == 16'h01FE);
    if (f_read) assume (mem_rdata == (f_from == 8'd255 ? 16'hFFFE : {8'h01, f_from}));
  end
  `MA_COVER_SVA(LastEntry254, f_any && f_k == 9'd254 && play, clk, f_first)
`ifdef COVER_STOP
  `MA_COVER_SVA(StoppedAfter254, f_over && f_last == 8'd254 && $past(f_over), clk, f_first)
`else
  `MA_COVER_SVA(RoundAfter254, f_round && f_k == 9'd2, clk, f_first)
`endif
`elsif COVER_WAIT
  // Two entries, 34 clocks apart, over and over.
  always @(posedge clk) begin
    assume (rst_n == !f_first && enable == !f_first && run == (f_on == '1) && !open_drain && !cfg[1] && loop);
    if (f_read) assume (mem_rdata == (f_from == 8'd255 ? 16'hFF01 : {8'h21, f_from}));
  end
  `MA_COVER_SVA(LongWait, play && f_any && f_mine && f_entry[15:8] == 8'h21 && f_n == 34, clk, f_first)
`else
  logic [7:0] f_low;  // pins that were driven low with open drain
  always_ff @(posedge clk) f_low <= !rst_n ? '0 : f_low | (open_drain ? pin_oe : '0);
  `MA_COVER_SVA(TwoInARow, play && f_any && $past(play), clk, f_first)
  `MA_COVER_SVA(TimeZeroLater, play && f_any && f_k != 0 && f_mine && f_entry[15:8] == 0, clk, f_first)
  `MA_COVER_SVA(SingleEntryEnds, f_over && f_last == 0 && $past(f_over) && pin_oe != 0, clk, f_first)
  `MA_COVER_SVA(SingleEntryLoops, loop && f_round && f_last == 0, clk, f_first)
  `MA_COVER_SVA(SecondRound, f_round && f_last == 2 && f_k == 1, clk, f_first)
  `MA_COVER_SVA(PulledLowThenReleased, open_drain && enable && f_low[0] && !pin_oe[0] && f_mask == 8'h01 && f_any, clk, f_first)
  `MA_COVER_SVA(FirstEnable, pin_oe == 8'hFF && $past(pin_oe == '0) && pin_out == 8'hA5, clk, f_first)
  `MA_COVER_SVA(OffWhileHigh, f_any && pin_oe == '0 && $past(pin_oe[0] && pin_out[0] && !enable) && rst_n, clk, f_first)
  `MA_COVER_SVA(StartedByAPin, play && !f_any && cfg[1] && !cfg[5] && f_on == '1 && $past(run, 3), clk, f_first)
  `MA_COVER_SVA(StartedByTheDesign, play && !f_any && cfg[1] && cfg[5] && f_on == '1 && $past(run, 3), clk, f_first)
`endif
endmodule : replay_checker

bind replay_fv replay_checker u_play_chk (
    .clk, .rst_n, .enable, .run, .loop, .open_drain, .cfg, .pins, .fab_trigger, .mask, .pin_out, .pin_oe,
    .mem_addr, .mem_re, .mem_rdata, .play(player.play),
    .r_pins_meta(watch.r.pins_meta), .r_pins(watch.r.pins), .r_prior(watch.r.prior), .r_trigger(watch.r.trigger),
    .r_age(watch.r.age), .r_part(watch.r.part), .r_last(player.r.last), .r_index(player.r.index), .r_levels(player.r.levels),
    .r_asked(player.r.asked), .r_ready(player.r.ready), .r_here(player.r.here), .r_over(player.r.over),
    .r_primed(player.r.primed), .r_started(player.r.started), .r_driving(player.r.driving)
);
