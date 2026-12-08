#!/usr/bin/env bash
# KlipperScreen.service ExecStart override; Cage creates the Wayland socket.
set -eu
umask 077
export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"
if [[ ${1:-} != --session ]]; then
    unset DISPLAY WAYLAND_DISPLAY WAYLAND_SOCKET
    export WLR_BACKENDS=headless WLR_HEADLESS_OUTPUTS=1 WLR_RENDERER=pixman
    export GDK_BACKEND=wayland GDK_SCALE=1 GDK_DPI_SCALE=1
    exec cage -- "$0" --session
fi
: "${WAYLAND_DISPLAY:?Cage did not export its display}"
wlr-randr --output HEADLESS-1 --custom-mode 480x320 --scale 1
session=$(mktemp -d "$XDG_RUNTIME_DIR/powerspec-wayland.XXXXXX")
export POWERSPEC_RFB="$session/vnc"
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
    rm -rf -- "$session"
}
trap cleanup EXIT
trap 'exit 143' TERM
trap 'exit 130' INT
wayvnc -C /dev/null -S "$session/control" -o HEADLESS-1 -u "$POWERSPEC_RFB" &
vnc=$!
pids+=("$vnc")
for ((i=0; i<100; i++)); do
    [[ -S $POWERSPEC_RFB ]] && break
    kill -0 "$vnc" 2>/dev/null || { echo "wayvnc exited during startup" >&2; exit 1; }
    sleep .05
done
[[ -S $POWERSPEC_RFB ]] || { echo "Timed out waiting for wayvnc" >&2; exit 1; }
/usr/bin/python3 "$(dirname -- "$0")/powerspec-wayland.py" &
bridge=$!
pids+=("$bridge")
"${client[@]}" & pids+=("$!")
status=0
wait -n -p child || status=$?
case "$child" in
    "$vnc") name=wayvnc ;;
    "$bridge") name=framebuffer-bridge ;;
    *) name=KlipperScreen ;;
esac
echo "$name exited (status $status)" >&2
exit 1
