#!/usr/bin/env bash
# Private experimental link only. The independently supplied attestation is not a live receipt.
set -Eeuo pipefail

if (($# != 7)); then
    echo 'Usage: build_w0_one_job_owner.sh KERNEL_GIT CROSS_PREFIX PREPARED REPO_ROOT BUNDLE OUTPUT ATTEST_SHA256' >&2
    exit 2
fi
kernel=$1 cross=$2 prepared=$3 repo=$4 bundle=$5 output=$6 approved=$7
[[ -d $prepared && $approved =~ ^[0-9a-f]{64}$ ]] || exit 2
export ASR_W0_PREPARED=$prepared
exec bash "$repo/scripts/build/build_w0_ffn3_builtin_review.sh" \
    --kernel-git "$kernel" --cross-compile "$cross" --repo-root "$repo" \
    --config-gz "$repo/reports/P7-001/20261202-v05-03-kbuild/raw/navigator-kernel.config.gz" \
    --output "$output" --jobs 2 --ram-review --review-dtb "$bundle/reference-one-job.dtb" \
    --owner-attestation "$bundle/asr_w0_boot_attestation.h" --owner-attestation-sha256 "$approved"
