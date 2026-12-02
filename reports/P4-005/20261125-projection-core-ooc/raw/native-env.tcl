set ::env(RDI_LIBDIR) [file normalize D:/vivado/2025.2/Vivado/lib/win64.o]
set_param general.maxThreads 1
set rtl_flow [lindex $argv 0]
set argv [lrange $argv 1 end]
set argc [llength $argv]
source $rtl_flow
