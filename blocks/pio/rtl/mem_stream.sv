`default_nettype none
// The recorder's memory as a stream of 4 bits for the loaded design (ADR 0043).
//
// q shows the 4 bits at the address, the high ones of a word first. A strobe acts in every
// clock in which it is high, and of several the first of these counts:
//   rewind  to the start address
//   set     shifts `nibble` into the word address from the right, two of them set all 8 bits
//   write   writes `nibble` at the address, then counts up
//   next    counts up, after word 255 comes word 0
//
// q follows a strobe 3 clocks later, so a design's flip-flop takes it with the 4th clock edge.
// After a write it is one more, and only if no strobe comes in the next clock.
//
// Raise `enable` 4 clocks before `run`, then the first bits are ready. Strobes without `run`
// mean nothing.
module mem_stream (
    input  wire        clk,
    input  wire        rst_n,  // synchronous
    input  wire        enable, run,
    input  wire  [7:0] start,  // stable while enable is high
    input  wire  [3:0] nibble,
    input  wire        write, next, set, rewind,
    output wire  [3:0] q,
    // memory: one access per clock, read data one clock later; mask[3] is bits 15 to 12
    output wire  [7:0]  mem_addr,
    output wire  [15:0] mem_wdata,
    output wire  [3:0]  mem_mask,
    output wire         mem_we,
    output wire         mem_re,
    input  wire  [15:0] mem_rdata
);
    typedef struct packed {
        logic [3:0] data;
        logic       write, next, set, rewind;
        logic       active;
        logic [7:0] word;
        logic [1:0] part;    // 0 is bits 15 to 12
        logic       look;    // the address has changed without a read
        logic       coming;  // the read's data is here
        logic [1:0] coming_part;
        logic [3:0] q;
    } state_t;
    state_t r, rin;

    wire do_write = r.write && !r.set && !r.rewind;
    logic [9:0] address;

    always_comb begin
        rin = r;
        rin.data = nibble;
        rin.write = write && run;
        rin.next = next && run;
        rin.set = set && run;
        rin.rewind = rewind && run;

        address = {r.word, r.part};
        if (!r.active || r.rewind) address = {start, 2'd0};
        else if (r.set) address = {r.word[3:0], r.data, 2'd0};
        else if (r.write || r.next) address = {r.word, r.part} + 10'd1;

        rin.active = enable;
        {rin.word, rin.part} = address;
        rin.look = do_write;
        rin.coming = mem_re;
        rin.coming_part = address[1:0];
        if (r.coming) rin.q = mem_rdata[{~r.coming_part, 2'd0} +: 4];
    end

    always_ff @(posedge clk)
        if (!rst_n) r <= '0;
        else r <= rin;

    assign mem_we = enable && r.active && do_write;
    assign mem_re = enable && !mem_we && (!r.active || r.look || r.rewind || r.set || r.next);
    assign mem_addr = mem_we ? r.word : address[9:2];
    assign mem_wdata = {4{r.data}};
    assign mem_mask = 4'b1000 >> r.part;
    assign q = r.q;
endmodule
`default_nettype wire
