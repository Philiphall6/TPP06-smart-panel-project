#!/bin/sh
# TPP06_RELAY_BOOT_V2 — candidate, never installed by an ESPHome firmware OTA.
# No-argument/default action is read-only status. No stop/restart/kill command.
BASE=${TPP06_BASE:-/data/tpp06-cutter}
RELAY_DIR=$BASE/relay-service
RELAY_BIN=$RELAY_DIR/tpp06-relay-service
RELAY_MARKER=$RELAY_DIR/commissioned

# BEGIN TPP06_RELAY_FILE_CHECKS_V1
# Read-only compatibility layer. Keep the embedded copies in both boot scripts
# identical (tested). Never replace /bin/busybox or create system applet links.
relay_file_checks_init() {
    relay_file_tool=
    if command -v stat >/dev/null 2>&1 && command -v sha256sum >/dev/null 2>&1; then
        relay_file_probe=$(printf abc | command sha256sum) || return 1
        [ "${relay_file_probe%% *}" = ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad ] || return 1
        command stat -c '%u:%a:%h:%s' / >/dev/null 2>&1 || return 1
        return 0
    fi
    relay_file_dir=${TPP06_RELAY_TOOLS_DIR:-/data/tpp06-relay-tools}
    relay_file_tool=$relay_file_dir/busybox
    [ -d "$relay_file_dir" ] && [ ! -L "$relay_file_dir" ] &&
        [ -f "$relay_file_tool" ] && [ ! -L "$relay_file_tool" ] &&
        [ -x "$relay_file_tool" ] || return 1
    # Bootstrap corruption check using the stock applet; NOT authentication.
    # The installer must first compare a complete read-back with the PC's
    # pinned SHA-256, before ever executing this tool. Root remains trusted.
    relay_file_probe=$(command md5sum "$relay_file_tool") || return 1
    [ "${relay_file_probe%% *}" = a64974c6ab29d50735cf9d027358ae3a ] || return 1
    [ "$("$relay_file_tool" stat -c '%u:%a' "$relay_file_dir")" = 0:700 ] || return 1
    [ "$("$relay_file_tool" stat -c '%u:%a:%h:%s' "$relay_file_tool")" = 0:700:1:1109128 ] || return 1
    relay_file_probe=$("$relay_file_tool" sha256sum "$relay_file_tool") || return 1
    [ "${relay_file_probe%% *}" = 514d3d76e49b9e1ef65fb1a3b3ab838925f026632329a057e2e369a99ca67c78 ]
}

relay_stat() {
    if [ -n "$relay_file_tool" ]; then
        "$relay_file_tool" stat "$@"
    else
        command stat "$@"
    fi
}

relay_sha256sum() {
    if [ -n "$relay_file_tool" ]; then
        "$relay_file_tool" sha256sum "$@"
    else
        command sha256sum "$@"
    fi
}
# END TPP06_RELAY_FILE_CHECKS_V1

relay_private_file() {
    [ -f "$1" ] && [ ! -L "$1" ] &&
        [ "$(relay_stat -c '%u:%a:%h' "$1" 2>/dev/null)" = "0:$2:1" ]
}

relay_commission_valid() {
    [ "$(id -u)" = 0 ] || return 1
    relay_file_checks_init || return 1
    [ -d "$RELAY_DIR" ] && [ ! -L "$RELAY_DIR" ] &&
        [ "$(relay_stat -c '%u:%a' "$RELAY_DIR" 2>/dev/null)" = 0:700 ] || return 1
    relay_private_file "$RELAY_MARKER" 600 || return 1
    [ "$(wc -c < "$RELAY_MARKER")" = 88 ] || return 1
    [ "$(sed -n '1p' "$RELAY_MARKER")" = TPP06_RELAY_SERVICE_V2 ] || return 1
    relay_expected=$(sed -n '2p' "$RELAY_MARKER")
    [ "${#relay_expected}" = 64 ] || return 1
    case "$relay_expected" in *[!0-9a-f]*) return 1 ;; esac
    relay_private_file "$RELAY_BIN" 700 && [ -x "$RELAY_BIN" ] || return 1
    relay_actual=$(relay_sha256sum "$RELAY_BIN") || return 1
    [ "${relay_actual%% *}" = "$relay_expected" ] || return 1
    # Commissioning records apply to this Linux service, not an ESPHome version.
    # UI updates do not change this digest or reset the service's crash budget.
    [ -e "$BASE/no_stock_fallback" ] || return 1
    [ "$(sed -n '1p' "$BASE/boot_policy")" = persistent ] &&
        [ "$(sed -n '1p' "$BASE/network_mode")" = isolated ] &&
        [ "$(sed -n '1p' "$BASE/local_control_confirmed")" = yes ] &&
        [ "$(sed -n '1p' "$BASE/persistent_confirmed")" = yes ] &&
        [ "${TPP06_SESSION_SECONDS:-0}" = 0 ]
}

relay_start_commissioned() {
    if ! relay_commission_valid; then
        echo 'Relay commissioning absent, invalid or incompatible; no service started.' >&2
        return 1
    fi
    # A healthy existing service is retained. A second supervisor cannot acquire
    # its private lock, even if the first one has latched a maintenance fault.
    "$RELAY_BIN" --status >/dev/null 2>&1 && return 0
    "$RELAY_BIN" --supervise-switch </dev/null >/dev/null 2>&1 &
    relay_attempt=0
    while [ "$relay_attempt" -lt 6 ]; do
        "$RELAY_BIN" --status >/dev/null 2>&1 && return 0
        sleep 1
        relay_attempt=$((relay_attempt + 1))
    done
    echo 'Relay service not ready; inspect local socket and supervisor.state. No restart forced.' >&2
    return 1
}

case "${1:-status}" in
    start-commissioned) relay_start_commissioned ;;
    status)
        relay_commission_valid || exit 1
        "$RELAY_BIN" --status
        ;;
    check-client)
        relay_commission_valid || exit 1
        "$RELAY_BIN" --check-client "$BASE/esphome/esphome"
        ;;
    *) echo 'Usage: tpp06-relay-start.sh [status|check-client|start-commissioned]' >&2; exit 2 ;;
esac
