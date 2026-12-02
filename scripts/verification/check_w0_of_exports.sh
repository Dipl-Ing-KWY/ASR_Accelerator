#!/usr/bin/env bash
# Pre-MODPOST audit for the OF calls involved in W0 IRQ enumeration.
set -euo pipefail
src=$1
symbols=${2:-}
for api in of_find_node_with_property of_find_property of_irq_parse_one; do
    case "$api" in of_irq_parse_one) unit=irq ;; *) unit=base ;; esac
    grep -Eq "^EXPORT_SYMBOL(_GPL)?\\($api\\);" "$src/drivers/of/$unit.c"
    if [[ -n $symbols ]]; then
        awk -v api="$api" '$2==api && $3=="vmlinux" && ($4=="EXPORT_SYMBOL" || $4=="EXPORT_SYMBOL_GPL") {found=1} END {exit !found}' "$symbols" ||
            { echo "missing vmlinux export: $api" >&2; exit 1; }
    fi
done
