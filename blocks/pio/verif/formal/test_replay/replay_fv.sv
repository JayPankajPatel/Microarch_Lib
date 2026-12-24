// The player with the module that gives it trigger and time, as on the chip. The proof sees only
// the outside of the pair, so it holds however the work is split between them.
module replay_fv (
    input  wire        clk, rst_n, enable, run, loop, open_drain,
    input  wire [6:1]  cfg,
    input  wire [7:0]  pins,
    input  wire        fab_trigger,
    output wire [7:0]  mask,
    output wire        ready,
    output wire [7:0]  pin_out, pin_oe,
    output wire [7:0]  mem_addr,
    output wire        mem_re,
    input  wire [15:0] mem_rdata
);
  wire [7:0] levels, age;
  wire changed, fires, count, restart;
  pin_watch watch (.trig({cfg[5:2], cfg[6]}), .*);
  replay player (.wait_trigger(cfg[1]), .*);
endmodule : replay_fv
