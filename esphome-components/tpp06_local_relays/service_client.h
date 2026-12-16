#pragma once
#include "service_protocol.h"
#include <cstdint>
#include <string>
#include <sys/types.h>

namespace esphome::tpp06_local_relays {
// No hardware access. The client never starts/stops the service, takes its GPIO
// lock, restores outputs, retries SET, or falls back to the direct driver.
class RelayServiceClient {
 public:
  virtual ~RelayServiceClient() { service_close_(); }
  void service_setup();
  void service_loop();
  void service_shutdown();
  bool service_command(uint8_t channel, bool value);
  bool service_available() const;
  const char *service_diagnostic() const { return service_diagnostic_.c_str(); }
 protected:
  virtual uint32_t now_ms_() const = 0;
  virtual void on_service_snapshot_(const tpp06_service::Reply &) {}
  virtual void on_service_diagnostic_(const char *, bool) {}
 private:
  bool service_request_(const char *packet, size_t length, bool command);
  void service_close_();
  void service_failure_(const char *message);
  void service_report_(const std::string &message, bool warning);
  static constexpr uint32_t POLL_MS = 500, REPLY_MS = 500, FRESH_MS = 1500;
  int service_fd_{-1};
  pid_t request_pid_{0}, snapshot_pid_{0};
  uint32_t requested_at_{0}, last_poll_{0}, last_snapshot_{0};
  bool service_started_{false}, service_stopped_{false}, trusted_{false};
  bool command_pending_{false}, publishing_{false};
  std::string service_diagnostic_{"Service not initialized"};
};
}  // namespace esphome::tpp06_local_relays
