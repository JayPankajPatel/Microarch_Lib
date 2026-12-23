// Formal rules for the whole chip (tt_top/tt_um_jaypankajpatel_pio_fabric.v), seen from its pins and from
// the fabric's inputs. The fabric is replaced by efpga_free.v, whose outputs are free: the
// rules hold for every bitstream and every user design. The only assumption is that rst_n is
// low at the first clock edge. The recorder's memory is free as well (recorder_ram_free.v).
// The clock counts are those of the timing diagrams
// blocks/pio/docs/waveforms/chip_{reset,load,start}. See ADR 0032, 0033 and 0035.

`include "ma_sva.svh"

module tt_top_checker (
    input logic         clk,
    input logic         rst_n,
    input logic [7:0]   ui_in,
    input logic [7:0]   uo_out,
    input logic [7:0]   uio_out,
    input logic [7:0]   uio_oe,
    input logic         done,
    input logic         synced,
    input logic [7:0]   pad_out,       // fabric -> chip
    input logic [7:0]   pin_out,
    input logic [7:0]   pin_oe,
    input logic [7:0]   pad_in,        // chip -> fabric
    input logic [119:0] frame_strobe,
    input logic [119:0] frame_strobe_pins,
    input logic [127:0] frame_data_pins,
    input logic [63:0]  frame_data,
    input logic [2:0]   loader_pins,   // CS_n, SCK, MOSI as the loader gets them
    input logic         read_word,     // the loader has just taken the word FAB0FABD
    input logic [7:0]   uio_in,
    input logic [13:0]  recorder_pins, // trigger, strobe, data, pins as the recorder gets them
    // internals, for the induction only
    input logic [1:0]   rst_s,
    input logic [4:0]   hold,
    input logic         dumping,
    input logic         recording,
    input logic [1:0]   cs_s
);
  // verilator lint_off PROCASSINIT
  logic [2:0] f_age = '0;  // clock edges so far, up to 7; initializer = formal initial state
  logic [2:0] f_rst = '0;  // rst_n at the last three clock edges, [0] the latest
  // verilator lint_on PROCASSINIT
  always @(posedge clk) begin
    if (f_age != '1) f_age <= f_age + 1'b1;
    f_rst <= {f_rst[1:0], rst_n};
  end
  always @(posedge clk) if (f_age == 0) assume (!rst_n);

  logic [4:0] f_since;  // clocks since loading completed, up to 31
  always_ff @(posedge clk)
    if (!done) f_since <= '0;
    else if (f_since != '1) f_since <= f_since + 1'b1;

  logic f_reading;  // since the read word, until CS_n rises, a header comes, or reset
  logic [2:0] f_cs;  // CS_n at the last three clock edges
  always_ff @(posedge clk) begin
    f_cs <= {f_cs[1:0], ui_in[5]};
    if (!f_rst[1] || f_age < 2) f_reading <= 1'b0;
    else if (read_word) f_reading <= 1'b1;
    else if (f_cs[1] || synced) f_reading <= 1'b0;
  end

  wire all_off = uio_oe == '0 && uo_out == '0;  // a pin is off when its enable is

  // ---- Outputs (diagrams chip_reset and chip_load) ----
  // Before the end word the chip drives nothing, whatever the fabric does.
  `MA_ASSERT_SVA(PinsOffUntilLoaded, f_age == 0 || done || uio_oe == '0, clk, 1'b0)
  // The exception is uo_out[1], which sends the recording while a read is on.
  `MA_ASSERT_SVA(PadsLowUntilLoaded, f_age == 0 || done ||
                 (uo_out[7:2] == '0 && uo_out[0] == (synced && f_rst[1:0] == 2'b11) && (!uo_out[1] || f_reading)),
                 clk, 1'b0)
  // Reset turns every output off at the first clock edge, and does nothing before it.
  `MA_ASSERT_SVA(OffAtTheResetEdge, f_age == 0 || f_rst[0] || all_off, clk, 1'b0)
  // Once loaded, the outputs are the design's: also while rst_n is already low but the
  // clock edge has not come yet.
  `MA_ASSERT_SVA(OutputsAreTheDesigns, !(done && f_rst[1:0] == 2'b11) ||
                 (uo_out == pad_out && uio_out == pin_out && uio_oe == pin_oe), clk, 1'b0)

  // ---- Reading the recorder's memory ----
  // Within three clock edges of CS_n going high the chip has stopped sending.
  `MA_ASSERT_SVA(ReadEndsWithCsN, f_age < 5 || done || f_cs != 3'b111 || !uo_out[1], clk, 1'b0)
  // A read is no load: nothing is written and nothing becomes active.
  `MA_ASSERT_SVA(ReadLeavesTheFabricAlone, f_age < 4 || !f_reading || (frame_strobe_pins == '0 && !done), clk, 1'b0)
  // The recorder listens to the PIO pins and to the design's pads 0 to 5.
  `MA_ASSERT_SVA(RecorderWired, recorder_pins == {pad_out[5:0], uio_in}, clk, 1'b0)

  // The chip never touches a pin's value, only its enable. If both went off together, a high
  // pin could pulse low (ADR 0040).
  `MA_ASSERT_SVA(PinValuesAreTheDesigns, uio_out == pin_out, clk, 1'b0)

  // ---- Loaded or not (chip_reset) ----
  // The loader clears two clocks after the outputs, and nothing else clears it.
  `MA_ASSERT_SVA(ResetUnloads, f_age < 3 || f_rst[2] || !done, clk, 1'b0)
  `MA_ASSERT_SVA(OnlyResetUnloads, !(f_rst[2] && $past(done)) || done, clk, 1'b0)
  // Outputs need rst_n high at two edges in a row. After a reset of a single edge the loader
  // has cleared by then (ResetUnloads), so the old design never comes back on.
  `MA_ASSERT_SVA(OffForTwoClocks, f_age == 0 || f_rst[1:0] == 2'b11 || all_off, clk, 1'b0)

  // ---- The design's own reset, pad 0 (chip_start) ----
  // Fabric flip-flops have no start value: tinytapeout.com/hdl/fpga_vs_asic, "Reset".
  `MA_ASSERT_SVA(DesignInResetUntilLoaded, done || !pad_in[0], clk, 1'b0)
  `MA_ASSERT_SVA(DesignInResetFor16Clocks, f_age < 4 || !done || f_since >= 16 || !pad_in[0], clk, 1'b0)
  `MA_ASSERT_SVA(ThenPad0IsTheUsers, f_age < 4 || !(done && f_since >= 16) || pad_in[0] == ui_in[0], clk, 1'b0)
  `MA_ASSERT_SVA(OtherPadsPassThrough, pad_in[7:1] == ui_in[7:1], clk, 1'b0)

  // ---- The configuration ----
  `MA_ASSERT_SVA(ConfigurationSealed, f_age < 3 || !done || frame_strobe_pins == '0, clk, 1'b0)
  `MA_ASSERT_SVA(NoWriteInReset, f_age < 3 || f_rst[2] || frame_strobe_pins == '0, clk, 1'b0)
  // The loader listens to the documented pins: CS_n, SCK, MOSI on ui_in[5], [6], [7].
  `MA_ASSERT_SVA(LoaderPinsWired, loader_pins == {ui_in[5], ui_in[6], ui_in[7]}, clk, 1'b0)
  // Every row and column of the fabric gets its own bits; the outer rows hold no configuration.
  `MA_ASSERT_SVA(ConfigurationWired, frame_data_pins[95:32] == frame_data && frame_strobe_pins == frame_strobe,
                 clk, 1'b0)

  // ---- How the registers correspond (makes the proof inductive) ----
  `MA_ASSERT_SVA(AuxSync, (f_age == 0 || rst_s[0] == f_rst[0]) && (f_age < 2 || rst_s[1] == f_rst[1]), clk, 1'b0)
  `MA_ASSERT_SVA(AuxHold, f_age < 4 || !done || hold == (f_since > 16 ? 5'd16 : f_since), clk, 1'b0)

  `MA_ASSERT_SVA(AuxCs, (f_age < 1 || cs_s[0] == f_cs[0]) && (f_age < 2 || cs_s[1] == f_cs[1]), clk, 1'b0)
  `MA_ASSERT_SVA(AuxReading, f_age < 3 || !dumping || (f_reading && !recording), clk, 1'b0)
  `MA_ASSERT_SVA(AuxRecording, f_age < 3 || !recording || done, clk, 1'b0)
  `MA_ASSERT_SVA(AuxNotLoading, f_age < 4 || !f_reading || !done, clk, 1'b0)

  // ---- Can it happen at all? ----
  logic [1:0] f_loads;  // times loaded since the start
  logic       f_done_old;
  // verilator lint_off PROCASSINIT
  initial begin f_loads = '0; f_done_old = 1'b1; end
  // verilator lint_on PROCASSINIT
  always @(posedge clk) begin
    f_done_old <= done;
    if (f_age >= 3 && done && !f_done_old && f_loads != '1) f_loads <= f_loads + 1'b1;
  end
`ifdef COVER_RELOAD
  // Two loads are 340 clocks, too far for a free search: the pins send the header and the end
  // word, reset the chip for one clock edge, and send them again.
  localparam logic [63:0] STREAM = {32'hFAB0_FAB1, 32'h0010_0000};
  // verilator lint_off PROCASSINIT
  logic [7:0] f_t = '0;
  // verilator lint_on PROCASSINIT
  always @(posedge clk) f_t <= (f_t == 8'd169) ? 8'd0 : f_t + 8'd1;
  wire [7:0] f_bit = (f_t - 8'd8) >> 1;
  wire       f_send = f_t >= 8 && f_bit < 64;
  always @(posedge clk) begin
    assume (rst_n == (f_t != 0));
    assume (ui_in[4:0] == 5'd1);
    assume (ui_in[5] == !f_send);
    assume (ui_in[6] == (f_send && f_t[0]));
    assume (ui_in[7] == (f_send && STREAM[6'd63-f_bit[5:0]]));
  end
  `MA_COVER_SVA(DesignReleased, f_loads == 1 && done && pad_in[0], clk, 1'b0)
  `MA_COVER_SVA(PinHighAndPinLow, f_loads == 1 && uio_oe[1:0] == 2'b11 && uio_out[1:0] == 2'b01, clk, 1'b0)
  `MA_COVER_SVA(HighPinReleasedByReset, f_loads == 1 && !f_rst[0] && $past(uio_oe[0] && uio_out[0]) &&
                !uio_oe[0] && uio_out[0], clk, 1'b0)
  `MA_COVER_SVA(LoadedAgainAfterReset, f_loads == 2 && done && pad_in[0], clk, 1'b0)
`endif
`ifdef COVER_READ
  // The same for a read: the read word, six bits of the memory, CS_n high in the middle of
  // the read, then a load. After it the design's outputs switch while the recorder runs.
  localparam logic [31:0] ASK = 32'hFAB0_FABD;
  localparam logic [63:0] LOAD = {32'hFAB0_FAB1, 32'h0010_0000};
  // verilator lint_off PROCASSINIT
  logic [8:0] f_u = '0;
  logic f_sent_one = 1'b0, f_cut = 1'b0;
  // verilator lint_on PROCASSINIT
  always @(posedge clk) begin
    f_u <= f_u + 9'd1;
    // After the read word only: registers may start with any value before the first reset.
    if (f_u > 9'd72 && f_reading && uo_out[1] && !done) f_sent_one <= 1'b1;
    if (f_sent_one && f_cs == '1 && !uo_out[1]) f_cut <= 1'b1;
  end
  wire [8:0] f_ask_bit = (f_u - 9'd8) >> 1, f_load_bit = (f_u - 9'd100) >> 1;
  wire f_ask = f_u >= 8 && f_ask_bit < 38, f_load = f_u >= 100 && f_load_bit < 64;
  always @(posedge clk) begin
    assume (rst_n == (f_u != 0));
    assume (ui_in[4:0] == 5'd1);
    assume (ui_in[5] == !(f_ask || f_load));
    assume (ui_in[6] == ((f_ask || f_load) && f_u[0]));
    assume (ui_in[7] == ((f_ask && f_ask_bit < 32 && ASK[5'd31-f_ask_bit[4:0]]) ||
                         (f_load && LOAD[6'd63-f_load_bit[5:0]])));
  end
  `MA_COVER_SVA(ReadSendsAOne, f_sent_one, clk, 1'b0)
  `MA_COVER_SVA(ReadCutShort, f_cut && !done, clk, 1'b0)
  `MA_COVER_SVA(LoadsAfterARead, f_cut && done && pad_in[0], clk, 1'b0)
  `MA_COVER_SVA(RecordsWhileOutputsSwitch, f_cut && recording && uio_oe[0] && uio_out[0] != $past(uio_out[0]) &&
                $past(uio_oe[0] && recording), clk, 1'b0)
`endif
endmodule : tt_top_checker

bind tt_um_jaypankajpatel_pio_fabric tt_top_checker u_chip_chk (
    .clk(clk), .rst_n(rst_n), .ui_in(ui_in), .uo_out(uo_out), .uio_out(uio_out),
    .uio_oe(uio_oe), .done(done), .synced(synced), .pad_out(pad_out), .pin_out(pin_out),
    .pin_oe(pin_oe), .pad_in(pad_in), .frame_strobe(frame_strobe),
    .frame_strobe_pins(fabric.FrameStrobe), .frame_data_pins(fabric.FrameData),
    .frame_data(frame_data), .loader_pins({loader.cs_n, loader.sck, loader.mosi}), .rst_s(rst_s), .hold(hold),
    .read_word(dump), .uio_in(uio_in),
    .recorder_pins({recorder.fab_trigger, recorder.fab_strobe, recorder.fab_data, recorder.pins}),
    .dumping(recorder.r.dumping), .recording(recorder.r.active), .cs_s(loader.cs_s)
);
