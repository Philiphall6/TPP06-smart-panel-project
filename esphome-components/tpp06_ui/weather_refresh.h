#pragma once

// Re-read HA's cached weather over the existing authenticated API. No HA
// service call, provider polling, HTTP credential or subscription allocation.
#include "esphome/core/defines.h"
#if defined(USE_API) && defined(USE_API_HOMEASSISTANT_STATES)
#include <cstdint>
#include <initializer_list>
#include "esphome/components/api/api_server.h"

namespace esphome::tpp06_ui {

class WeatherRefresh {
 public:
  bool request(api::APIServer *server, const char *entity_id, uint32_t now, bool awake) {
    if (!awake || server == nullptr || entity_id == nullptr || entity_id[0] == '\0') return false;
    // Wake, HA reconnect and the periodic fallback can happen together.
    if (attempted_ && static_cast<uint32_t>(now - last_attempt_) < 10000U) return false;
    attempted_ = true;
    last_attempt_ = now;

    bool sent = false;
    for (const auto &client : server->active_clients()) {
      if (!client->is_authenticated() || client->is_marked_for_removal()) continue;
      bool complete = true;
      for (const char *attribute : {"temperature_unit", "wind_speed_unit", "temperature",
                                    "humidity", "wind_speed", ""}) {
        api::SubscribeHomeAssistantStateResponse request;
        request.entity_id = StringRef(entity_id);
        request.attribute = StringRef(attribute);
        request.once = true;  // A read, never another persistent subscription.
        if (!client->send_message(request)) {
          complete = false;
          break;  // Full TCP queue: never block the UI or spin/retry here.
        }
      }
      sent |= complete;
    }
    // Existing homeassistant imports consume the replies and update their
    // receipt timestamps, including unchanged values. Sending is NOT receipt:
    // neither offline/failed requests nor wake itself may make data fresh.
    return sent;
  }

 protected:
  bool attempted_{false};
  uint32_t last_attempt_{0};
};

}  // namespace esphome::tpp06_ui
#endif
