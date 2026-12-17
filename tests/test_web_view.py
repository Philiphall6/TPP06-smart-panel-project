"""Offline tests: no panel, framebuffer, HA or network connection."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
import copy

try:
    from esphome import yaml_util
    from esphome.config import validate_config
    from esphome.core import CORE
except ImportError:
    CORE = None

ROOT = Path(__file__).resolve().parents[1]
COMPONENT = ROOT / "esphome-components/tpp06_vnc_view"

PROGRAM = r'''
#include <cassert>
#include <climits>
#include <cstring>
#include "view_state.h"
#include "surface.h"
#include "frame_pacer.h"
#include "loop_budget.h"
using namespace esphome::tpp06_vnc_view;
int main() {
  struct FakeApp {
    uint32_t interval = 16;
    uint32_t get_loop_interval() const { return interval; }
    void set_loop_interval(uint32_t value) { interval = value; }
  } app;
  BrowserLoopBudget budget;
  budget.release(app); assert(app.interval == 16);
  budget.acquire(app); assert(app.interval == 8);
  budget.acquire(app); budget.release(app); assert(app.interval == 16);
  app.interval = 4; budget.acquire(app); budget.release(app); assert(app.interval == 4);
  app.interval = 50; budget.acquire(app); app.interval = 10;
  budget.release(app); assert(app.interval == 10); // Respect an external change.
  for (int i=0; i<100; ++i) { budget.acquire(app); budget.release(app); }
  assert(app.interval == 10);

  FramePacer pacer;
  assert(!pacer.take(0)); // No network frame: no refresh/busy polling.
  pacer.request(); assert(pacer.take(0)); // First frame immediate.
  pacer.request(); assert(!pacer.take(15));
  assert(pacer.take(16)); // A deferred final frame is not lost.
  assert(!pacer.take(32));
  pacer.request(); pacer.request(); assert(pacer.take(32));
  assert(!pacer.take(48)); // Requests coalesce, no queued obsolete frames.
  pacer.request(); pacer.reset(); assert(!pacer.take(48));
  pacer.request(); assert(pacer.take(UINT32_MAX - 7));
  pacer.request(); assert(!pacer.take(7)); assert(pacer.take(8));

  ViewState state;
  assert(!state.active && !state.can_point(0,0));
  assert(state.open(100));
  assert(!state.open(200)); // Duplicate taps do not reset the timeout.
  assert(!state.must_close(20099, false));
  assert(state.must_close(20100, false));
  state.connected = true;
  assert(state.must_close(20100, false)); // Connected without a frame is not enough.
  state.frame_seen = true;
  assert(!state.must_close(90000, false)); // A quiet/static dashboard is valid.
  assert(state.can_point(0,0) && state.can_point(319,423));
  assert(!state.can_point(320,423) && !state.can_point(319,424)); // Local Return bar.
  assert(!state.can_point(-1,0) && !state.can_point(0,-1));
  assert(state.must_close(100, true)); // Sleep returns to local.
  state.lost();
  assert(!state.can_point(10,10) && state.must_close(100, false));
  state.close(); state.lost(); // A manual disconnect callback cannot reopen the view.
  assert(!state.close_pending && !state.active);
  assert(state.open(UINT32_MAX - 10000));
  assert(!state.must_close(9998, false));
  assert(state.must_close(9999, false)); // Unsigned timeout survives millis rollover.
  state.close();
  for (int i=0;i<1000;i++) { assert(state.open(i)); state.close(); }

  Surface surface;
  assert(!surface.pixel(0,0,0xffff));
  assert(surface.allocate());
  auto *first = surface.data();
  assert(surface.allocate() && surface.data()==first);
  assert(Surface::BYTES == 271360);
  assert(surface.pixel(0,0,0xf800)); // RGB565 red, little endian.
  assert(first[0]==0 && first[1]==0xf8);
  assert(surface.pixel(319,423,0x001f));
  assert(first[Surface::BYTES-2]==0x1f && first[Surface::BYTES-1]==0);
  assert(!surface.pixel(320,0,0) && !surface.pixel(0,424,0));
  assert(!surface.pixel(-1,0,0) && !surface.pixel(0,-1,0));
  uint8_t tile[] = {0,0, 0,0, 0,0, 0,0,
                    0,0, 0xf8,0, 0x07,0xe0, 0,0,
                    0,0, 0,0x1f, 0xff,0xff, 0,0};
  assert(surface.block(1,1,2,2,tile,true,1,1,1));
  size_t p=(320+1)*2;
  assert(first[p]==0 && first[p+1]==0xf8 && first[p+2]==0xe0 && first[p+3]==7);
  p+=640; assert(first[p]==0x1f && first[p+1]==0 && first[p+2]==0xff);
  const uint8_t le[] = {0xe0,7, 0x1f,0};
  assert(surface.block(0,0,2,1,le,false,0,0,0));
  assert(std::memcmp(first,le,4)==0);
  assert(!surface.block(319,423,2,1,le,false,0,0,0));
  assert(!surface.block(0,424,1,1,le,false,0,0,0));
  assert(!surface.block(0,0,INT_MAX,1,le,false,0,0,0));
  assert(!surface.block(0,0,1,1,le,false,INT_MAX,0,0));
  assert(!surface.block(0,0,1,1,le,false,0,-1,0));
  assert(!surface.block(0,0,1,1,nullptr,false,0,0,0));
  surface.clear();
  for (size_t i=0;i<Surface::BYTES;i++) assert(first[i]==0);
}
'''


class WebViewTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("g++"), "native C++ compiler required")
    def test_damage_and_touch_gestures(self):
        with tempfile.TemporaryDirectory() as tmp:
            binary = Path(tmp)/"damage-pointer"
            subprocess.run(["g++", "-std=c++17", "-Wall", "-Wextra", "-Werror",
                            "-fsanitize=address,undefined", "-I", str(COMPONENT),
                            str(ROOT/"tests/web_view_damage_pointer.cpp"), "-o", str(binary)],
                           check=True, capture_output=True)
            subprocess.run([str(binary)], check=True, capture_output=True, timeout=15)

    @unittest.skipUnless(shutil.which("g++"), "native C++ compiler required")
    def test_state_and_rgb_surface(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp)/"test.cpp"
            source.write_text(PROGRAM)
            binary = Path(tmp)/"test"
            subprocess.run(["g++", "-std=c++17", "-Wall", "-Wextra", "-Werror",
                            "-fsanitize=address,undefined", "-I", str(COMPONENT),
                            str(source), "-o", str(binary)], check=True, capture_output=True)
            subprocess.run([str(binary)], check=True, capture_output=True, timeout=10)

    def test_only_virtual_display_is_assigned_to_vnc(self):
        package = (ROOT/"esphome/packages/web-browser.yaml").read_text()
        self.assertIn("display_id: tpp06_web_view", package)
        self.assertNotIn("touchscreen_id:", package)
        self.assertIn("bind_opener(id(mobile_ha_logo))", package)
        self.assertIn('id: tpp06_open_home_assistant', package)
        self.assertIn('id(tpp06_web_view).open()', package)
        self.assertIn("!secret tpp06_vnc_password", package)

    def test_component_does_not_take_hardware_or_suspend_esphome(self):
        source = (COMPONENT/"vnc_view.cpp").read_text()
        for forbidden in ("/dev/", "ioctl(", "system(", "SIGSTOP", "set_paused(",
                          "homeassistant.action", "turn_on(", "turn_off("):
            self.assertNotIn(forbidden, source)
        self.assertIn("client_->disconnect();", source)
        self.assertIn("lv_indev_wait_release(input)", source)
        self.assertIn("lv_obj_set_pos(back, 0, 424)", source)
        self.assertIn("Retour ESPHome", source)

    def test_completion_or_bounded_quiet_interval_triggers_presentation(self):
        source = (COMPONENT/"vnc_view.cpp").read_text()
        loop = source.split("void VncView::loop() {", 1)[1].split("void VncView::update()", 1)[0]
        self.assertNotIn("update();", loop)
        self.assertIn("present_();", loop)
        self.assertIn("millis() - last_receive_ms_", loop)
        self.assertIn("frame_pacer_.request();", source)
        self.assertNotIn("last_paint_", source)


@unittest.skipIf(CORE is None, "ESPHome environment required")
class WebViewConfigTests(unittest.TestCase):
    def load(self):
        CORE.reset()
        self.addCleanup(CORE.reset)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path = Path(temp.name)/"panel.yaml"
        path.write_text((ROOT/"esphome/tpp06-lvgl-modern.yaml").read_text())
        path.with_name("secrets.yaml").write_text(
            "tpp06_api_encryption_key: MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=\n"
            "tpp06_vnc_password: testonly\n")
        CORE.config_path = path
        config = yaml_util.load_yaml(path)
        source = config["external_components"][0]
        source["source"] = {"type":"local", "path":str(ROOT/"esphome-components")}
        source["components"].append("tpp06_vnc_view")
        # Copy beside fixture secrets before parsing the package.
        web = Path(temp.name)/"web.yaml"
        web.write_text((ROOT/"esphome/packages/web-browser.yaml").read_text())
        config["packages"] = {"web": yaml_util.load_yaml(web)}
        return config

    def test_complete_modern_interface_with_optional_browser(self):
        config = self.load()
        result = validate_config(config, {})
        self.assertFalse(result.errors, str(result.errors))
        self.assertEqual(len(result["display"]), 2)
        self.assertEqual(result["lvgl"][0]["displays"][0].id, "tpp06_display")
        self.assertEqual(result["vnc"][0]["display_id"].id, "tpp06_web_view")
        self.assertEqual(result["api"]["reboot_timeout"].total_milliseconds, 0)
        self.assertEqual(result["vnc"][0]["update_delay"].total_milliseconds, 0)
        viewport = next(d for d in result["display"] if d["platform"] == "tpp06_vnc_view")
        self.assertEqual(viewport["return_bar_height"], 32)

    def test_existing_return_bar_height_can_be_preserved(self):
        config = self.load()
        config["packages"]["web"]["display"][0]["return_bar_height"] = 56
        result = validate_config(config, {})
        self.assertFalse(result.errors, str(result.errors))
        viewport = next(d for d in result["display"] if d["platform"] == "tpp06_vnc_view")
        self.assertEqual(viewport["return_bar_height"], 56)

    def test_return_bar_cannot_overflow_screen(self):
        config = self.load()
        config["packages"]["web"]["display"][0]["return_bar_height"] = 57
        self.assertTrue(validate_config(config, {}).errors)

    def test_rejects_direct_touchscreen_forwarding(self):
        config = self.load()
        config["packages"]["web"]["vnc"]["touchscreen_id"] = "tpp06_touch"
        result = validate_config(config, {})
        self.assertTrue(result.errors)
        self.assertTrue(any("touchscreen" in str(error).lower() for error in result.errors))


if __name__ == "__main__":
    unittest.main()
