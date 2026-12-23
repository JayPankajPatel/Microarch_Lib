`default_nettype none
`timescale 1ns / 1ps
// Reusable cocotb toplevel for a Tiny Tapeout chip; compile with -DTT_CHIP=<module>.
// Each uio pin is a pulled-up pad: pad<i> is its level, and a bus partner pulls it low
// through ext<i> (1 = released). in<i> does the same for ui_in, uo<i> is an output pin.
// Scalars, so cocotbext-uart, -spi and -i2c can use them.
module tt_tb;
    reg clk, rst_n, ena;
    reg [7:0] ui_in;
    wire [7:0] uo_out, uio_out, uio_oe;
    reg ext0 = 1, ext1 = 1, ext2 = 1, ext3 = 1, ext4 = 1, ext5 = 1, ext6 = 1, ext7 = 1;
    wire [7:0] pad = (uio_out | ~uio_oe) & {ext7, ext6, ext5, ext4, ext3, ext2, ext1, ext0};
    wire pad0 = pad[0], pad1 = pad[1], pad2 = pad[2], pad3 = pad[3];
    wire pad4 = pad[4], pad5 = pad[5], pad6 = pad[6], pad7 = pad[7];
    reg in0 = 1, in1 = 1, in2 = 1, in3 = 1, in4 = 1, in5 = 1, in6 = 1, in7 = 1;
    wire uo0 = uo_out[0], uo1 = uo_out[1], uo2 = uo_out[2], uo3 = uo_out[3];
    wire uo4 = uo_out[4], uo5 = uo_out[5], uo6 = uo_out[6], uo7 = uo_out[7];
    `TT_CHIP chip (
        .ui_in(ui_in & {in7, in6, in5, in4, in3, in2, in1, in0}), .uo_out(uo_out), .uio_in(pad), .uio_out(uio_out), .uio_oe(uio_oe),
        .ena(ena), .clk(clk), .rst_n(rst_n)
    );
endmodule
`default_nettype wire
