#!/usr/bin/env bash
# Tries AURA in a virtual machine, with an empty disk you can install to.
#
#   scripts/run_qemu.sh [IMAGE]     start the live image
#   scripts/run_qemu.sh --installed start what you installed
set -euo pipefail
cd "$(dirname "$0")/.."

disk=aura-test-disk.qcow2
code=$(ls /usr/share/OVMF/OVMF_CODE_4M.fd /usr/share/edk2/x64/OVMF_CODE.4m.fd /usr/share/edk2/ovmf/OVMF_CODE.fd 2>/dev/null | head -1 || true)
command -v qemu-system-x86_64 >/dev/null && [ -n "$code" ] || {
    echo "Install QEMU and the OVMF firmware first." >&2
    exit 1
}

vars=aura-test-firmware.fd
[ -e "$vars" ] || cp "${code/CODE/VARS}" "$vars"
[ -e "$disk" ] || qemu-img create -f qcow2 "$disk" 60G

media=()
if [ "${1:-}" != --installed ]; then
    image=${1:-$(ls result-iso/iso/*.iso)}
    media=(-cdrom "$image" -boot d)
fi
fast=()
[ -w /dev/kvm ] && fast=(-enable-kvm -cpu host)

exec qemu-system-x86_64 "${fast[@]}" -machine q35 -smp 4 -m 6144 \
    -drive "if=pflash,format=raw,readonly=on,file=$code" -drive "if=pflash,format=raw,file=$vars" \
    -drive "if=virtio,format=qcow2,file=$disk" -device virtio-vga -nic user,model=virtio-net-pci "${media[@]}"
