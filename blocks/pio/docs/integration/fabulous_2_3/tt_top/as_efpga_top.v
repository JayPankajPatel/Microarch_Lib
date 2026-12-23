`timescale 1ns / 1ps
`default_nettype none
// Test adapter: gives the Tiny Tapeout top the ports of eFPGA_top, so bridge_tb.v runs
// unchanged. Shifts the +bitstream_hex file in as SPI at SCK = clk/4 on ui_in[7:5];
// SelfWrite* is ignored, and the bench (built with -DTT_TOP) waits for `loading`.
// It also checks that no output is on before the bitstream is complete.
module eFPGA_top (
    output wire [7:0] A_config_C, B_config_C, I_top, T_top, pin_oe, pin_out,
    input  wire [7:0] O_top, pin_in,
    input  wire CLK, resetn, SelfWriteStrobe, Rx, s_clk, s_data,
    input  wire [31:0] SelfWriteData,
    output wire ComActive, ReceiveLED
);
    reg cs_n = 1'b1, sck = 1'b0, mosi = 1'b0, loading = 1'b1, seen = 1'b0;
    wire [7:0] ui = loading ? {mosi, sck, cs_n, O_top[4:0]} : O_top;
    tt_um_jaypankajpatel_pio_fabric chip (
        .ui_in(ui), .uo_out(I_top), .uio_in(pin_in), .uio_out(pin_out), .uio_oe(pin_oe),
        .ena(1'b1), .clk(CLK), .rst_n(resetn)
    );
    integer i, k, words = 0, header = -1;
    reg last = 1'b0;  // the word being sent ends the bitstream
    reg [31:0] w;
    reg [7:0] mem [0:16383];
    reg [2047:0] hex;
    initial begin
        if (!$value$plusargs("bitstream_hex=%s", hex)) $fatal;
        $readmemh(hex, mem);
        @(negedge resetn); @(posedge resetn);
        repeat (8) @(negedge CLK);
        cs_n = 1'b0;
        for (k = 0; k < 16384 && !last; k = k + 4) begin
            w = {mem[k], mem[k+1], mem[k+2], mem[k+3]};
            // After the header: an address word, then one word for each of the 2 rows.
            if (header < 0) begin if (w == 32'hFAB0_FAB1) header = words; end
            else last = (words - header - 1) % 3 == 0 && w[20];
            for (i = 31; i >= 0; i = i - 1) begin
                mosi = w[i];
                repeat (2) @(negedge CLK); sck = 1'b1;
                repeat (2) @(negedge CLK); sck = 1'b0;
            end
            words = words + 1;
            repeat (4) @(negedge CLK);
        end
        cs_n = 1'b1;
        if (!last) begin $display("BAD: no end word in the bitstream"); $fatal; end
        $display("bitstream complete after %0d words", words);
        loading = 1'b0;
    end
    // Nothing is defined before the first clock edge with resetn low; every later clock counts.
    always @(negedge CLK) begin
        if (seen && loading && !last && (pin_oe !== 8'h00 || I_top[7:1] !== 7'h00)) begin
            $display("BAD: output on before the bitstream is complete"); $fatal;
        end
        if (!resetn) seen = 1'b1;
    end
endmodule
`default_nettype wire
