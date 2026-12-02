#!/usr/bin/env bash
set -euo pipefail

# Ubuntu/Debian development dependencies shared by Codex Cloud and CI.
packages=(build-essential clang cmake ninja-build pkg-config python3 python3-venv
          iverilog yosys g++-arm-linux-gnueabihf qemu-user)
missing=()
for package in "${packages[@]}"; do
    if [[ $(dpkg-query -W -f='${Status}' "$package" 2>/dev/null || true) != 'install ok installed' ]]; then
        missing+=("$package")
    fi
done

if ((${#missing[@]})); then
    apt=(apt-get)
    if [[ -x /usr/local/bin/cloud-agent-packages ]]; then
        apt=(/usr/local/bin/cloud-agent-packages)
    fi
    if ((EUID != 0)); then
        apt=(sudo -n "${apt[@]}")
    fi
    "${apt[@]}" update
    if [[ -x /usr/local/bin/cloud-agent-packages ]]; then
        "${apt[@]}" install "${missing[@]}"
    else
        "${apt[@]}" install -y --no-install-recommends "${missing[@]}"
    fi
fi

python3 -c 'import sys; assert sys.version_info >= (3, 11), "Python 3.11+ is required"'
