#!/usr/bin/env bash
# Install the PowerSpec Ultra Klipper host and headless KlipperScreen on Debian/Pi OS.
set -Eeuo pipefail
trap 'echo "Installation failed at line $LINENO: $BASH_COMMAND" >&2' ERR
fail() { echo "ERROR: $*" >&2; exit 1; }
if [[ ${1:-} == --help ]]; then
    echo "Usage: bash install-powerspec-ultra.sh [path/to/printer.cfg]"
    exit 0
fi
(( EUID != 0 && $# <= 1 )) || fail "Run as the printer user, with at most one printer.cfg path."
repo="$HOME/klipper"
data="$HOME/printer_data"
ks="$HOME/KlipperScreen"
export KLIPPERSCREEN_DIR="$ks" KLIPPERSCREEN_ENV="$HOME/.KlipperScreen-env" KLIPPY_ENV="$HOME/klippy-env"
for f in tools/install_dependencies.sh tools/powerspec-screen.sh tools/powerspec-wayland.py klippy/extras/ili9488.py klippy/klippy.py; do
    [[ -r "$repo/$f" ]] || fail "Missing $repo/$f. Install the PowerSpec Klipper fork first."
done
[[ -x "$repo/tools/powerspec-screen.sh" ]] || fail "The fork's powerspec-screen.sh needs execute permission."
profile=${1:-"$repo/profiles/printer.cfg"}
shopt -s nullglob
tones=("$repo"/sounds/*.tone)
(( ${#tones[@]} )) || fail "No .tone files found in $repo/sounds"
mkdir -p "$data"/{config/sounds,logs,comms,gcodes,systemd}
if [[ ! -e "$data/config/printer.cfg" && ! -L "$data/config/printer.cfg" ]]; then
    [[ -s "$profile" && -r "$profile" ]] || fail "Cannot read printer profile: $profile"
    cp -n -- "$profile" "$data/config/printer.cfg"
fi
for tone in "${tones[@]}"; do
    dest="$data/config/sounds/${tone##*/}"
    if [[ ! -e "$dest" && ! -L "$dest" ]]; then
        cp -n -- "$tone" "$dest"
    fi
done
sudo -v
if [[ ! -d "$ks" ]]; then
    git clone https://github.com/KlipperScreen/KlipperScreen.git "$ks"
fi
# Allow the screen environment to import Debian's python3-gi bindings.
if [[ ! -x "$KLIPPERSCREEN_ENV/bin/python" ]]; then
    sudo apt-get update
    sudo apt-get install -y python3-venv
    python3 -m venv --system-site-packages "$KLIPPERSCREEN_ENV"
fi
bash "$repo/tools/install_dependencies.sh"

tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
user=$(id -un)
cat > "$tmp/klipper.service" <<UNIT
[Unit]
Description=Klipper 3D Printer Firmware
After=network.target

[Service]
Type=simple
User=$user
WorkingDirectory="$HOME/klipper"
ExecStart="$HOME/klippy-env/bin/python" "$HOME/klipper/klippy/klippy.py" "$HOME/printer_data/config/printer.cfg" -I "$HOME/printer_data/comms/klippy.serial" -l "$HOME/printer_data/logs/klippy.log" -a "$HOME/printer_data/comms/klippy.sock"
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
UNIT
cat > "$tmp/KlipperScreen.service" <<UNIT
[Unit]
Description=KlipperScreen
After=klipper.service network.target

[Service]
User=$user
ExecStart="$repo/tools/powerspec-screen.sh"
Restart=on-failure
RestartSec=3

[Install]
WantedBy=multi-user.target
UNIT
for unit in klipper.service KlipperScreen.service; do
    state=$(systemctl show "$unit" -p LoadState --value) || [[ $state == not-found ]]
    if [[ $state == not-found ]]; then
        sudo install -m 0644 "$tmp/$unit" "/etc/systemd/system/$unit"
    elif [[ $state != loaded ]]; then
        fail "$unit is $state; inspect the existing unit."
    fi
done
cat > "$tmp/90-powerspec-wayland.conf" <<UNIT
[Unit]
ConditionPathExists=

[Service]
User=$user
Environment="HOME=$HOME"
Environment=XDG_RUNTIME_DIR=/run/powerspec-screen
RuntimeDirectory=powerspec-screen
RuntimeDirectoryMode=0700
ExecStart=
ExecStart="$repo/tools/powerspec-screen.sh"
ExecStartPost=
TTYReset=no
TTYVHangup=no
TTYVTDisallocate=no
UNIT
drop=/etc/systemd/system/KlipperScreen.service.d
sudo install -d "$drop"
sudo install -m 0644 "$tmp/90-powerspec-wayland.conf" "$drop/"
sudo systemctl daemon-reload
sudo systemctl enable klipper.service KlipperScreen.service
if [[ -s "$data/config/printer.cfg" ]]; then
    sudo systemctl start klipper.service
    sudo systemctl restart KlipperScreen.service
else
    echo "Install your printer.cfg and its includes under $data/config before starting the services."
fi
echo 'Set frontend: klipperscreen in the active [ili9488] section. Restart Klipper after editing.'
echo 'KlipperScreen connects to your Moonraker instance. Check logs with: journalctl -u KlipperScreen -b -n 60'
