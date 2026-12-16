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
