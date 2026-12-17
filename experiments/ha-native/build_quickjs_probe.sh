#!/bin/sh
# Local build only. Downloading, transferring and running are explicit steps.
set -eu
if [ "$#" -ne 3 ]; then
  echo "Usage: $0 QUICKJS_SOURCE COMPILER OUTPUT" >&2
  exit 2
fi
probe_source=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
qjs_source=$(CDPATH= cd -- "$1" && pwd)
qjs_compiler=$2
qjs_output=$3
test -f "$qjs_source/quickjs.c"
if [ "$(tr -d '\r\n' < "$qjs_source/VERSION")" != "2026-06-04" ]; then
  echo "This experiment requires the reviewed QuickJS 2026-06-04 source and patch." >&2
  exit 2
fi
"$qjs_compiler" -Os -fwrapv -ffunction-sections -fdata-sections \
  -D_GNU_SOURCE -DTPP06_CUSTOM_ALLOCATOR_ONLY -DCONFIG_VERSION='"2026-06-04"' \
  -I"$qjs_source" "$probe_source/quickjs_probe.c" \
  "$qjs_source/quickjs.c" "$qjs_source/dtoa.c" \
  "$qjs_source/libregexp.c" "$qjs_source/libunicode.c" "$qjs_source/cutils.c" \
  -Wl,--gc-sections -static -s -lm -lpthread -latomic -o "$qjs_output"
