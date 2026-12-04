/* SPDX-License-Identifier: GPL-2.0 */
#ifndef ASR_MATRIX_W0_REGMAP_H
#define ASR_MATRIX_W0_REGMAP_H

/* Byte offsets in matrix_w0_mmio.sv. IRQ_SOURCE is read-only. */
#define ASR_W0_REG_ID          0u
#define ASR_W0_REG_BUILD       4u
#define ASR_W0_REG_CONFIG      8u
#define ASR_W0_REG_ABI        12u
#define ASR_W0_REG_CONTROL    16u
#define ASR_W0_REG_STATUS     20u
#define ASR_W0_REG_ERROR      24u
#define ASR_W0_REG_NODE       28u
#define ASR_W0_REG_GEN_LO     32u
#define ASR_W0_REG_GEN_HI     36u
#define ASR_W0_REG_A          40u
#define ASR_W0_REG_B          44u
#define ASR_W0_REG_C          48u
#define ASR_W0_REG_ZA         52u
#define ASR_W0_REG_RD_BYTES   64u
#define ASR_W0_REG_WR_BYTES   68u
#define ASR_W0_REG_RD_PENDING 72u
#define ASR_W0_REG_WR_PENDING 76u
#define ASR_W0_REG_IRQ_SOURCE 96u

#define ASR_W0_BUILD_IRQ_SOURCE_V1 0xf6060002u
#define ASR_W0_IRQ_SOURCE_V1       0x00010000u
#define ASR_W0_IRQ_SOURCE_ASSERTED 1u

#define ASR_W0_CMD_START        1u
#define ASR_W0_CMD_ACK          4u
#define ASR_W0_STATUS_READY     0u
#define ASR_W0_STATUS_COMPLETE  2u

#endif
