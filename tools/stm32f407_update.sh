#!/usr/bin/env bash
# Run as the Klipper checkout owner while the printer is idle and cold.
set -Eeuo pipefail

fail() { echo "ERROR: $*" >&2; exit 1; }

on_exit() {
    local status=$?
    if (( status != 0 )); then
        echo "Update stopped at: $step (exit $status)." >&2
        case "$phase" in
            dfu) echo "No flash write started. If still in DFU, power-cycle the board and run: sudo systemctl start klipper" >&2 ;;
            writing) echo "Flash completion is unverified. Keep Klipper stopped; check DFU and retry before using the printer." >&2 ;;
            reboot) echo "Flash command succeeded. Check USB enumeration and klipper.service before retrying a flash." >&2 ;;
        esac
    fi
}

run_step() {
    step=$1
    shift
    echo "==> $step"
    "$@"
}

dfu_device() {
    local listing
    listing=$(lsusb -d 0483:df11) || return 1
    [[ -n $listing && $listing != *$'\n'* ]] || return 1
    printf '%s\n' "$listing"
}

main() {
    step=preflight
    phase=initial
    trap on_exit EXIT
    trap 'exit 130' INT
    trap 'exit 143' TERM
    cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
    local repo gitdir cmd before target serial
    repo=$(git rev-parse --show-toplevel)
    [[ $PWD -ef $repo ]] || fail "Run the script from its tools directory in the Klipper checkout."
    gitdir=$(git rev-parse --absolute-git-dir)
    for cmd in bash make lsusb dfu-util sudo systemctl flock python3; do
        command -v "$cmd" >/dev/null || fail "Missing command: $cmd"
    done
    exec 9>"$gitdir/stm32f407-update.lock"
    flock -n 9 || fail "Another firmware update is running."
    [[ -r tools/stm32f407_enable_dfu.sh && -s .config ]] || fail "DFU helper or existing MCU .config missing."
    git rev-parse --verify '@{upstream}' >/dev/null || fail "Set the current branch's upstream before updating."
    shopt -s nullglob
    local devices=(/dev/serial/by-id/usb-Klipper_stm32f407*)
    before=$(lsusb) || fail "Cannot enumerate USB devices."
    if [[ $before == *0483:df11* ]]; then
        dfu_device >/dev/null && (( ${#devices[@]} == 0 )) ||
            fail "Ambiguous target: disconnect other DFU devices."
        serial=''
    else
        (( ${#devices[@]} == 1 )) || fail "Expected exactly one Klipper STM32F407."
        serial=${devices[0]}
    fi

    run_step "Stop Klipper" sudo systemctl stop klipper
    phase=dfu
    run_step "Enter DFU" bash tools/stm32f407_enable_dfu.sh
    step="Verify DFU target"
    target=$(dfu_device) || fail "Expected exactly one 0483:df11 device."
    run_step "Pull current branch" git pull --ff-only
    step="Validate build configuration"
    grep -qx 'CONFIG_MACH_STM32F407=y' .config &&
        grep -qx 'CONFIG_STM32_FLASH_START_0000=y' .config ||
        fail "Expected STM32F407 with no bootloader offset."
    run_step "Build firmware" make
    step="Validate firmware image"
    python3 - <<'PY'
from pathlib import Path
import struct
image = Path("out/klipper.bin").read_bytes()
if not 8 < len(image) <= 1024 * 1024:
    raise SystemExit("Invalid image size")
sp, reset = struct.unpack_from("<II", image)
ram = 0x20000000 < sp <= 0x20020000 or 0x10000000 < sp <= 0x10010000
if not ram or sp % 4 or not reset & 1 or not 0x08000000 <= reset-1 < 0x08000000+len(image):
    raise SystemExit("Invalid stack or reset vector for this F407 flash layout")
PY
    step="Recheck DFU target"
    [[ $(dfu_device) == "$target" ]] || fail "DFU device changed during build."
    phase=writing
    run_step "Flash internal memory" sudo dfu-util -d 0483:df11 -a 0 -s 0x08000000:leave -D out/klipper.bin
    phase=reboot
    step="Wait for Klipper USB"
    local attempt
    for ((attempt=0; attempt<20; attempt++)); do
        devices=(/dev/serial/by-id/usb-Klipper_stm32f407*)
        if [[ -n $serial && -e $serial ]] ||
            [[ -z $serial && ${#devices[@]} == 1 && -e ${devices[0]} ]]; then
            break
        fi
        sleep 1
    done
    (( attempt < 20 )) || fail "STM32F407 did not reappear within 20 seconds."
    run_step "Start Klipper" sudo systemctl start klipper
    run_step "Verify service" systemctl is-active --quiet klipper
    echo "Firmware flashed; Klipper USB returned and klipper.service is active."
}
main "$@"
