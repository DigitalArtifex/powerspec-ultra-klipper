#!/usr/bin/env bash
# Raspberry Pi OS / Debian, using the same checkouts and venvs as KIAUH.
set -Eeuo pipefail
trap 'echo "Dependency installation failed at line $LINENO: $BASH_COMMAND" >&2' ERR

cd -- "$(dirname -- "$0")/.."
ks_dir="${KLIPPERSCREEN_DIR:-$HOME/KlipperScreen}"
ks_env="${KLIPPERSCREEN_ENV:-$HOME/.KlipperScreen-env}"
klippy_env="${KLIPPY_ENV:-$HOME/klippy-env}"
ks_req="$ks_dir/scripts/KlipperScreen-requirements.txt"
klippy_req=scripts/klippy-requirements.txt
if (( EUID == 0 )); then
    echo "Run as the KIAUH user. The script uses sudo for system packages." >&2
    exit 1
fi
for file in "$ks_req" "$klippy_req"; do
    [[ -r "$file" ]] || { echo "Checkout requirements missing: $file" >&2; exit 1; }
done

packages=(
    git unzip build-essential cmake pkg-config libncurses-dev libffi-dev libusb-1.0-0-dev
    python3 python3-dev python3-venv gcc-arm-none-eabi binutils-arm-none-eabi
    libnewlib-arm-none-eabi dfu-util stlink-tools usbutils util-linux
    cage seatd wayvnc wlr-randr dbus-daemon python3-pil
    fonts-dejavu-core libcairo2 libcairo2-dev python3-gi gir1.2-gtk-3.0
    libgirepository1.0-dev gir1.2-nm-1.0 librsvg2-common
)
manifest="$ks_dir/scripts/system-dependencies.json"
if [[ -f $manifest ]]; then
    declared=$(python3 - "$manifest" <<'PY'
import json, sys
with open(sys.argv[1]) as f:
    for pkg in json.load(f)['debian']:
        print(pkg)
PY
)
    while IFS= read -r pkg; do
        [[ -z $pkg ]] || packages+=("$pkg")
    done <<< "$declared"
fi
sudo apt-get update
sudo apt-get install -y "${packages[@]}"

for env_dir in "$klippy_env" "$ks_env"; do
    [[ -x "$env_dir/bin/python" ]] || python3 -m venv "$env_dir"
done
"$klippy_env/bin/python" -m pip install --prefer-binary -r "$klippy_req" Pillow CairoSVG
"$ks_env/bin/python" -m pip install --prefer-binary -r "$ks_req"
"$klippy_env/bin/python" -c 'import serial, cairosvg; from PIL import Image'
/usr/bin/python3 -c 'from PIL import Image'
"$ks_env/bin/python" -c 'import gi; gi.require_version("Gtk", "3.0"); from gi.repository import Gtk'
for cmd in cage wayvnc wlr-randr dfu-util st-info st-flash lsusb arm-none-eabi-gcc; do
    command -v "$cmd" >/dev/null || { echo "Missing after installation: $cmd" >&2; exit 1; }
done
echo "Klipper, Cage/KlipperScreen, display, and STM32 tool dependencies installed."
