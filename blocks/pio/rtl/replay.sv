`default_nettype none
// Plays entries from the recorder's memory on the 8 PIO pins (ADR 0043).
//
// Words 0 to 254 are entries as in raw recording, {time, levels}. The time is the wait before
// the entry, counted from the entry before it, in the recorder's code: {e, m} is m clocks for
// e = 0, else (16 + m) << (e - 1). Time 0 in entry 0 plays at once, elsewhere it is one clock.
// Word 255 is the header, {pins to drive, last entry}. It is read once and never played.
//
// Raise `enable` 4 clocks before `run`: the header and entry 0 are read then. The levels of entry 0 are
// on pin_out before any pin_oe goes on. After the last entry they stay as they are, until the
// reset or, with `loop`, entry 0. Without `enable` only pin_oe goes off.
//
// Entry 0 with time 0 is on the pins after the first clock edge with `run`. With the trigger on
// (wait_trigger) it is the 3rd edge that sees the pin's new level (two flip-flops synchronize it), or
// the 2nd that sees fab_trigger. The time and the trigger come from pin_watch.sv.
module replay (
    input  wire        clk,
    input  wire        rst_n,  // synchronous
    input  wire        enable, run,
    input  wire        loop, open_drain,  // stable while enable is high
    input  wire        wait_trigger,
    // from and to pin_watch
    input  wire        fires,
    input  wire  [7:0] age,
    output wire        count, restart,
    output wire  [7:0] mask,   // the pins that belong to the player, once `ready`
    output wire        ready,  // `mask` has been stable for a clock
    output wire  [7:0] pin_out, pin_oe,
    // memory: read data one clock later
    output wire  [7:0]  mem_addr,
    output wire         mem_re,
    input  wire  [15:0] mem_rdata
);
    localparam [7:0] LAST = 8'd254, HEADER = 8'd255;

    typedef struct packed {
        logic        asked, ready;  // for the header; it is here
        logic        here;          // the entry to play next is on mem_rdata, and stays there
        logic [7:0]  mask, last;
        logic [7:0]  index;         // of that entry
        logic        over;          // there is none
        logic        primed;        // entry 0's levels are in `levels`
        logic        started, driving;
        logic [7:0]  levels;
    } state_t;
    state_t r, rin;

    wire going = r.started || (run && r.primed && (!wait_trigger || fires));
    wire play = enable && going && !r.over && age >= mem_rdata[15:8];
    wire final_one = r.index == r.last;

    always_comb begin
        rin = r;
        if (enable) rin.asked = 1'b1;
        if (r.asked && !r.ready) begin
            rin.ready = 1'b1;
            rin.mask = mem_rdata[15:8];
            rin.last = mem_rdata[7:0] == HEADER ? LAST : mem_rdata[7:0];
        end
        rin.here = r.ready;

        if (going) rin.started = 1'b1;
        if (enable && r.here && !r.primed) begin
            rin.primed = 1'b1;
            rin.levels = mem_rdata[7:0];
        end
        if (play) begin
            rin.levels = mem_rdata[7:0];
            rin.driving = 1'b1;
            rin.index = final_one ? 8'd0 : r.index + 8'd1;
            rin.over = final_one && !loop;
        end
        if (!enable) rin.driving = 1'b0;
    end

    always_ff @(posedge clk)
        if (!rst_n) r <= '0;
        else r <= rin;

    assign count = going;
    assign restart = play;
    assign mask = r.mask;
    assign ready = r.here;  // a clock after the mask, so the pins' enables do not see both change at once
    // Per pin only one register changes at a time, so neither can glitch.
    assign pin_out = r.levels & {8{!open_drain}};
    assign pin_oe = r.mask & {8{r.driving}} & ~(r.levels & {8{open_drain}});
    // Every clock: the same entry again, or the next one in the clock in which this one plays.
    assign mem_re = enable;
    assign mem_addr = r.asked ? rin.index : HEADER;
endmodule
`default_nettype wire
