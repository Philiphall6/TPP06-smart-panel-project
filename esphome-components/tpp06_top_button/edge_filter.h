#pragma once
#include <cstdint>

namespace esphome::tpp06_top_button {
// No synthetic press from initial state, a reopened fd or SYN_DROPPED recovery.
class EdgeFilter {
 public:
  void set_both_edges(bool value) { both_edges_ = value; }
  void reset() { known_ = false; emitted_ = false; }
  void baseline(bool value) { state_ = value; known_ = true; emitted_ = false; }
  bool event(int value, uint32_t time_ms) {
    if (value != 0 && value != 1) return false;
    const bool next = value != 0;
    if (!known_) { baseline(next); return false; }
    if (next == state_) return false;
    state_ = next;
    if (!both_edges_ && !next) return false;
    if (emitted_ && uint32_t(time_ms - last_ms_) < 200) return false;
    emitted_ = true;
    last_ms_ = time_ms;
    return true;
  }
 private:
  bool both_edges_{false}, known_{false}, state_{false}, emitted_{false};
  uint32_t last_ms_{0};
};
}  // namespace esphome::tpp06_top_button
