#!/usr/bin/env bash
# KlipperScreen.service ExecStart override. Run as the same user as Klipper.
set -eu
if [[ ${1:-} != --session ]]; then
    exec xvfb-run -a -s '-screen 0 480x320x24 -dpi 96 -s 0 -nolisten tcp -noreset' \
        dbus-run-session -- "$0" --session
fi
export GDK_BACKEND=x11 GDK_SCALE=1 GDK_DPI_SCALE=1
unset WAYLAND_DISPLAY
# Use the launcher and arguments installed by KIAUH/KlipperScreen.
if [[ -n ${KS_XCLIENT:-} ]]; then
    read -r -a client <<< "$KS_XCLIENT"
else
    client=("$HOME/.KlipperScreen-env/bin/python" "$HOME/KlipperScreen/screen.py")
fi
pids=()
cleanup() {
    if (( ${#pids[@]} )); then
        kill "${pids[@]}" 2>/dev/null || true
        wait "${pids[@]}" 2>/dev/null || true
    fi
}
trap cleanup EXIT
trap 'exit 143' TERM
trap 'exit 130' INT
matchbox-window-manager -use_titlebar no & pids+=("$!")
/usr/bin/python3 "$(dirname -- "$0")/powerspec-x11.py" & pids+=("$!")
"${client[@]}" & pids+=("$!")
wait -n
exit 1
