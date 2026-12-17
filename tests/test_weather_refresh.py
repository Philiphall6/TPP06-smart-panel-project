"""Read-only weather wake requests; no hardware, HA connection or credentials."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]

API = r'''
#pragma once
#include <string>
#include <vector>
namespace esphome {
class StringRef {
 public:
  StringRef() = default;
  explicit StringRef(const char *text) : value(text) {}
  bool operator==(const char *text) const { return value == text; }
  std::string value;
};
}
namespace esphome::api {
struct SubscribeHomeAssistantStateResponse {
  StringRef entity_id, attribute;
  bool once = false;
};
struct Client {
  bool authenticated = true, removed = false;
  int capacity = 1000000, attempts = 0;
  std::vector<SubscribeHomeAssistantStateResponse> messages;
  bool is_authenticated() const { return authenticated; }
  bool is_marked_for_removal() const { return removed; }
  bool send_message(const SubscribeHomeAssistantStateResponse &m) {
    ++attempts;
    if (capacity-- <= 0) return false;
    messages.push_back(m);
    return true;
  }
};
struct APIServer {
  std::vector<Client *> clients;
  auto &active_clients() { return clients; }
};
}
'''

PROGRAM = r'''
#include <cassert>
#include "weather_refresh.h"
#include "weather.h"
using namespace esphome;
int main() {
  api::Client good, unauthenticated, closing;
  unauthenticated.authenticated = false;
  closing.removed = true;
  api::APIServer server{{&good, &unauthenticated, &closing}};
  tpp06_ui::WeatherRefresh refresh;
  assert(!refresh.request(nullptr, "weather.test", 0, true));
  assert(!refresh.request(&server, nullptr, 0, true));
  assert(!refresh.request(&server, "", 0, true));
  assert(!refresh.request(&server, "weather.test", 0, false));
  assert(good.messages.empty());
  assert(refresh.request(&server, "weather.test", 0, true));
  const char *attrs[] = {"temperature_unit", "wind_speed_unit", "temperature",
                         "humidity", "wind_speed", ""};
  assert(good.messages.size() == 6);
  for (int i = 0; i < 6; ++i) {
    assert(good.messages[i].entity_id == "weather.test");
    assert(good.messages[i].attribute == attrs[i] && good.messages[i].once);
  }
  assert(unauthenticated.attempts == 0 && closing.attempts == 0);
  assert(!refresh.request(&server, "weather.test", 9999, true));
  assert(refresh.request(&server, "weather.test", 10000, true));
  assert(good.messages.size() == 12);
  assert(!refresh.request(&server, "weather.test", 900000, false));
  assert(refresh.request(&server, "weather.test", 900001, true));
  // An unchanged reading must still be requested; no persistent subscription
  // or per-wake callback is registered (the fake API deliberately has none).
  for (uint32_t i = 1; i < 1000; ++i)
    assert(refresh.request(&server, "weather.test", 900001 + i * 10000, true));

  api::APIServer offline;
  assert(!refresh.request(&offline, "weather.test", 20000000, true));
  // Sending alone never changes a receipt stamp or turns stale data fresh.
  assert(!tpp06_ui::fresh(true, 20000000, 0, 7200000));
  assert(!tpp06_ui::fresh(false, 0, 0, 7200000));
  good.capacity = 2;
  int attempts = good.attempts;
  assert(!refresh.request(&server, "weather.test", 21000000, true));
  assert(good.attempts == attempts + 3); // Stop at first full queue.
  assert(!refresh.request(&server, "weather.test", 21000001, true));
  good.capacity = 100;
  assert(refresh.request(&server, "weather.test", 21010000, true));

  tpp06_ui::WeatherRefresh wrap;
  assert(wrap.request(&server, "weather.test", 0xFFFFFF00U, true));
  assert(!wrap.request(&server, "weather.test", 0x00000010U, true));
  assert(wrap.request(&server, "weather.test", 10000, true));
}
'''


class WeatherRefreshTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("g++"), "native C++ compiler required")
    def test_requests_are_bounded_authenticated_read_only_and_sleep_aware(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            (path / "esphome/components/api").mkdir(parents=True)
            (path / "esphome/core").mkdir(parents=True)
            (path / "esphome/core/defines.h").write_text(
                "#define USE_API\n#define USE_API_HOMEASSISTANT_STATES\n")
            (path / "esphome/components/api/api_server.h").write_text(API)
            (path / "test.cpp").write_text(PROGRAM)
            subprocess.run(["g++", "-std=c++17", "-Wall", "-Wextra", "-Werror",
                            "-I", str(path), "-I", str(ROOT / "esphome-components/tpp06_ui"),
                            str(path / "test.cpp"), "-o", str(path / "test")], check=True)
            subprocess.run([str(path / "test")], check=True)

    def test_yaml_wires_wake_reconnect_and_awake_periodic_refresh(self):
        try:
            import yaml
        except ImportError:
            self.skipTest("PyYAML required")
        # Inspect tags as scalars; never resolve the example's !secret values.
        config = yaml.load((ROOT / "esphome/tpp06-lvgl-modern.yaml").read_text(), Loader=yaml.BaseLoader)
        action = {"script.execute": "tpp06_request_weather"}
        self.assertIn(action, config["lvgl"]["on_resume"])
        self.assertIn(action, config["api"]["on_client_connected"])
        self.assertNotIn(action, config["lvgl"]["on_pause"])
        periodic, = [x for x in config["interval"] if action in x["then"]]
        self.assertEqual(periodic["interval"], "15min")
        script, = [x for x in config["script"] if x["id"] == "tpp06_request_weather"]
        self.assertEqual(script["mode"], "restart")
        self.assertEqual(script["then"][0], {"delay": "1s"})
        code = str(script["then"][1]["lambda"])
        self.assertIn("!id(mobile_ui).is_paused()", code)
        self.assertIn("static esphome::tpp06_ui::WeatherRefresh", code)
        self.assertNotIn("_stamp", code)
        self.assertNotIn("homeassistant.action", str(script))


if __name__ == "__main__":
    unittest.main()
