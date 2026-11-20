#!/usr/bin/env bash
set -eu

cd "$(dirname "$0")"

exec qemu-system-aarch64 \
  -machine virt -accel hvf -cpu host \
  -smp 1 -m 4096 \
  -drive if=pflash,unit=0,format=raw,readonly=on,file=/opt/homebrew/opt/qemu/share/qemu/edk2-aarch64-code.fd \
  -drive if=pflash,unit=1,format=raw,file=.local/rocky-vars.fd \
  -drive if=virtio,format=qcow2,file=.local/rocky.qcow2 \
  -device virtio-scsi-pci,id=scsi0 \
  -nic user,model=virtio-net-pci,hostfwd=tcp:127.0.0.1:22320-:22 \
  -device virtio-gpu-pci \
  -device qemu-xhci -device usb-kbd -device usb-tablet \
  -display none -monitor none \
  -chardev stdio,id=console,signal=off -serial chardev:console
