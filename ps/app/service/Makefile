# Standalone Linux loopback target for M9 host verification.
OUT ?= ../../../build/host/asr-ws-host
CXXFLAGS ?= -O2
sources := ws_host.cc ws_hub.cc event_codec.cc event_journal.cc runtime_bridge.cc

.PHONY: all
all: $(OUT)/asr_ws_host

$(OUT)/asr_ws_host: $(sources) $(wildcard *.h) Makefile
	mkdir -p "$(@D)"
	$(CXX) $(CPPFLAGS) $(CXXFLAGS) -std=c++17 -Wall -Wextra -Werror -pedantic -pthread \
	  $(sources) $(LDFLAGS) -lwebsockets -lsqlite3 $(LDLIBS) -o "$@"
