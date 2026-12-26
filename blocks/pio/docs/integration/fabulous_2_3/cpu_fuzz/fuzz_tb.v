`timescale 1ns / 1ps
// The chip with the two processors on its pins.
module fuzz_tb;
    tt_tb tb();
    wire a, b;
    fuzz_target target (.clk(tb.clk), .rst_n(tb.rst_n), .sck(tb.pad5), .mosi(tb.pad4), .miso_a(a), .miso_b(b));
    always @(a) tb.ext0 = a;
    always @(b) tb.ext1 = b;
endmodule
