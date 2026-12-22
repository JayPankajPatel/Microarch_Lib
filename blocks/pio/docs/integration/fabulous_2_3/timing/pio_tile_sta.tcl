set tile $::env(TILE)  ;# PIO_SEQ3E or PIO_IO
set ::sta_dynamic_loop_breaking 1
set F $::env(F); set LIB $::env(LIB)
read_liberty $LIB/sg13cmos5l_stdcell_$::env(CORNER).lib
read_verilog $F/nl/$tile.nl.v
link_design $tile
read_spef $F/spef/nom/$tile.nom.spef
create_clock -name UserCLK -period 20 [get_ports UserCLK]
set_propagated_clock [get_clocks UserCLK]
source $::env(CASE)
report_checks -path_delay max -from [all_registers -clock_pins -edge_triggered] -to [all_registers -data_pins -edge_triggered] -format full -digits 3
puts "MINPATH"
report_checks -path_delay min -from [all_registers -clock_pins -edge_triggered] -to [all_registers -data_pins -edge_triggered] -format end -digits 3
puts "== SLEW"; report_check_types -max_slew -max_cap -violators
exit
