// The recorder with the module that gives it pins, trigger and time, as on the chip. The proof
// sees only the outside of the pair, so it holds however the work is split between them.
module recorder_fv (
    input  wire        clk, rst_n, run,
    input  wire [8:0]  cfg,
    input  wire [7:0]  pins,
    input  wire [3:0]  fab_data,
    input  wire        fab_strobe, fab_trigger, dump, dump_tick, stop_dump,
    input  wire        fill, fill_we, host_bit,
    output wire        sout,
    output wire [7:0]  mem_addr,
    output wire [15:0] mem_wdata,
    output wire        mem_we, mem_re,
    input  wire [15:0] mem_rdata
);
  wire [7:0] levels, age;
  wire changed, fires, count, restart;
  pin_watch watch (.trig({cfg[5:2], cfg[6]}), .*);
  recorder rec (.*);
endmodule : recorder_fv
