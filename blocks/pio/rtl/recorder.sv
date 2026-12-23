`default_nettype none
// Traffic recorder: keeps the last 255 entries of 16 bits in a memory of 256 words.
//
//   raw:    one entry per change of the 8 PIO pins: {time since the last entry, levels}
//   fabric: the loaded design sends 4 bits at a time, an entry is four of them, first one high
//
// It records in a loop while `run` is high. With a trigger it freezes 63, 127, 191 or 254
// entries after it. The chip's reset ends a recording; in that clock the state is saved to word
// 255, so the memory alone tells the whole story: {next, wrapped, triggered, frozen, mode,
// nibbles[1:0], 2'b01}. `dump` then sends words 0 to 255, high bit first, one bit per dump_tick.
//
// Time is a small floating-point number {e, m}: m clocks for e = 0, else (16 + m) << (e - 1).
// Exact to 31 clocks, then rounded down by less than 1/17, and it stops at 507,904 clocks.
//
// cfg: [0] fabric mode, [1] trigger on, [5:2] trigger source (0-7 an edge of that pin, 8 and up fab_trigger high),
//      [6] pin edge (1 rising), [8:7] entries after the trigger
module recorder (
    input  wire        clk,
    input  wire        rst_n,  // synchronous
    input  wire        run,    // a design is running
    input  wire [8:0]  cfg,    // stable while run is high
    input  wire [7:0]  pins,   // asynchronous
    input  wire [3:0]  fab_data,
    input  wire        fab_strobe,
    input  wire        fab_trigger,
    input  wire        dump, dump_tick, stop_dump,
    output wire        sout,
    // memory: one access per clock, read data one clock later
    output wire  [7:0]  mem_addr,
    output wire  [15:0] mem_wdata,
    output wire         mem_we,
    output wire         mem_re,
    input  wire  [15:0] mem_rdata
);
    localparam [7:0] LAST = 8'd254, HEADER = 8'd255;

    typedef struct packed {
        logic [7:0]  pins_meta, pins, prior;  // synchronizer, then the levels one clock ago
        logic [3:0]  data;
        logic        strobe, trigger;
        logic        active, wrapped, triggered, frozen;
        logic [7:0]  next;     // where the next entry goes; while dumping, the word being sent
        logic [7:0]  left;     // entries until the freeze
        logic [7:0]  age;      // time since the last entry, as {e, m}
        logic [13:0] part;     // clocks since age last went up
        logic [11:0] nibbles;
        logic [1:0]  count;
        logic        dumping;
        logic [3:0]  bits;
    } state_t;
    state_t r, rin;

    // Clocks per step of age, minus 1: 2^(e-1) - 1
    logic [13:0] step;
    always_comb
        for (int i = 0; i < 14; i++) step[i] = r.age[7:4] > 4'(i + 1);

    wire [7:0] edges = cfg[6] ? r.pins & ~r.prior : ~r.pins & r.prior;
    wire pin_fires = edges[cfg[4:2]];
    logic entry, fires;
    logic [7:0] slot;
    logic [15:0] value;

    always_comb begin
        rin = r;
        rin.pins_meta = pins;
        rin.pins = r.pins_meta;
        rin.prior = r.pins;
        rin.data = fab_data;
        rin.strobe = fab_strobe;
        rin.trigger = fab_trigger;

        entry = 1'b0;
        value = {r.age, r.pins};
        fires = 1'b0;

        if (r.active) begin
            if (r.age != 8'hFF) begin
                rin.part = r.part + 14'd1;
                if (r.part == step) begin
                    rin.part = '0;
                    rin.age = r.age + 8'd1;
                end
            end
            if (cfg[0]) begin
                if (r.strobe && !r.frozen) begin
                    rin.nibbles = {r.nibbles[7:0], r.data};
                    rin.count = r.count + 2'd1;
                    entry = r.count == 2'd3;
                end
                value = {r.nibbles, r.data};
            end else begin
                entry = r.pins != r.prior;
            end
            fires = cfg[5] ? r.trigger : pin_fires;
        end else if (run) begin
            // The levels at the start, with time 0.
            rin.active = 1'b1;
            rin.dumping = 1'b0;
            rin.next = '0;
            rin.age = '0;
            entry = !cfg[0];
            value = {8'h00, r.pins};
        end else if (r.dumping) begin
            if (dump_tick) begin
                rin.bits = r.bits + 4'd1;
                if (r.bits == 4'd15) begin
                    rin.next = r.next + 8'd1;
                    if (r.next == HEADER) rin.dumping = 1'b0;
                end
            end
            if (stop_dump) rin.dumping = 1'b0;
        end else if (dump && !stop_dump) begin
            rin.dumping = 1'b1;
            rin.next = '0;
            rin.bits = '0;
        end

        // rst_n must not enter rin: the reset below is all a register needs, and synthesis
        // would mix the two until a simulation with unknown values cannot see it any more.
        slot = r.active ? r.next : 8'd0;
        if (entry && !r.frozen) begin
            rin.next = slot == LAST ? 8'd0 : slot + 8'd1;
            if (slot == LAST) rin.wrapped = 1'b1;
            rin.age = 8'd1;
            rin.part = '0;
            if (r.triggered) begin
                rin.left = r.left - 8'd1;
                rin.frozen = r.left == 8'd1;
            end
        end
        if (fires && cfg[1] && !r.triggered) begin
            rin.triggered = 1'b1;
            rin.left = cfg[8:7] == 2'd3 ? 8'd254 : {cfg[8:7], 6'd63};
        end
    end

    always_ff @(posedge clk)
        if (!rst_n) r <= '0;
        else r <= rin;

    // An entry, or in the reset clock that ends a recording the state.
    assign mem_we = rst_n ? entry && !r.frozen : r.active;
    assign mem_addr = !rst_n ? HEADER : entry ? slot : r.next;
    assign mem_wdata = rst_n ? value
                             : {r.next, r.wrapped, r.triggered, r.frozen, cfg[0], r.count, 2'b01};

    assign mem_re = r.dumping && !mem_we;
    assign sout = r.dumping && mem_rdata[~r.bits];
endmodule
`default_nettype wire
