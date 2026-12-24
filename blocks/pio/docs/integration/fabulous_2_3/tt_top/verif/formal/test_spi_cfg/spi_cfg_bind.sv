// Formal rules for the bitstream loader (tt_top/spi_cfg.sv). The pins are free and nothing
// is assumed: after the first reset every rule holds for any traffic and any bitstream.
//
// The reference is FABulous's own configuration logic (../fabulous/, unchanged). Only the
// part that turns pins into 32-bit words is ours: SPI mode 0, MSB first (Motorola SPI Block
// User Guide V02.07, section 4.4.2 and figure 4-2), behind two flip-flops per pin.
// See docs/adr/0025, 0032, 0035 and, for the word that fills the recorder's memory, 0043.

`include "ma_sva.svh"

module spi_cfg_ref #(
    parameter int ROWS = 2,
    parameter int COLS = 6
) (
    input  logic                clk,
    input  logic                rst_n,
    input  logic                cs_n,
    input  logic                sck,
    input  logic                mosi,
    output logic                ended,        // end word seen
    output logic                started,      // header seen
    output logic [COLS*20-1:0]  want_strobe,
    output logic [ROWS*32-1:0]  want_data,
    output logic [31:0]         shift,
    output logic [5:0]          nbits,
    output logic                full,
    output logic                half,         // 16 more bits are in
    output logic                filling       // FAB0FABE was the last command, CS_n still low
);
  logic [2:0] p1, p2;
  logic       sck_old;
  always_ff @(posedge clk) begin
    p1 <= {cs_n, sck, mosi};
    p2 <= p1;
    sck_old <= p2[1];
  end
  wire rising = p2[1] && !sck_old && !p2[2] && !ended;

  always_ff @(posedge clk) begin
    full <= 1'b0;
    half <= 1'b0;
    if (rising) shift <= {shift[30:0], p2[0]};
    if (p2[2]) nbits <= '0;
    else if (rising) begin
      nbits <= (nbits == 6'd31) ? 6'd0 : nbits + 6'd1;
      full  <= (nbits == 6'd31);
      half  <= (nbits == 6'd31 || nbits == 6'd15);
    end
    if (!rst_n) begin full <= 1'b0; half <= 1'b0; nbits <= '0; end
  end
  // Ours (ADR 0043): from the word FAB0FABE until CS_n is high the pins carry data for the memory, and
  // FABULOUS's logic does not see any of it.
  always_ff @(posedge clk)
    if (!rst_n) filling <= 1'b0;
    else if (filling) filling <= !p2[2];
    else filling <= full && !started && shift == 32'hFAB0_FABE;

  logic [31:0] addr;
  logic        long_strobe;
  logic [4:0]  row_select;
  ConfigFSM #(.NumberOfRows(ROWS)) fsm (
      .CLK(clk), .reset_n(rst_n), .write_data(shift), .write_strobe(full && !filling), .fsm_reset(1'b0),
      .frame_address_register(addr), .long_frame_strobe(long_strobe), .row_select(row_select)
  );
  for (genvar i = 0; i < ROWS; i++) begin : gen_row
    Frame_Data_Reg #(.Row(5'(i + 1))) data_reg (
        .CLK(clk), .FrameData_I(shift), .FrameData_O(want_data[i*32+:32]), .RowSelect(row_select));
  end
  for (genvar c = 0; c < COLS; c++) begin : gen_col
    Frame_Select #(.Col(5'(c))) select (
        .FrameStrobe_I(addr[19:0]), .FrameStrobe_O(want_strobe[c*20+:20]),
        .FrameSelect(addr[31:27]), .FrameStrobe(long_strobe));
  end

  // Ours (ADR 0032): FABulous would accept another header after the end word (ConfigFSM.v
  // line 58); this loader stays loaded, and stops listening, until reset.
  always_ff @(posedge clk)
    if (!rst_n) ended <= 1'b0;
    else if (full && fsm.state == 2'd1 && shift[20]) ended <= 1'b1;
  assign started = ended || fsm.state != 2'd0;
endmodule : spi_cfg_ref

module spi_cfg_checker #(
    parameter int ROWS = 2,
    parameter int COLS = 6
) (
    input logic                clk,
    input logic                rst_n,
    input logic                cs_n,
    input logic                sck,
    input logic                mosi,
    input logic                done,
    input logic                synced,
    input logic                dump,
    input logic [18:0]         settings,
    input logic                fill, fill_we,
    input logic                tick, host_bit,
    input logic [ROWS*32-1:0]  frame_data,
    input logic [COLS*20-1:0]  frame_strobe,
    // internals, for the induction only
    input logic [1:0]          state,
    input logic [4:0]          row,
    input logic [4:0]          bits,
    input logic                word,
    input logic                r_half,
    input logic                fire,
    input logic [1:0]          strobe,
    input logic                last,
    input logic [19:0]         far_n,
    input logic [31:0]         held_addr,
    input logic [2:0]          sck_s,
    input logic [1:0]          cs_s,
    input logic [1:0]          mosi_s
);
  // verilator lint_off PROCASSINIT
  logic f_first = 1'b1;  // initializer = formal initial state
  logic f_reset = 1'b0;  // there has been a clock edge with reset low
  // verilator lint_on PROCASSINIT
  always @(posedge clk) begin
    f_first <= 1'b0;
    if (!rst_n) f_reset <= 1'b1;
  end
  wire off = !rst_n || !f_reset;

  logic ended, started, full, half, filling;
  logic [31:0] shift;
  logic [5:0] nbits;
  logic [COLS*20-1:0] want_strobe;
  logic [ROWS*32-1:0] want_data;
  spi_cfg_ref #(.ROWS(ROWS), .COLS(COLS)) ref_i (.*);
  // The reference's input flip-flops start like the design's, whatever those hold. This
  // chooses the start of the reference and does not limit the design.
  wire pins_agree = sck_s == {ref_i.sck_old, ref_i.p2[1], ref_i.p1[1]} &&
                    cs_s == {ref_i.p2[2], ref_i.p1[2]} && mosi_s == {ref_i.p2[0], ref_i.p1[0]};
  always @(posedge clk) if (f_first) assume (pins_agree);

  logic [1:0] f_on;  // was a strobe on, one and two clocks ago
  always_ff @(posedge clk) f_on <= rst_n ? {f_on[0], frame_strobe != '0} : 2'b00;

  // ---- What the fabric and the user see ----
  // 1. Same strobes as FABulous, on every clock (ConfigFSM.v 57-72, 94-103; Frame_Select.v 15-18).
  `MA_ASSERT_SVA(StrobesAreFabulous, frame_strobe == want_strobe, clk, off)
  `MA_ASSERT_SVA(StrobeIsTwoClocks, (f_on != 2'b01 || !$past(frame_strobe != '0) || frame_strobe != '0) &&
                 (f_on != 2'b11 || frame_strobe == '0), clk, !f_reset)
  // 2. Same data whenever it is written (ConfigFSM.v 63-72, Frame_Data_Reg.v 14-16).
  `MA_ASSERT_SVA(DataIsFabulous, frame_strobe == '0 || frame_data == want_data, clk, off)
  // 3. Steady one clock before, during and one clock after the strobe: the latches' setup and
  // hold (IHP sg13cmos5l datasheet, slow corner, dlhq_1).
  `MA_ASSERT_SVA(DataSteadyBeforeAndDuringStrobe,
                 frame_strobe == '0 || frame_data == $past(frame_data), clk, off)
  `MA_ASSERT_SVA(DataSteadyAfterStrobe, !f_on[0] || frame_data == $past(frame_data), clk, off)
  // 4, 5. End word: bit 20 (ConfigFSM.v 58). Header: FAB0FAB1 (ConfigFSM.v 25, 51).
  `MA_ASSERT_SVA(DoneMeansEndWord, done == ended, clk, off)
  `MA_ASSERT_SVA(SyncedMeansHeader, synced == started, clk, off)
  // Ours (recorder.sv): FAB0FABD before the header asks for the recorder's memory, and the
  // low bits of the end word are its settings.
  `MA_ASSERT_SVA(DumpMeansReadWord, dump == (full && !started && !filling && shift == 32'hFAB0_FABD), clk, off)
  logic [18:0] f_settings;
  always_ff @(posedge clk) if (full && !ended) f_settings <= shift[18:0];
  `MA_ASSERT_SVA(SettingsFromEndWord, !done || settings == f_settings, clk, off)
  // Ours, ADR 0043: after FAB0FABE every 16 bits are a word of the memory, until CS_n rises. An unfinished one
  // is not written. The recorder gets the bits one by one; which word they become is proven there (test_recorder).
  `MA_ASSERT_SVA(FillsEveryHalf, fill == filling && fill_we == (filling && half), clk, off)
  `MA_ASSERT_SVA(PassesEveryBit, tick == ref_i.rising && (!tick || host_bit == ref_i.p2[0]), clk, off)
  // It is no load: nothing is configured, no design starts, and the header is still to come.
  `MA_ASSERT_SVA(FillLeavesTheFabricAlone, !(fill || fill_we) || (!done && !synced && frame_strobe == '0 && !dump), clk, off)
  // 6, 7. Ours, ADR 0032: once loaded, the pins cannot change anything until reset.
  // Also in the clock in which rst_n goes low: reset does nothing before a clock edge (ADR 0035).
  `MA_ASSERT_SVA(DoneStays, f_first || !$past(rst_n && done) || done, clk, 1'b0)
  `MA_ASSERT_SVA(SyncedStays, f_first || !$past(rst_n && synced) || synced, clk, 1'b0)
  `MA_ASSERT_SVA(NoStrobeOnceDone, !done || frame_strobe == '0, clk, off)
  // 8. Ours, ADR 0035: from the clock edge after rst_n goes low, nothing is loaded or written.
  `MA_ASSERT_SVA(OffAfterResetEdge,
                 f_first || $past(rst_n) || (!done && !synced && frame_strobe == '0 && !fill && !fill_we), clk, 1'b0)

  // ---- Can it happen at all? ----
  // A rule about something that never happens proves nothing.
  logic [2:0] f_frames;  // frames written since reset, up to 7
  logic       f_paused;  // CS_n went high in the middle of a word
  always_ff @(posedge clk)
    if (!rst_n) begin f_frames <= '0; f_paused <= 1'b0; end
    else begin
      if (ref_i.fsm.frame_strobe && f_frames != '1) f_frames <= f_frames + 1'b1;
      if (cs_s[1] && bits != 0) f_paused <= 1'b1;
    end
`ifdef COVER_LOAD
  // A whole load is 330 clocks, too far for a free search. The pins send one fixed, short
  // bitstream instead: header, last frame of the last column, two rows, end word.
  localparam logic [159:0] STREAM = {32'hFAB0_FAB1, 5'(COLS - 1), 7'd0, 20'h80000,
                                     32'hDEAD_BEEF, 32'h1234_5678, 32'h0010_0000};
  // verilator lint_off PROCASSINIT
  logic [8:0] f_t = '0;
  // verilator lint_on PROCASSINIT
  always @(posedge clk) if (f_t != '1) f_t <= f_t + 1'b1;
  wire [8:0] f_bit = (f_t - 9'd4) >> 1;
  always @(posedge clk) begin
    assume (rst_n == (f_t != 0));
    assume (cs_n == (f_t < 4));
    assume (sck == (f_t >= 4 && f_bit < 160 && f_t[0]));
    assume (mosi == (f_t >= 4 && f_bit < 160 && STREAM[8'd159-f_bit[7:0]]));
  end
  `MA_COVER_SVA(HeaderSeen, synced && !done, clk, off)
  `MA_COVER_SVA(LastFrameOfLastColumnWritten, frame_strobe[COLS*20-1], clk, off)
  `MA_COVER_SVA(RowsDiffer, frame_strobe != '0 && frame_data == 64'hDEAD_BEEF_1234_5678, clk, off)
  `MA_COVER_SVA(LoadedAfterAFrame, done && f_frames == 1, clk, off)
`elsif COVER_FILL
  // The command, two words that look like a header and an end word, CS_n high, then a real header.
  localparam logic [95:0] FILL = {32'hFAB0_FABE, 32'hFAB0_FAB1, 32'h0010_0000};
  localparam logic [31:0] LOAD = 32'hFAB0_FAB1;
  // verilator lint_off PROCASSINIT
  logic [8:0] f_t = '0;
  logic f_wrote = 1'b0;
  logic [2:0] f_words = '0;
  // verilator lint_on PROCASSINIT
  always @(posedge clk) begin
    if (f_t != '1) f_t <= f_t + 1'b1;
    if (f_reset && fill_we) f_words <= f_words + 3'd1;
    if (f_reset && fill_we && f_words == 3'd3) f_wrote <= 1'b1;
  end
  wire [8:0] f_fill_bit = (f_t - 9'd4) >> 1, f_load_bit = (f_t - 9'd210) >> 1;
  wire f_fill = f_t >= 4 && f_fill_bit < 96, f_load = f_t >= 210 && f_load_bit < 32;
  always @(posedge clk) begin
    assume (rst_n == (f_t != 0));
    assume (cs_n == !(f_fill || f_load));
    assume (sck == ((f_fill || f_load) && f_t[0]));
    assume (mosi == ((f_fill && FILL[7'd95-f_fill_bit[6:0]]) || (f_load && LOAD[5'd31-f_load_bit[4:0]])));
  end
  `MA_COVER_SVA(FirstWordFilled, fill_we && f_words == 0 && shift[15:0] == 16'hFAB0, clk, off)
  `MA_COVER_SVA(HeaderAsData, fill_we && f_words == 1 && shift[15:0] == 16'hFAB1 && !synced, clk, off)
  `MA_COVER_SVA(FourWordsFilled, f_wrote, clk, off)
  `MA_COVER_SVA(LoadsAfterAFill, f_wrote && synced && !fill, clk, off)
`elsif COVER_RELOAD  // the chip's own covers, ../test_tt_top
`elsif COVER_MODES
`else
  `MA_COVER_SVA(PausedInsideAWord, f_paused, clk, off)
  `MA_COVER_SVA(WordComplete, word, clk, off)
`endif

  // ---- How design and reference correspond (makes the proof inductive) ----
  wire [1:0] fsm_state = ref_i.fsm.state;
  wire [4:0] fsm_row = ref_i.fsm.row_index;
  wire       writing = fire || strobe != 0;
  `MA_ASSERT_SVA(AuxPins, pins_agree, clk, f_first)
  `MA_ASSERT_SVA(AuxBits, nbits == {1'b0, bits} && full == word, clk, off)
  `MA_ASSERT_SVA(AuxFill, fill == filling && r_half == half && (!filling || (fsm_state == 0 && !ended)),
                 clk, off)
  // The bits of an unfinished word are in the register it is for, but for the last one, which waits.
  wire [5:0]  f_in = word ? 6'd32 : {1'b0, bits};
  wire [31:0] f_reg = state == 2'd2 ? frame_data[(int'(row) - 1)*32+:32] : held_addr;
  `MA_ASSERT_SVA(AuxShift, f_in == 0 || (last == shift[0] && ((f_reg ^ (shift >> 1)) & ~('1 << (f_in - 6'd1))) == '0),
                 clk, off)
  `MA_ASSERT_SVA(AuxFar, (state == 2'd2 || writing) ? far_n == ~held_addr[19:0] :
                 (f_in == 0 || ((far_n ^ ~held_addr[19:0]) & ~('1 << (f_in - 6'd1))) == '0), clk, off)
  // ConfigFSM's UNSYNCED, SYNC_HEADER, WRITE_FRAME_DATA are our HEADER, ADDR, DATA.
  `MA_ASSERT_SVA(AuxState, fsm_state != 2'd3 && state == (ended ? 2'd3 : fsm_state) && (!ended || fsm_state == 0),
                 clk, off)
  `MA_ASSERT_SVA(AuxRow, fsm_state == 2'd2 ? (row == fsm_row && row != 0 && int'(row) <= ROWS) : fsm_row == 0,
                 clk, off)
  `MA_ASSERT_SVA(AuxAddr, !(state == 2'd2 || writing) || held_addr == ref_i.addr, clk, off)
  for (genvar i = 0; i < ROWS; i++) begin : gen_row
    `MA_ASSERT_SVA(AuxRowData, !(writing || (state == 2'd2 && int'(row) <= i)) ||
                   frame_data[i*32+:32] == want_data[i*32+:32], clk, off)
  end
  `MA_ASSERT_SVA(AuxStrobe, fire == ref_i.fsm.frame_strobe && strobe[0] == ref_i.fsm.old_frame_strobe &&
                 (strobe != 0) == ref_i.long_strobe, clk, off)
  // A write is over long before the next word can be complete.
  `MA_ASSERT_SVA(AuxGap, (!fire || (bits == 0 && !word)) && (strobe == 0 || (bits <= 1 && !word)) &&
                 (!(word || (strobe[0] && bits == 1)) || sck_s[2]), clk, off)
  `MA_ASSERT_SVA(AuxOneWriteAtATime, $countones({fire, strobe}) <= 1 && (!writing || state == 2'd1), clk, off)
endmodule : spi_cfg_checker

bind spi_cfg spi_cfg_checker #(.ROWS(ROWS), .COLS(COLS)) u_chk (
    .clk(clk), .rst_n(rst_n), .cs_n(cs_n), .sck(sck), .mosi(mosi),
    .done(done), .synced(synced), .dump(dump), .settings(settings), .fill(fill), .fill_we(fill_we),
    .tick(tick), .host_bit(host_bit), .r_half(r.half), .frame_data(frame_data), .frame_strobe(frame_strobe),
    .state(r.state), .row(5'(r.row)), .bits(r.bits), .word(r.word), .fire(r.fire),
    .strobe(r.strobe), .last(last), .far_n(far_n), .held_addr(addr), .sck_s(sck_s), .cs_s(cs_s), .mosi_s(mosi_s)
);
