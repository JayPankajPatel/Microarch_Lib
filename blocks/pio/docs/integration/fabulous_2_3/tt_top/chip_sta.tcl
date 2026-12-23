# Whole-chip timing with the real tiles (the flow sees the fabric as a black box):
# loading the bitstream, and the paths between the chip pins and the PIOs.
# env: P FABulous project, F the chip run's final/, LIB, CORNER, TCLK (ns), TILES
set P $::env(P); set F $::env(F); set T $::env(TCLK); set top tt_um_jaypankajpatel_pio_fabric
read_liberty $::env(LIB)/sg13cmos5l_stdcell_$::env(CORNER).lib
foreach t $::env(TILES) { read_verilog $P/Tile/$t/macro/final_views/nl/$t.nl.v }
read_verilog $P/Fabric/macro/final_views/nl/eFPGA.nl.v
read_verilog $F/nl/$top.nl.v
link_design $top
read_spef $F/spef/nom/$top.nom.spef
set f [open $P/Fabric/macro/final_views/nl/eFPGA.nl.v]; set nl [read $f]; close $f
set n 0
foreach {- t i} [regexp -all -inline -line {^\s*(\w+) (Tile_X\d+Y\d+_\w+) \(} $nl] {
  read_spef -path fabric/$i $P/Tile/$t/macro/final_views/spef/nom/$t.nom.spef; incr n
}
puts "TILES WITH WIRE DATA $n"
set_input_transition 0.3 [all_inputs]
set_load 0.05 [all_outputs]
proc arrival {args} {
  set r {}
  foreach pe [find_timing_paths {*}$args -unconstrained -group_path_count 1] { lappend r [get_property $pe arrival] }
  return $r
}
# The loader writes the last row's data at clock 0 and opens the latches at clock 1;
# they close at clock 3. The next write is over 100 clocks away.
create_clock -name clk -period [expr 100*$T] [get_ports clk]
set_propagated_clock clk
set strobes [get_pins fabric/FrameStrobe*]
puts "== STROBE_MAX"; report_checks -unconstrained -path_delay max -through $strobes -format end -digits 3
puts "== DATA_MAX (clock 0 to latch input)"
set lat [all_registers -level_sensitive -data_pins]
puts "LATCHES [llength $lat]"
report_checks -unconstrained -path_delay max -through [get_pins fabric/FrameData*] -to $lat -digits 3
puts "== STROBE_MAX_TO_LATCH"
report_checks -unconstrained -path_delay max -through $strobes -to [all_registers -level_sensitive -clock_pins] -digits 3
puts "== STROBE_MIN_TO_LATCH"
report_checks -unconstrained -path_delay min -through $strobes -to [all_registers -level_sensitive -clock_pins] -digits 3
puts "== PIN_TO_PIO"
report_checks -unconstrained -path_delay max -from [get_ports uio_in*] -digits 3
puts "== PIO_TO_PIN"
report_checks -unconstrained -path_delay max -to [get_ports uio_out*] -digits 3
puts "== CLOCK_TO_FABRIC"
report_checks -unconstrained -path_delay max -from [get_ports clk] -through [get_pins fabric/UserCLK] -digits 3
puts "== SLEW_CAP"; report_check_types -max_slew -max_cap -violators
# Power at the real clock, every signal toggling in 1 cycle of 5: generous for a
# fabric whose config is static.
create_clock -name clk -period $T [get_ports clk]
set_propagated_clock clk
set_power_activity -global -activity 0.2 -duty 0.5
puts "== POWER"; report_power -digits 4
