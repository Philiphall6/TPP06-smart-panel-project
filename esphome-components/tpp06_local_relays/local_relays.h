#pragma once
#ifdef USE_HOST
#include "relay_engine.h"
#include "service_client.h"
#include "esphome/core/component.h"
#include "esphome/components/switch/switch.h"
namespace esphome::text_sensor { class TextSensor; }
namespace esphome::binary_sensor { class BinarySensor; }
namespace esphome::tpp06_local_relays {
class LocalRelays;
class RelaySwitch : public switch_::Switch {
 public:
  void set_parent(LocalRelays *parent, uint8_t channel) { parent_ = parent; channel_ = channel; }
 protected:
  void write_state(bool state) override;
  LocalRelays *parent_{nullptr};
  uint8_t channel_{0};
};
// Existing direct-mode YAML is unchanged. The Linux service uses RelayEngine
// without this ESPHome adapter, with exactly the same exclusive hardware lock.
class LocalRelays : public Component, public RelayEngine, protected RelayServiceClient {
 public:
  void setup() override;
  void loop() override;
  void on_shutdown() override;
  void dump_config() override;
  void set_build_contract(const char *contract) { build_contract_ = contract; }
  void set_service_backend(bool enabled) { if (!adapter_started_) service_backend_ = enabled; }
  bool command(uint8_t channel, bool state);
  bool control_available() const {
    return service_backend_ ? (adapter_ready_ && enabled_ && service_available()) : RelayEngine::control_available();
  }
  const char *diagnostic() const {
    return service_backend_ ? service_diagnostic() : RelayEngine::diagnostic();
  }
  float get_setup_priority() const override { return setup_priority::HARDWARE; }
  void set_mute_sensor(text_sensor::TextSensor *sensor) { mute_sensor_ = sensor; }
  void set_diagnostic_sensor(text_sensor::TextSensor *sensor) { diagnostic_sensor_ = sensor; }
  void set_available_sensor(binary_sensor::BinarySensor *sensor) { available_sensor_ = sensor; }
  void set_relay(uint8_t channel, RelaySwitch *relay) {
    if (channel < 3) { relays_[channel] = relay; relay->set_parent(this, channel); }
  }
 protected:
  uint32_t now_ms_() const override;
  void on_relay_(uint8_t channel, bool state) override;
  void on_mute_(const char *state) override;
  void on_diagnostic_(const char *state, bool warning) override;
  void on_service_snapshot_(const tpp06_service::Reply &reply) override;
  void on_service_diagnostic_(const char *state, bool warning) override;
  void publish_available_();
  RelaySwitch *relays_[3]{};
  text_sensor::TextSensor *mute_sensor_{nullptr};
  text_sensor::TextSensor *diagnostic_sensor_{nullptr};
  binary_sensor::BinarySensor *available_sensor_{nullptr};
  bool service_backend_{false}, adapter_started_{false}, adapter_ready_{false};
  bool availability_published_{false}, last_availability_{false};
  std::string last_diagnostic_;
  const char *build_contract_{nullptr};
};
}  // namespace esphome::tpp06_local_relays
#endif
