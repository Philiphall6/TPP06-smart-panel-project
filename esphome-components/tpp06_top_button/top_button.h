#pragma once
#ifdef USE_HOST
#include "esphome/core/component.h"
#include "esphome/core/automation.h"
#include "edge_filter.h"
#include <string>

namespace esphome::tpp06_top_button {
class TopButton : public Component {
 public:
  void setup() override;
  void loop() override;
  void on_shutdown() override;
  void set_input_device(const std::string &value) { input_device_ = value; }
  void set_both_edges(bool value) { edge_.set_both_edges(value); }
  void add_on_press_callback(std::function<void()> callback) { press_.add(std::move(callback)); }
 protected:
  bool open_();
  bool baseline_();
  void close_();
  int fd_{-1};
  bool dropped_{false};
  uint32_t last_attempt_{0};
  std::string input_device_{"/dev/input/event0"};
  EdgeFilter edge_;
  CallbackManager<void()> press_;
};
class PressTrigger : public Trigger<> {
 public:
  explicit PressTrigger(TopButton *parent) {
    parent->add_on_press_callback([this]() { this->trigger(); });
  }
};
}  // namespace esphome::tpp06_top_button
#endif
