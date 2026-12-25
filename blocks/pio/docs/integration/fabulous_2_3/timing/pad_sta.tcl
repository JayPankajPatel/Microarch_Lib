# Speed between a configured design and the chip around it, through the pads of the fabric: the design's
# strobes to the memory or the recorder, the memory's bits back, and the reset's release. Through the
# layouts of the chip and of the tiles. fabric_sta.tcl times only the paths inside the fabric.
# env: LIB, CORNER, CASE and CUT as for fabric_sta.tcl, DIRS (its "<module> <final_views>" pairs),
#      F the chip run's final/, PERIOD in ns (20 if not set: the chip runs at 50 MHz)
#      SKIP names of paths to leave out: {{from the memory}} for a design loaded without memory_settings(),
#      because its pads 4 to 1 then come from the pins
# Lists every path that misses the period or a hold time, then exits with status 1 if there is one.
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
regsub -all {\mTile_} $case {fabric/Tile_} case
eval $case
set period [expr {[info exists ::env(PERIOD)] ? $::env(PERIOD) : 20}]
create_clock -name clk -period $period [get_ports clk]
set_propagated_clock clk
puts "LOOPS"; check_setup -loops

# The chip's flip-flops by the name of what they hold. The others that reach the fabric (which mode, loaded or
# not) stand still 16 clocks before the reset's release.
set f [open $::env(F)/nl/$top.nl.v]; set nl [read $f]; close $f
proc flops {nl pattern pin} {
  set r {}
  foreach {- cell body} [regexp -all -inline {sg13cmos5l_s?df\w+ (\S+) \(([^;]*)\);} $nl] {
    if {[regexp {\.Q\(\\?([^\s)]+)} $body - net] && [regexp $pattern $net]} { lappend r $cell/$pin }
  }
  if {$r eq {}} { error "no flip-flop $pattern" }
  return [get_pins $r]
}
set from {}; set to {}
foreach c $used_regs { set n [get_full_name $c]; lappend from $n/CLK; lappend to $n/D }
set missed 0
set skip [expr {[info exists ::env(SKIP)] ? $::env(SKIP) : {}}]
foreach d {max min} {
  foreach {name a b} [list \
      "to the memory" [get_pins $from] [flops $nl {^stream\.r\[} D] \
      "to the recorder" [get_pins $from] [flops $nl {^recorder\.r\[} D] \
      "from the memory" [flops $nl {^stream\.r\[} CLK] [get_pins $to] \
      "reset" [flops $nl {^hold\[} CLK] [get_pins $to]] {
    if {$name in $skip} { continue }
    puts "PATH $d $name"
    report_checks -path_delay $d -from $a -to $b -format full_clock_expanded -digits 3
    foreach e [find_timing_paths -path_delay $d -from $a -to $b -group_path_count 1000 -endpoint_path_count 1 -slack_max 0] {
      incr missed
      puts "MISSED $d $name: [get_property $e slack] ns at [get_full_name [get_property $e endpoint]], period $period ns"
    }
  }
}
exit [expr {$missed > 0}]
