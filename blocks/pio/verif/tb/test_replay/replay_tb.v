`default_nettype none
// The player with a memory: read data one clock later, unknown while nothing is read.
module replay_tb (
    input  wire        clk, rst_n, enable, run, loop, open_drain, fab_trigger,
    input  wire [6:1]  cfg,
    input  wire [7:0]  pins,
    output wire [7:0]  mask, pin_out, pin_oe,
    output wire        mem_re,
    // the test fills the memory here
    input  wire        fill,
    input  wire [7:0]  fill_addr,
    input  wire [15:0] fill_data
);
    wire [7:0] mem_addr;
    reg [15:0] memory [0:255];
    reg [15:0] rdata;
    always @(posedge clk) begin
        if (fill) memory[fill_addr] <= fill_data;
        rdata <= mem_re ? memory[mem_addr] : 16'hDEAD;  // must not be used
    end
    wire count, restart, fires;
    wire [7:0] age;
    pin_watch watch (
        .clk(clk), .rst_n(rst_n), .pins(pins), .fab_trigger(fab_trigger), .trig({cfg[5:2], cfg[6]}),
        .count(count), .restart(restart), .levels(), .changed(), .fires(fires), .age(age)
    );
    replay dut (
        .clk(clk), .rst_n(rst_n), .enable(enable), .run(run), .loop(loop), .open_drain(open_drain),
        .wait_trigger(cfg[1]), .fires(fires), .age(age), .count(count), .restart(restart), .mask(mask), .ready(), .pin_out(pin_out), .pin_oe(pin_oe),
        .mem_addr(mem_addr), .mem_re(mem_re), .mem_rdata(rdata)
    );
endmodule
`default_nettype wire
