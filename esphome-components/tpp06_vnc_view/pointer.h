#pragma once
#include <cstdint>
#include <cstdlib>

namespace esphome::tpp06_vnc_view {
// RFB carries mouse events, not native touch. Defer a click until intent is
// known: vertical swipe -> wheel, horizontal swipe -> mouse drag (HA swipe_nav).
// No synthetic click after scrolling, leaving the viewport or losing contact.
class PointerGesture {
 public:
  static constexpr int SLOP = 10, SCROLL_STEP = 24;
  static constexpr uint32_t HOLD_MS = 350;
  enum class Mode { IDLE, PENDING, DRAG, SCROLL };
  bool active() const { return mode_ != Mode::IDLE; }
  template<typename Send> void press(int x, int y, uint32_t now, Send send) {
    cancel(send);
    mode_ = Mode::PENDING;
    start_x_ = last_x_ = x;
    start_y_ = last_y_ = y;
    started_ = now;
  }
  template<typename Send> void move(int x, int y, uint32_t now, Send send) {
    if (!active()) return;
    if (mode_ == Mode::PENDING) {
      const int dx = std::abs(x - start_x_), dy = std::abs(y - start_y_);
      if (dy >= SLOP && dy > dx) mode_ = Mode::SCROLL;
      else if (dx >= SLOP || uint32_t(now - started_) >= HOLD_MS) {
        if (!send(start_x_, start_y_, 1)) { reset_(); return; }
        mouse_down_ = true;
        mode_ = Mode::DRAG;
      } else return;
    }
    if (mode_ == Mode::SCROLL) {
      if (wheel_down_) {
        if (!send(start_x_, start_y_, 0)) return;
        wheel_down_ = false;
      }
      // Finger up means content down: X11/RFB wheel_down is bit 4 (16).
      scroll_ += last_y_ - y;
      last_x_ = x;
      last_y_ = y;
      if (scroll_ > SCROLL_STEP * 3) scroll_ = SCROLL_STEP * 3;
      if (scroll_ < -SCROLL_STEP * 3) scroll_ = -SCROLL_STEP * 3;
      for (int n = 0; n < 3 && std::abs(scroll_) >= SCROLL_STEP; ++n) {
        const uint8_t button = scroll_ > 0 ? 16 : 8;
        if (!send(start_x_, start_y_, button)) { scroll_ = 0; break; }
        wheel_down_ = true;
        scroll_ += scroll_ > 0 ? -SCROLL_STEP : SCROLL_STEP;
        if (!send(start_x_, start_y_, 0)) return;  // release retried by cancel/release
        wheel_down_ = false;
      }
      return;
    }
    if (mode_ == Mode::DRAG && (x != last_x_ || y != last_y_)) {
      if (send(x, y, 1)) { last_x_ = x; last_y_ = y; }
    }
  }
  template<typename Send> void release(Send send) {
    if (mode_ == Mode::PENDING) {
      mouse_down_ = send(start_x_, start_y_, 1);
    }
    cancel(send);
  }
  template<typename Send> void cancel(Send send) {
    if (wheel_down_) send(start_x_, start_y_, 0);
    else if (mouse_down_) send(last_x_, last_y_, 0);
    reset_();
  }
 private:
  void reset_() { mode_ = Mode::IDLE; mouse_down_ = wheel_down_ = false; scroll_ = 0; }
  Mode mode_{Mode::IDLE};
  int start_x_{0}, start_y_{0}, last_x_{0}, last_y_{0}, scroll_{0};
  uint32_t started_{0};
  bool mouse_down_{false}, wheel_down_{false};
};
}  // namespace esphome::tpp06_vnc_view
