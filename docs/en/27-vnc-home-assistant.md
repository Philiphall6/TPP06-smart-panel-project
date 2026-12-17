# Home Assistant dashboards on TPP06 through VNC

[Detailed French tutorial](../fr/27-vnc-home-assistant.md) · [Project](../../README.md)

ESPHome/LVGL remains on the panel. A browser on the HA server renders the
dashboard; VNC carries the image and touch input. The standalone relay service
does not depend on this connection.

1. Add the [MindFreeze add-on repository](https://github.com/MindFreeze/home-assistant-addons)
   to the HA application/add-on store, **not HACS**. Use the
   [direct repository link](https://my.home-assistant.io/redirect/supervisor_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2FMindFreeze%2Fhome-assistant-addons).
2. Install **VNC Web Browser**. Follow its [upstream instructions](https://github.com/MindFreeze/ha-vnc-web-browser).
3. Use a dedicated HA account and a dashboard URL accessible from the add-on.
   Set the VNC display to **320×424**, port **5901**, depth **16**,
   `view_only: false`, `pull_to_refresh: false` and browser scale factor 1.
4. Put the HA token in the add-on's `ha_access_token`, not in the VNC password.
   Use a separate random 8-ASCII-character VNC password; classic VNC only uses
   its first eight bytes. Store the same value as `tpp06_vnc_password` in your
   existing ESPHome secrets file. Never publish either secret.
5. In the complete release YAML, enable `esphome/packages/web-browser.yaml` in
   the existing package list. Add `tpp06_vnc_host` (HA LAN IP),
   `tpp06_vnc_port: "5901"` and `tpp06_vnc_return_bar_height: "32"` to substitutions.
   Keep your device identity, API key and commissioned relay settings.
6. Validate, compile and upload through ESPHome Device Builder. Touch the HA
   logo or press **Ouvrir Home Assistant** in HA. The local **Retour ESPHome**
   line works without the VNC server.

The physical display is 320×480, but the VNC framebuffer stays 320×424 even
when the return line is shortened. Use one column, simple cards and limited
animations. Vertical gestures scroll; horizontal gestures require dashboard
support to switch views. No phone-level smoothness guarantee.

Keep VNC on a trusted LAN: classic VNC does not encrypt the session. Do not
expose it or unauthenticated CDP debugging ports on the Internet. Browser kiosk
mode hides Chromium controls, not automatically the HA sidebar.
