#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

firmware_dir="$(brew --prefix qemu)/share/qemu"
console=(-display none -monitor none -chardev stdio,id=console,signal=off -serial chardev:console)
installer=()

case "${1:-}" in
  "") ;;
  --gui)
    console=(-display cocoa -serial none)
    ;;
  --install)
    iso=${2:?Usage: start-vm.sh --install ISO}
    test -f "$iso"
    mkdir -p .local
    test -f .local/rocky.qcow2 || qemu-img create -f qcow2 .local/rocky.qcow2 10G
    test -f .local/rocky-vars.fd || cp "$firmware_dir/edk2-arm-vars.fd" .local/rocky-vars.fd
    installer=(
      -drive "if=none,id=cdrom,format=raw,media=cdrom,readonly=on,file=$iso"
      -device scsi-cd,drive=cdrom,bus=scsi0.0,bootindex=1
      -no-reboot
    )
    console=(-display cocoa -serial none)
    ;;
  *) printf 'Usage: %s [--gui | --install ISO]\n' "$0" >&2; exit 2 ;;
esac

exec qemu-system-aarch64 \
  -machine virt -accel hvf -cpu host \
  -smp 1 -m 4096 \
  -drive "if=pflash,unit=0,format=raw,readonly=on,file=$firmware_dir/edk2-aarch64-code.fd" \
  -drive if=pflash,unit=1,format=raw,file=.local/rocky-vars.fd \
  -drive if=virtio,format=qcow2,file=.local/rocky.qcow2 \
  -device virtio-scsi-pci,id=scsi0 \
  -nic user,model=virtio-net-pci,hostfwd=tcp:127.0.0.1:22320-:22 \
  -device virtio-gpu-pci \
  -device qemu-xhci -device usb-kbd -device usb-tablet \
  ${installer[@]+"${installer[@]}"} "${console[@]}"
