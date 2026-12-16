#pragma once
#include <cstdint>
#include <string>

namespace esphome::tpp06_local_relays {
// Fixed TPP06 hardware profile. No network, HA services, preference restore,
// shell commands, GPIO export, direction changes or buzzer writes.
class RelayEngine {
 public:
  virtual ~RelayEngine() { close_(); }
  void setup();
  void loop();
  void on_shutdown();
  void set_control_enabled(bool enabled) { enabled_ = enabled; }
  void set_input_device(const std::string &path) { input_device_ = path; }
  void set_indicators_follow_relay(bool follow) { indicators_follow_ = follow; }
  void set_key_channel(uint8_t key, uint8_t channel) { if (key < 3 && channel < 3) key_channel_[key] = channel; }
  void set_pulse_duration(uint8_t channel, uint32_t ms) { if (channel < 3) pulse_ms_[channel] = ms; }

  bool command(uint8_t channel, bool value);
  bool control_available() const { return ready_ && enabled_ && !faulted_ && !ownership_pending_; }

  bool ready() const { return ready_; }
  bool faulted() const { return faulted_; }
  bool relay_state(uint8_t channel) const { return channel < 3 && relay_state_[channel]; }
  const char *diagnostic() const { return diagnostic_; }
  const char *mute_state() const { return mute_state_; }
  int ownership_errno() const { return ownership_errno_; }
 protected:
  virtual uint32_t now_ms_() const = 0;
  virtual void on_relay_(uint8_t, bool) {}
  virtual void on_mute_(const char *) {}
  virtual void on_diagnostic_(const char *, bool) {}
  void publish_relay_(uint8_t channel, bool value) { relay_state_[channel] = value; on_relay_(channel, value); }
  void warning_(const char *message) { diagnostic_ = message; on_diagnostic_(message, true); }
  void clear_warning_() { diagnostic_ = "Ready"; on_diagnostic_(diagnostic_, false); }
  bool profile_valid_();
  enum class Ownership { CLEAR, STOCK, UNKNOWN };
  Ownership ownership_();
  bool check_ownership_();
  bool discard_pending_keys_();
  bool read_channel_(uint8_t channel, bool &value);
  bool resync_keys_();
  void resync_mute_();
  void publish_mute_(const char *state);
  void setup_indicators_();
  void update_indicator_(uint8_t channel, bool relay_state);
  void fault_(const char *message);
  void event_(uint16_t type, uint16_t code, int32_t value);
  void close_();
  static std::string gpio_path_(uint8_t channel, const char *attribute);
  bool relay_state_[3]{};
  const char *diagnostic_{"Not initialized"};
  const char *profile_error_{"Hardware profile check failed"};
  const char *mute_state_{"Indisponible"};
  bool started_{false};
  uint8_t key_channel_[3]{0, 1, 2};
  bool down_[3]{}, seen_press_[3]{};
  uint32_t last_press_[3]{};
  uint32_t pulse_ms_[3]{}, pulse_started_[3]{};
  bool pulse_active_[3]{};
  bool indicators_follow_{true}, indicator_available_[3]{}, indicator_written_[3]{}, indicator_state_[3]{};
  int indicator_max_[3]{};
  bool enabled_{false}, ready_{false}, faulted_{false}, dropped_{false};
  bool ownership_pending_{false};
  int ownership_errno_{0};
  uint32_t last_check_{0};
  int input_fd_{-1}, lock_fd_{-1};
  std::string input_device_{"/dev/input/event0"};
};
}  // namespace esphome::tpp06_local_relays
