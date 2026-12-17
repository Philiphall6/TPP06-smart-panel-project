#include "local_relays.h"
#ifdef USE_HOST
#include "esphome/core/hal.h"
#include "esphome/core/log.h"
#if defined(USE_TPP06_MUTE_INPUT) || defined(USE_TPP06_RELAY_DIAGNOSTIC)
#include "esphome/components/text_sensor/text_sensor.h"
#endif
#ifdef USE_TPP06_RELAY_AVAILABILITY
#include "esphome/components/binary_sensor/binary_sensor.h"
#endif
namespace esphome::tpp06_local_relays {
void LocalRelays::setup() {
  if (adapter_started_) return;
  adapter_started_ = true;
  for (auto *relay : relays_) if (relay == nullptr) { fault_("Three switches required"); return; }
  adapter_ready_ = true;
  if (service_backend_) service_setup();
  else RelayEngine::setup();
  publish_available_();
}
void LocalRelays::loop() {
  if (!adapter_ready_) return;
  if (service_backend_) service_loop();
  else RelayEngine::loop();
  publish_available_();
}
void LocalRelays::on_shutdown() {
  if (service_backend_) service_shutdown();
  else RelayEngine::on_shutdown();
  adapter_ready_ = false;
  publish_available_();
}
bool LocalRelays::command(uint8_t channel, bool state) {
  const bool result = service_backend_ ?
      (control_available() && service_command(channel, state)) : RelayEngine::command(channel, state);
  publish_available_();
  return result;
}
uint32_t LocalRelays::now_ms_() const { return millis(); }
void LocalRelays::on_service_snapshot_(const tpp06_service::Reply &reply) {
  if (reply.available && !reply.fault)
    for (uint8_t i = 0; i < 3; ++i) on_relay_(i, reply.states[i]);
  // Retain the last switch states when unavailable; never invent OFF. The
  // separate availability sensor and control_available() gate UI commands.
  on_mute_(reply.available && reply.mute >= 0 ? (reply.mute ? "Actif" : "Inactif") : "Indisponible");
}
void LocalRelays::on_service_diagnostic_(const char *state, bool warning) {
  if (warning) on_mute_("Indisponible");
  on_diagnostic_(!warning && !enabled_ ? "Service observation only: remote control disabled" : state,
                 warning || !enabled_);
}
void LocalRelays::publish_available_() {
#ifdef USE_TPP06_RELAY_AVAILABILITY
  const bool available = control_available();
  if (available_sensor_ != nullptr && (!availability_published_ || last_availability_ != available)) {
    availability_published_ = true; last_availability_ = available;
    available_sensor_->publish_state(available);
  }
#endif
}
void LocalRelays::on_relay_(uint8_t channel, bool state) {
  if (relays_[channel] != nullptr) relays_[channel]->publish_state(state);
}
void LocalRelays::on_mute_(const char *state) {
#ifdef USE_TPP06_MUTE_INPUT
  if (mute_sensor_ != nullptr && mute_sensor_->state != state) mute_sensor_->publish_state(state);
#else
  (void) state;
#endif
}
void LocalRelays::on_diagnostic_(const char *state, bool warning) {
  if (warning) status_set_warning(state);
  else status_clear_warning();
#ifdef USE_TPP06_RELAY_DIAGNOSTIC
  if (diagnostic_sensor_ != nullptr && diagnostic_sensor_->state != state) diagnostic_sensor_->publish_state(state);
#endif
  if (last_diagnostic_ != state) {
    ESP_LOGI("tpp06_local_relays", "%s", state);
    last_diagnostic_ = state;
  }
}
void LocalRelays::dump_config() {
  ESP_LOGCONFIG("tpp06_local_relays", "Backend: %s; control: %s; diagnostic: %s",
                service_backend_ ? "linux_service" : "direct", YESNO(control_available()), diagnostic());
  ESP_LOGCONFIG("tpp06_local_relays", "Build contract: %s", build_contract_ == nullptr ? "legacy" : build_contract_);
}
void RelaySwitch::write_state(bool state) {
  if (parent_ != nullptr) parent_->command(channel_, state);
}
}  // namespace esphome::tpp06_local_relays
#endif
