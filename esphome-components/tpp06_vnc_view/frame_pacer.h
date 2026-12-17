#pragma once
#include <cstdint>

namespace esphome::tpp06_vnc_view {
// A completed VNC update (or a quiet receive interval) requests a presentation.
// Receiving individual tiles does not immediately invalidate LVGL.
// Bound presentations, not network reads. Never sleep inside the component.
class FramePacer {
 public:
  void request() { pending_ = true; }
  void reset() { pending_ = false; painted_ = false; }
  bool take(uint32_t now) {
    if (!pending_ || (painted_ && uint32_t(now - last_) < MIN_INTERVAL_MS)) return false;
    pending_ = false;
    painted_ = true;
    last_ = now;
    return true;
  }
  static constexpr uint32_t MIN_INTERVAL_MS = 16;

 private:
  uint32_t last_{0};
  bool pending_{false};
  bool painted_{false};
};
}  // namespace esphome::tpp06_vnc_view
