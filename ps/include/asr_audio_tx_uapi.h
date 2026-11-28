/* SPDX-License-Identifier: GPL-2.0 WITH Linux-syscall-note */
#ifndef ASR_AUDIO_TX_UAPI_H
#define ASR_AUDIO_TX_UAPI_H

#include <linux/ioctl.h>
#include <linux/types.h>

#define ASR_AUDIO_TX_STATUS_VERSION 1U

enum asr_audio_tx_state {
	ASR_AUDIO_TX_STATE_IDLE = 0,
	ASR_AUDIO_TX_STATE_PREPARING = 1,
	ASR_AUDIO_TX_STATE_RUNNING = 2,
	ASR_AUDIO_TX_STATE_DRAINING = 3,
	ASR_AUDIO_TX_STATE_STOPPING = 4,
	ASR_AUDIO_TX_STATE_OFFLINE = 5,
};

enum asr_audio_tx_result {
	ASR_AUDIO_TX_RESULT_NONE = 0,
	ASR_AUDIO_TX_RESULT_SUCCESS = 1,
	ASR_AUDIO_TX_RESULT_ERROR = 2,
	ASR_AUDIO_TX_RESULT_CANCELLED = 3,
	ASR_AUDIO_TX_RESULT_TIMEOUT = 4,
	ASR_AUDIO_TX_RESULT_UNSAFE = 5,
};

enum asr_audio_tx_dma_result {
	ASR_AUDIO_TX_DMA_NONE = 0,
	ASR_AUDIO_TX_DMA_SUCCESS = 1,
	ASR_AUDIO_TX_DMA_ERROR = 2,
	ASR_AUDIO_TX_DMA_ABORTED = 3,
	ASR_AUDIO_TX_DMA_UNKNOWN = 4,
};

enum asr_audio_tx_reason {
	ASR_AUDIO_TX_REASON_NONE = 0,
	ASR_AUDIO_TX_REASON_ARGUMENT = 1,
	ASR_AUDIO_TX_REASON_COPY = 2,
	ASR_AUDIO_TX_REASON_DMA_PREPARE = 3,
	ASR_AUDIO_TX_REASON_DMA_SUBMIT = 4,
	ASR_AUDIO_TX_REASON_DMA_CALLBACK = 5,
	ASR_AUDIO_TX_REASON_DMA_TIMEOUT = 6,
	ASR_AUDIO_TX_REASON_TX_STATUS = 7,
	ASR_AUDIO_TX_REASON_FRAME_COUNT = 8,
	ASR_AUDIO_TX_REASON_SIGNAL = 9,
	ASR_AUDIO_TX_REASON_STOP_TIMEOUT = 10,
	ASR_AUDIO_TX_REASON_UNSAFE_STOP = 11,
	ASR_AUDIO_TX_REASON_DEVICE_OFFLINE = 12,
};

/* Fixed-width, pointer-free ABI. All counters are complete stereo frames. */
struct asr_audio_tx_status_v1 {
	__u32 version;
	__u32 state;
	__u32 result;
	__u32 requested_frames;
	__u32 sent_frames;
	__u32 dma_result;
	__u32 hardware_status;
	__u32 reason;
};

#define PLAYBACK_GET_STATUS _IOR('P', 0x01, struct asr_audio_tx_status_v1)

#endif /* ASR_AUDIO_TX_UAPI_H */
