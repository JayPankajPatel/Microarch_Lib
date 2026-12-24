`default_nettype none
// What the recorder and the player both need, once: synchronized pins, their trigger and the time
// since the last entry. Only one of the two runs at a time.
//
// age is a small floating-point number {e, m}: m clocks for e = 0, else (16 + m) << (e - 1). Exact
// to 31 clocks, then rounded down by less than 1/17, and it stops at 507,904 clocks. It is 0
// while `count` is low and 1 in the clock after `restart`.
//
// trig: [0] pin edge (1 rising), [4:1] source: 0-7 an edge of that pin, 8 and up fab_trigger high.
module pin_watch (
    input  wire       clk,
    input  wire       rst_n,  // synchronous
    input  wire [7:0] pins,   // asynchronous
    input  wire       fab_trigger,
    input  wire [4:0] trig,
    input  wire       count, restart,
    output wire [7:0] levels,   // the pins two clocks ago
    output wire       changed,  // they were different one clock before
    output wire       fires,
    output wire [7:0] age
);
    typedef struct packed {
        logic [7:0]  pins_meta, pins, prior;  // synchronizer, then the levels one clock ago
        logic        trigger;
        logic [7:0]  age;
        logic [13:0] part;  // clocks since age last went up
    } state_t;
    state_t r, rin;

    // Clocks per step of age, minus 1: 2^(e-1) - 1
    logic [13:0] step;
    always_comb
        for (int i = 0; i < 14; i++) step[i] = r.age[7:4] > 4'(i + 1);

    always_comb begin
        rin = r;
        rin.pins_meta = pins;
        rin.pins = r.pins_meta;
        rin.prior = r.pins;
        rin.trigger = fab_trigger;
        if (restart || !count) begin
            rin.age = {7'd0, restart};
            rin.part = '0;
        end else if (r.age != 8'hFF) begin
            rin.part = r.part + 14'd1;
            if (r.part == step) begin
                rin.part = '0;
                rin.age = r.age + 8'd1;
            end
        end
    end

    always_ff @(posedge clk)
        if (!rst_n) r <= '0;
        else r <= rin;

    wire [7:0] edges = trig[0] ? r.pins & ~r.prior : ~r.pins & r.prior;
    assign levels = r.pins;
    assign changed = r.pins != r.prior;
    assign fires = trig[4] ? r.trigger : edges[trig[3:1]];
    assign age = r.age;
endmodule
`default_nettype wire
