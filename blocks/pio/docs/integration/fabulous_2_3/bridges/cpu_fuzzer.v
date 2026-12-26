`include "pio_programs.vh"
`default_nettype none
// Fuzzes a processor against a known good one: gives both the same instructions, partly random, compares what
// they answer and logs the first difference of every test in the chip's memory. Load it with the memory given to
// the design (memory_settings() in blocks/pio/sw/snapshot.py) after filling it (fuzz_image() in
// blocks/pio/sw/cpu_fuzz.py), and read the memory back whenever you like.
//
// The processors sit behind one serial port. A frame is 64 bits, an instruction and the word that a load gets, and
// both answers come back while the next frame goes out. X2Y1: pin 0 data, pin 1 clock, a quarter of the chip's. X2Y2:
// pins 0 and 1 the two answers.
//
// The memory is a list of instructions, 10 half bytes each: a mask, the 4 high half bytes, a mask, the 4 low ones. A
// mask has a 1 for each half byte that is to be random. The second one ends with [0], this ends a test, because an
// opcode is never random. After the end of a test the clock rests for 128 clocks, which resets the processors, and 6
// half bytes follow in the memory for the log: [3] of the first says that it is taken, the others are the random
// generator's bits. The list fills the memory exactly, so it starts again by itself.
module cpu_fuzzer (
    input  wire       clk,
    input  wire [7:0] io_in,   // [0] rst_n, [4:1] the 4 bits at the memory's address
    output wire [7:0] io_out,  // to the memory: [3:0] data, [4] write, [5] next
    output wire [7:0] io_oeb
);
    wire rst_n = io_in[0];
    wire [3:0] q = io_in[4:1], answers;
    wire pull, heard;

    reg        take;     // the PIO took a bit, every 4 clocks
    reg [5:0]  place;    // of the next bit in its frame. While the clock rests: 32 to 63
    reg        run;      // the clock does not rest
    reg [3:0]  bits;     // from the memory, [3] is next
    reg [3:0]  mask;     // [3] for the next half byte. Ones follow, so the second half of a frame is random
    reg        any;      // this half byte is random
    reg [14:0] random;   // x^15 + x^14 + 1. Turns round and round while the clock rests, so it can be written
    reg        ends;     // the clock rests after this frame
    reg        differ, log;
    reg        next, write;

    // What follows from `place`, a clock later. It is used 3 clocks after that.
    reg last, second;       // bit of its half byte
    reg masks, reads;       // at `second` a mask comes from the memory, at `last` the next half byte, or a log's is passed
    reg logs, flag;         // half bytes of the log, the first of them
    reg end_of_frame;

    wire step      = take && last;
    wire get_mask  = take && second && masks;
    wire get_ends  = get_mask && !place[5];
    wire look      = take && second && flag;
    wire unlike    = heard && answers[1] != answers[0];
    wire over      = place[5:2] == 4'd15;
    wire rest_next = ends && run;
    wire out       = any ? random[14] : bits[3];

    always @(posedge clk)
        if (!rst_n) begin
            {take, run, bits, mask, any, ends, differ, log, next, write} <= 16'd0;
            {last, second, masks, reads, logs, flag, end_of_frame} <= 7'd0;
            place  <= 6'd60;
            random <= 15'h7FFF;
        end else begin
            take   <= pull;
            last   <= place[1:0] == 2'd3;
            second <= place[1:0] == 2'd1;
            masks  <= place[5:2] == 4'd3 || (over && !rest_next);
            reads  <= (over && !rest_next) || (!place[5] && place[4:2] != 3'd7);
            // The log starts 4 bits after the frame: its last answers come up to 12 clocks late, and a difference that is
            // seen after `look` would count for the next test.
            logs   <= !run && place[4:2] != 3'd0 && place[4:2] != 3'd7;
            flag   <= !run && place[4:2] == 3'd1;
            end_of_frame <= over && place[1:0] == 2'd3;

            if (take) begin
                place  <= place + 6'd1;
                if (end_of_frame && rest_next) place[5] <= 1'b1;
                random <= {random[13:0], random[14] ^ (run && random[13])};
                bits   <= last ? q : {bits[2:0], 1'b0};
            end
            // Eight cells share one enable and one reset. These hold without an enable, written so that Yosys does not
            // find one, or the design would need more groups than there are.
            any  <= (step && mask[3]) || (!step && any);
            run  <= run ^ (take && end_of_frame && (ends || !run));
            ends <= (get_ends && q[0]) || (!get_ends && ends);
            log  <= (look && differ && !q[3]) || (!look && log);
            if (get_mask) mask <= {q[3:1], place[5] && q[0]};
            else if (step) mask <= {mask[2:0], 1'b1};
            differ <= (differ && !look) || unlike;
            next   <= get_mask || (step && (reads || (logs && !log)));
            write  <= step && logs && log;
        end

    pio_unit #(.LOC("X2Y1.A"), .PROG(`ETHERNET_TX_PROG), .MAP(`ETHERNET_TX_MAP)) u_out (
        .clk(clk), .rst_n(rst_n), .en(1'b1), .tx_tdata({7'd0, run, out, 1'b0, out}), .tx_tvalid(1'b1),
        .tx_tready(pull), .rx_tdata(), .rx_tvalid(), .rx_tlast(), .rx_tready(1'b1)
    );
    pio_unit #(.LOC("X2Y2.A"), .PROG(`PIN_PAIR_PROG), .MAP(`PIN_PAIR_MAP)) u_in (
        .clk(clk), .rst_n(rst_n), .en(1'b1), .tx_tdata(11'd0), .tx_tvalid(1'b0), .tx_tready(),
        .rx_tdata(answers), .rx_tvalid(heard), .rx_tlast(), .rx_tready(1'b1)
    );
    assign io_out = {2'b00, next, write, random[14] || flag, random[13:11]};
    assign io_oeb = 8'b0000_0000;
endmodule
`default_nettype wire
