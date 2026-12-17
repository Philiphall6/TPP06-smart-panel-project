#pragma once
#include <cstdint>

namespace esphome::tpp06_vnc_view {
// Small deterministic policy, also tested without ESPHome, LVGL or networking.
struct ViewState {
  static constexpr uint32_t CONNECT_TIMEOUT_MS = 20000;
  bool active{false};
  bool connected{false};
  bool frame_seen{false};
  bool close_pending{false};
  uint32_t opened_at{0};

  bool open(uint32_t now) {
    if (active) return false;
    *this = ViewState{};
    active = true;
    opened_at = now;
    return true;
  }
  void lost() { if (active) close_pending = true; }
  bool must_close(uint32_t now, bool sleeping) const {
    return active && (sleeping || close_pending ||
                     ((!connected || !frame_seen) && uint32_t(now - opened_at) >= CONNECT_TIMEOUT_MS));
  }
  bool can_point(int x, int y) const {
    return active && connected && frame_seen && !close_pending && x >= 0 && x < 320 && y >= 0 && y < 424;
  }
  void close() { *this = ViewState{}; }
};
}  // namespace esphome::tpp06_vnc_view
