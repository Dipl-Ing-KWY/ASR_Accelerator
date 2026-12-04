ASR_INCLUDE_DIR ?= $(src)/../include
ccflags-y += -I$(ASR_INCLUDE_DIR)
ifneq ($(ASR_TABLE_DIR),)
ccflags-y += -I$(ASR_TABLE_DIR)
endif
obj-m += asr_staging.o
asr_staging-y := asr_uapi.o asr_buffer.o asr_dma_provider.o asr_fixed_submit.o
obj-m += asr_projection_exec.o

# Standalone resource/identity probe, explicit experimental builds only.
ifeq ($(ASR_W0_REVIEW),1)
obj-m += asr_matrix_w0_probe.o
endif

# Explicit Kbuild object target for offline review. No module links this core.
targets += asr_matrix_w0_submit_core.o asr_matrix_w0_backing.o asr_matrix_w0_regs.o

# Explicit built-in experiment. It cannot coexist with the read-only W0 probe.
ifeq ($(ASR_W0_LINUX),1)
ifeq ($(ASR_W0_REVIEW),1)
$(error ASR_W0_LINUX and ASR_W0_REVIEW cannot be enabled together)
endif
ifneq ($(KBUILD_EXTMOD),)
$(error ASR_W0_LINUX requires boot-lifetime built-in state)
endif
obj-y += asr_w0_ffn3.o
asr_w0_ffn3-y := asr_w0_ffn3_linux.o asr_w0_linux_sha256.o asr_matrix_w0_linux_owner.o \
	asr_matrix_w0_submit_core.o asr_matrix_w0_backing.o asr_matrix_w0_regs.o
ifneq ($(ASR_W0_ATTEST_DIR),)
CFLAGS_asr_w0_ffn3_linux.o += -DASR_W0_HAVE_BOOT_ATTESTATION -I$(ASR_W0_ATTEST_DIR)
endif
endif
