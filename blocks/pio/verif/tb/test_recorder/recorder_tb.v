`default_nettype none
`timescale 1ns / 1ps
module recorder_tb;
    reg clk, rst_n, run, dump, dump_tick, stop_dump;
    reg [8:0] cfg;
    reg [7:0] pins;
    reg [3:0] fab_data;
    reg fab_strobe, fab_trigger;
    reg fill, fill_we, host_bit;
    wire sout;
    wire [7:0] mem_addr;
    wire [15:0] mem_wdata, mem_rdata;
    wire mem_we, mem_re;
    wire [7:0] levels, age;
    wire changed, fires, count, restart;
    pin_watch watch (.trig({cfg[5:2], cfg[6]}), .*);
    recorder dut (.*);
    recorder_ram ram (.clk(clk), .addr(mem_addr), .wdata(mem_wdata), .we(mem_we), .re(mem_re), .rdata(mem_rdata));
endmodule
`default_nettype wire
