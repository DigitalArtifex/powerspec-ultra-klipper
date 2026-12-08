#!/usr/bin/env bash
# Run on the Pi while the printer is idle and cold.
set -euo pipefail

cd -- "$(dirname -- "$0")/.."
python="$HOME/klippy-env/bin/python"
[[ -x "$python" ]] || python=python3
command -v lsusb >/dev/null || { echo "Install usbutils for lsusb." >&2; exit 1; }
if lsusb -d 0483:df11; then
    echo "An STM32 is already in DFU mode."
    exit 0
fi

shopt -s nullglob
devices=(/dev/serial/by-id/usb-Klipper_stm32f407*)
if (( ${#devices[@]} != 1 )); then
    echo "Expected one Klipper STM32F407 USB serial device; found ${#devices[@]}." >&2
    exit 1
fi

cd scripts
"$python" -c 'from flash_usb import enter_bootloader'
sudo systemctl stop klipper
if sudo "$(command -v "$python")" -c 'import sys, flash_usb; flash_usb.enter_bootloader(sys.argv[1])' "${devices[0]}"; then
    for attempt in {1..10}; do
        if lsusb -d 0483:df11; then
            echo "DFU ready. After flashing, run: sudo systemctl start klipper"
            exit 0
        fi
        sleep 1
    done
fi
echo "DFU was not detected. Restarting Klipper." >&2
sudo systemctl start klipper
exit 1
