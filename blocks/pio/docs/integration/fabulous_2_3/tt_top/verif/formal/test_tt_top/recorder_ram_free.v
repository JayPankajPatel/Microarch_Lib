// Stand-in for the recorder's memory in the chip proof: rdata is undriven, so the solver may
// give it any value at any time.
module recorder_ram (
    input  wire        clk,
    input  wire [7:0]  addr,
    input  wire [15:0] wdata,
    input  wire        we, re,
    input  wire [3:0]  mask,
    output wire [15:0] rdata
);
endmodule
