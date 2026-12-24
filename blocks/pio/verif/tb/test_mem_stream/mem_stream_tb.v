`default_nettype none
// The stream with a memory that can write 4 of 16 bits: read data one clock later, unknown
// while nothing is read.
module mem_stream_tb (
    input  wire       clk, rst_n, enable, run,
    input  wire [7:0] start,
    input  wire [3:0] data,
    input  wire       write, next, set, rewind,
    output wire [3:0] q,
    output wire       mem_we, mem_re,
    // the test fills and reads the memory here
    input  wire        fill,
    input  wire [7:0]  fill_addr,
    input  wire [15:0] fill_data,
    output wire [15:0] peek
);
    wire [7:0] mem_addr;
    wire [15:0] mem_wdata;
    wire [3:0] mem_mask;
    reg [15:0] memory [0:255];
    reg [15:0] rdata;
    wire [15:0] bits = {{4{mem_mask[3]}}, {4{mem_mask[2]}}, {4{mem_mask[1]}}, {4{mem_mask[0]}}};
    always @(posedge clk) begin
        if (fill) memory[fill_addr] <= fill_data;
        else if (mem_we) memory[mem_addr] <= (memory[mem_addr] & ~bits) | (mem_wdata & bits);
        rdata <= mem_re ? memory[mem_addr] : 16'hDEAD;  // must not be used
    end
    assign peek = memory[fill_addr];
    mem_stream dut (
        .clk(clk), .rst_n(rst_n), .enable(enable), .run(run), .start(start), .nibble(data), .write(write),
        .next(next), .set(set), .rewind(rewind), .q(q), .mem_addr(mem_addr), .mem_wdata(mem_wdata),
        .mem_mask(mem_mask), .mem_we(mem_we), .mem_re(mem_re), .mem_rdata(rdata)
    );
endmodule
`default_nettype wire
