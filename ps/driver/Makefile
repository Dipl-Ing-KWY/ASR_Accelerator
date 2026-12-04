ASR_INCLUDE_DIR ?= $(src)/../include
ccflags-y += -I$(ASR_INCLUDE_DIR) -I$(ASR_TABLE_DIR)
obj-m += asr_staging.o
asr_staging-y := asr_uapi.o asr_buffer.o asr_dma_provider.o asr_fixed_submit.o
obj-m += asr_projection_exec.o

# Standalone resource/identity probe, explicit experimental builds only.
ifeq ($(ASR_W0_REVIEW),1)
obj-m += asr_matrix_w0_probe.o
endif

# Explicit Kbuild object target for offline review. No module links this core.
targets += asr_matrix_w0_submit_core.o asr_matrix_w0_backing.o asr_matrix_w0_regs.o
