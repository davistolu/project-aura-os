#!/usr/bin/env bash
# Builds the AURA live image. Needs Linux (or WSL) with Nix, and about 30 GB of free space.
set -euo pipefail
cd "$(dirname "$0")/.."

if ! command -v nix >/dev/null; then
    echo "Nix is not installed. See https://nixos.org/download" >&2
    exit 1
fi

nix --extra-experimental-features 'nix-command flakes' build -L ./nix#iso --out-link result-iso
image=$(readlink -f result-iso/iso/*.iso)
echo
echo "Your image: $image"
echo "Try it with: scripts/run_qemu.sh"
echo "To put it on a USB stick, see docs/install.md"
