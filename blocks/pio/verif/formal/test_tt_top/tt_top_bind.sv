// Formal rules for the whole chip (tt_top/tt_um_pio_fabric.v), seen from its pins and from
// the fabric's inputs. The fabric is replaced by efpga_free.v, whose outputs are free: the
// rules hold for every bitstream and every user design. The only assumption is that rst_n is
// low at the first clock edge. The clock counts are those of the timing diagrams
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
    // internals, for the induction only
    input logic [1:0]   rst_s,
    input logic [4:0]   hold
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

  wire all_off = uio_oe == '0 && uio_out == '0 && uo_out == '0;

  // ---- Outputs (diagrams chip_reset and chip_load) ----
  // Before the end word the chip drives nothing, whatever the fabric does.
  `MA_ASSERT_SVA(PinsOffUntilLoaded, f_age == 0 || done || (uio_oe == '0 && uio_out == '0), clk, 1'b0)
  `MA_ASSERT_SVA(PadsLowUntilLoaded, f_age == 0 || done || uo_out == {7'b0, synced && f_rst[1:0] == 2'b11},
                 clk, 1'b0)
  // Reset turns every output off at the first clock edge, and does nothing before it.
  `MA_ASSERT_SVA(OffAtTheResetEdge, f_age == 0 || f_rst[0] || all_off, clk, 1'b0)
  // Once loaded, the outputs are the design's: also while rst_n is already low but the
  // clock edge has not come yet.
  `MA_ASSERT_SVA(OutputsAreTheDesigns, !(done && f_rst[1:0] == 2'b11) ||
                 (uo_out == pad_out && uio_out == pin_out && uio_oe == pin_oe), clk, 1'b0)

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
  `MA_COVER_SVA(LoadedAgainAfterReset, f_loads == 2 && done && pad_in[0], clk, 1'b0)
`endif
endmodule : tt_top_checker

bind tt_um_pio_fabric tt_top_checker u_chip_chk (
    .clk(clk), .rst_n(rst_n), .ui_in(ui_in), .uo_out(uo_out), .uio_out(uio_out),
    .uio_oe(uio_oe), .done(done), .synced(synced), .pad_out(pad_out), .pin_out(pin_out),
    .pin_oe(pin_oe), .pad_in(pad_in), .frame_strobe(frame_strobe),
    .frame_strobe_pins(fabric.FrameStrobe), .frame_data_pins(fabric.FrameData),
    .frame_data(frame_data), .loader_pins({loader.cs_n, loader.sck, loader.mosi}), .rst_s(rst_s), .hold(hold)
);
