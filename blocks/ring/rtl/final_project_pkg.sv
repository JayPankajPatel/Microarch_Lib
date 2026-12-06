package final_project_pkg;
  typedef enum logic [1:0] {IDLE, START, CONTINUE, END} control_bit_t;
  typedef enum logic [1:0] {WAIT_START, GET_SOURCE, GET_COMMAND, GET_DATA} rx_state_t;
  typedef struct packed { logic token; logic [6:0] destination; } tok_dest_t;
  typedef struct packed { logic reserved; logic [6:0] source; } source_t;
  typedef enum logic [2:0] {READ_REQUEST=0, READ_RESPONSE=1, WRITE_REQUEST=2, WRITE_RESPONSE=3, INTERRUPT_REQUEST=4, INTERRUPT_RESPONSE=5} command_t;
  typedef struct packed { command_t command; logic [4:0] reg_aux; } cmd_regaux_t;
  typedef union packed { logic [7:0] raw; tok_dest_t tok_dest; source_t source; cmd_regaux_t cmd_regaux; } ring_data_t;
  typedef struct packed { control_bit_t control; ring_data_t data; } ring_bus_t;
endpackage
