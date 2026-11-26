ASR_INCLUDE_DIR ?= $(src)/../include
ccflags-y += -I$(ASR_INCLUDE_DIR) -I$(ASR_TABLE_DIR)
obj-m += asr_staging.o
asr_staging-y := asr_uapi.o asr_buffer.o asr_dma_provider.o asr_fixed_submit.o
obj-m += asr_projection_exec.o
