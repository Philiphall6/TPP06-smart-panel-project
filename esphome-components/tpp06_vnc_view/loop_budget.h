#pragma once
#include <cstdint>

namespace esphome::tpp06_vnc_view {
// Shorter *sleep*, not a busy loop or an extra thread. Borrow the main-loop
// interval only while the browser is open; restore the prior user setting.
class BrowserLoopBudget {
 public:
  template<class AppType> void acquire(AppType &app) {
    if (owned_) return;
    previous_ = app.get_loop_interval();
    if (previous_ <= INTERVAL_MS) return;
    app.set_loop_interval(INTERVAL_MS);
    owned_ = true;
  }
  template<class AppType> void release(AppType &app) {
    if (!owned_) return;
    // Do not overwrite a change made by another component during the session.
    if (app.get_loop_interval() == INTERVAL_MS) app.set_loop_interval(previous_);
    owned_ = false;
  }
  static constexpr uint32_t INTERVAL_MS = 8;
 private:
  uint32_t previous_{0};
  bool owned_{false};
};
}  // namespace esphome::tpp06_vnc_view
