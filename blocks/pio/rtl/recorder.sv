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
// While nothing records, the host can also fill the memory: `host_bit` comes with every dump_tick, and
// `fill_we` stores the last 16 of them, the first time in word 0. After word 255 no more are stored.
// `fill` ends a dump, and when it is low the
// count starts again.
//
// The time, the pins and the trigger come from pin_watch.sv, which describes the code of the time.
//
// cfg: [0] fabric mode, [1] trigger on, [5:2] trigger source (0-7 an edge of that pin, 8 and up fab_trigger high),
//      [6] pin edge (1 rising), [8:7] entries after the trigger
module recorder (
    input  wire        clk,
    input  wire        rst_n,  // synchronous
    input  wire        run,    // a design is running
    input  wire [8:0]  cfg,    // stable while run is high
    // from and to pin_watch
    input  wire [7:0]  levels,
    input  wire        changed, fires,
    input  wire [7:0]  age,
    output wire        count, restart,
    input  wire [3:0]  fab_data,
    input  wire        fab_strobe,
    input  wire        dump, dump_tick, stop_dump,
    input  wire        fill, fill_we, host_bit,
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
        logic [3:0]  data;
        logic        strobe;
        logic        active, wrapped, triggered, frozen;  // wrapped: also filled up
        logic [7:0]  next;     // where the next entry goes; while dumping or filling, that word
        logic [7:0]  left;     // entries until the freeze
        logic [11:0] nibbles;
        logic [1:0]  count;
        logic        dumping;
        logic [3:0]  bits;
    } state_t;
    state_t r, rin;

    logic entry, store;
    logic [7:0] slot;
    logic [15:0] value;

    always_comb begin
        rin = r;
        rin.data = fab_data;
        rin.strobe = fab_strobe;

        entry = 1'b0;
        store = 1'b0;
        value = {age, levels};

        if (r.active) begin
            if (cfg[0]) begin
                if (r.strobe && !r.frozen) begin
                    rin.nibbles = {r.nibbles[7:0], r.data};
                    rin.count = r.count + 2'd1;
                    entry = r.count == 2'd3;
                end
                value = {r.nibbles, r.data};
            end else begin
                entry = changed;
            end
        end else if (run) begin
            // The levels at the start, with time 0.
            rin.active = 1'b1;
            rin.dumping = 1'b0;
            rin.wrapped = 1'b0;
            rin.next = '0;
            entry = !cfg[0];
            value = {8'h00, levels};
        end else begin
            // Between recordings the nibbles are a shift register for the host's bits.
            value = {r.nibbles, r.data};
            {rin.nibbles, rin.data} = dump_tick ? {r.nibbles[10:0], r.data, host_bit} : {r.nibbles, r.data};
            if (r.dumping) begin
                if (dump_tick) begin
                    rin.bits = r.bits + 4'd1;
                    if (r.bits == 4'd15) begin
                        rin.next = r.next + 8'd1;
                        if (r.next == HEADER) rin.dumping = 1'b0;
                    end
                end
                if (stop_dump || fill) begin
                    rin.dumping = 1'b0;
                    rin.next = '0;
                end
            end else if (dump && !stop_dump && !fill) begin
                rin.dumping = 1'b1;
                {rin.wrapped, rin.next, rin.bits} = '0;
            end else if (!fill) begin
                {rin.wrapped, rin.next} = '0;
            end else if (fill_we && !r.wrapped) begin
                store = 1'b1;
                rin.next = r.next + 8'd1;
                rin.wrapped = r.next == HEADER;
            end
        end

        // rst_n must not enter rin: the reset below is all a register needs, and synthesis
        // would mix the two until a simulation with unknown values cannot see it any more.
        slot = r.active ? r.next : 8'd0;
        if (entry && !r.frozen) begin
            rin.next = slot == LAST ? 8'd0 : slot + 8'd1;
            if (slot == LAST) rin.wrapped = 1'b1;
            if (r.triggered) begin
                rin.left = r.left - 8'd1;
                rin.frozen = r.left == 8'd1;
            end
        end
        if (r.active && fires && cfg[1] && !r.triggered) begin
            rin.triggered = 1'b1;
            rin.left = cfg[8:7] == 2'd3 ? 8'd254 : {cfg[8:7], 6'd63};
        end
    end

    always_ff @(posedge clk)
        if (!rst_n) r <= '0;
        else r <= rin;

    // An entry, or in the reset clock that ends a recording the state.
    assign mem_we = rst_n ? store || (entry && !r.frozen) : r.active;
    assign mem_addr = !rst_n ? HEADER : entry ? slot : r.next;
    assign mem_wdata = rst_n ? value
                             : {r.next, r.wrapped, r.triggered, r.frozen, cfg[0], r.count, 2'b01};

    wire _unused = &{1'b0, cfg[6:2]};  // the trigger's source and edge: for pin_watch
    assign count = r.active;
    assign restart = entry && !r.frozen;

    // Between recordings `next` is 0 until a dump: word 0 is read ahead, or the first bit is a clock too late
    // for the fastest SCK.
    assign mem_re = !r.active && !mem_we;
    assign sout = r.dumping && mem_rdata[~r.bits];
endmodule
`default_nettype wire
