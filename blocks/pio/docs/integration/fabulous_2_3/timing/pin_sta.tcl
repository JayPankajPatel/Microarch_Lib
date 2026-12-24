# Delay from a chip pin through the configured fabric to another chip pin, with no flip-flop in
# between: the chip's own layout around the tiles' layouts.
# env: LIB, CORNER, CASE and CUT as for fabric_sta.tcl, DIRS (its "<module> <final_views>" pairs),
#      F the chip run's final/, FROM, TO (chip ports)
set top tt_um_jaypankajpatel_pio_fabric
read_liberty $::env(LIB)/sg13cmos5l_stdcell_$::env(CORNER).lib
array set dir $::env(DIRS)
foreach f [glob $::env(CUT)/*.v] { read_verilog $f }
read_verilog $::env(F)/nl/$top.nl.v
link_design $top
read_spef $::env(F)/spef/nom/$top.nom.spef
foreach i [get_cells fabric/Tile_*] {
  regsub {__.*} [get_property $i ref_name] {} t
  read_spef -path [get_full_name $i] $dir($t)/spef/nom/$t.nom.spef
}
set f [open $::env(CASE)]; set case [read $f]; close $f
regsub -all {\[get_pins } $case {[get_pins fabric/} case
regsub {set used_regs [^\n]*} $case {} case
eval $case
# A design is loaded and running: the output multiplexer shows the fabric.
foreach pin $::env(ON) { set_case_analysis 1 [get_pins $pin] }
set_input_transition 0.3 [all_inputs]
set_load 0.05 [all_outputs]
puts "LOOPS"; check_setup -loops
foreach d {max min} {
  puts "PATH $d"
  report_checks -unconstrained -path_delay $d -from [get_ports $::env(FROM)] -to [get_ports $::env(TO)] -digits 3
}
