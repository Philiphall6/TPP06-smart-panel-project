# v0.2 preparation — ESPHome 2026.12, assistant and local controls

This development branch targets [ESPHome 2026.12.0](https://github.com/esphome/esphome/releases/tag/2026.12.0).
It is **not a stable release or a universal hardware qualification**. No test
firmware was uploaded. See the [detailed French qualification notes](../fr/26-compatibilite-esphome-2026-12.md).

- Added the preference backend `sync() const` method required by ESPHome 2026.12,
  preserving the existing atomic persistence and error handling.
- Framebuffer driver uses the new `draw_pixels_internal()` API from 2026.11,
  retaining the older API path. RGB565/BGR565 bulk copies remain tested and
  active clipping uses the new API's per-pixel fallback.
- The relay engine falls back from libc `/proc` iteration to `getdents64`/`getdents`
  only on `ENOSYS`. Permission/read errors still prevent GPIO ownership; stock
  Tuya exclusion remains active. This is not a change to every `/proc` reader.
- Includes the independent Linux relay service, relay diagnostics, VNC rendering
  and gesture improvements, local return bar, optional top settings button and
  temporary Wi-Fi radio control. These require their documented configuration
  and, where applicable, a separate Linux service installation.
- Desktop assistant updated to `0.2.0-dev`: reports relay backend/control and
  read-only runtime-preflight capability from ELF, without executing the program.
  Rejects a relay daemon mistaken for screen firmware and a service-client
  firmware in the initial setup path, which does not install its required daemon.
  ELF capability claims are not signatures or hardware certification.

Regression tests and static ARMv5 builds cover both `direct` and `linux_service`
configurations with VNC and the top button. Native relay fallback tests cover
legacy dirents, malformed data, interruptions, read errors and stock ownership.
The compiled daemon was run under QEMU in help-only mode, not against hardware.
CI checks ESPHome 2026.11.2 and 2026.12.0; inspect its actual result independently.

The independent daemon handles physical keys without HA, Wi-Fi or the UI
process. Direct mode remains inside ESPHome. **An OTA alone does not install
or replace the Linux daemon.** Public examples default to observation; retain
commissioned settings and private identity when updating an existing panel.

Before a stable release: qualify the new build on the real kernel, all keys and
indicators, offline/cold starts, UI failure, VNC gestures and local return,
OTA/storage, and the real-Windows/fresh-panel assistant workflow. The direct
driver supports `key_map: [3, 2, 1]`; the current independent service only accepts
`[1, 2, 3]`, so a differently wired variant needs additional work.

Keep one lean installation ZIP with the assistant, entry YAML, Linux scripts,
logo and instructions. Driver/page sources remain external imports. Development
branch imports are mutable; freeze them to the selected tag for the stable
package. Never distribute private captures, dumps, secrets or personal firmware.
