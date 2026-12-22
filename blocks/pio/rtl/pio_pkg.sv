// Fixed-width types for the PIO sequencer (ADR 0030/0031). Packages cannot
// depend on module parameters, so only the parameter-independent parts of
// the ISA live here; normative semantics: blocks/pio/sw/pio_model.py.
package pio_pkg;

  localparam int unsigned IW = 12;  // instruction width
  localparam int unsigned N_PINS = 4;

  typedef enum logic [2:0] {
    OP_JMP      = 3'd0,
    OP_WAIT     = 3'd1,
    OP_IN       = 3'd2,
    OP_OUT      = 3'd3,
    OP_SET      = 3'd4,
    OP_PUSHPULL = 3'd5,
    OP_IRQ      = 3'd6,
    OP_NOP      = 3'd7
  } pio_op_e;

  // [11:9] op | [8] side value or delay bit 2 | [7:6] delay | [5:0] arg
  typedef struct packed {
    pio_op_e    op;
    logic       b8;
    logic [1:0] dly;
    logic [5:0] arg;
  } pio_instr_t;

  // Static pin/shift map (ConfigBits). Field order = packing, MSB first;
  // pio_asm.PioMap.pack() must match.
  typedef struct packed {
    logic       sideset_en;
    logic       open_drain;     // PINS writes drive oe = ~value
    logic       out_lsb_first;
    logic       in_lsb_first;
    logic [1:0] sideset_pin;
    logic [1:0] out_base;
    logic [1:0] in_base;
    logic [1:0] set_base;
    logic [1:0] set_count_m1;
    logic [1:0] jmp_pin;
  } pio_map_t;

endpackage : pio_pkg
