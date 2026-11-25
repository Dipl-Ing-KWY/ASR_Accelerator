# Linux userspace HAL, with tables generated from a validated P1-006 bundle.
OUT ?= ../../build/host/p3_002_hal
TABLE_DIR ?= $(OUT)

CPPFLAGS += -I../include -I$(TABLE_DIR)
CXXFLAGS += -std=c++11 -Wall -Wextra -Werror

.PHONY: all
all: $(OUT)/libasr_hal.a

$(OUT)/libasr_hal.a: $(OUT)/job_planner.o $(OUT)/linux_staging.o
	$(AR) rcs $@ $^

$(OUT)/job_planner.o: job_planner.cc job_planner.h $(TABLE_DIR)/hal_projection_tables.inc | $(OUT)
	$(CXX) $(CPPFLAGS) $(CXXFLAGS) -c $< -o $@

$(OUT)/linux_staging.o: linux_staging.cc linux_staging.h job_planner.h ../include/asr_uapi.h | $(OUT)
	$(CXX) $(CPPFLAGS) $(CXXFLAGS) -c $< -o $@

$(OUT):
	mkdir -p $@
