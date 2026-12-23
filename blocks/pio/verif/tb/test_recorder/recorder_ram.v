`default_nettype none
// Same ports and timing as tt_top/recorder_ram.v, without the PDK's memory.
module recorder_ram (
    input  wire        clk,
    input  wire [7:0]  addr,
    input  wire [15:0] wdata,
    input  wire        we, re,
    output reg  [15:0] rdata
);
    reg [15:0] mem [0:255];
    always @(posedge clk)
        if (we) mem[addr] <= wdata;
        else if (re) rdata <= mem[addr];
endmodule
`default_nettype wire
