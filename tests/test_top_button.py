"""Upper switch tests; no real evdev, GPIO, HA, network or reboot access."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

try:
    from esphome import yaml_util
    from esphome.config import validate_config
    from esphome.core import CORE
except ImportError:
    CORE = None

ROOT = Path(__file__).resolve().parents[1]
DRIVER = ROOT / "esphome-components/tpp06_top_button"


class NativeTopButtonTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("g++"), "native compiler required")
    def test_observer_and_edges(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            core = root / "esphome/core"
            core.mkdir(parents=True)
            (core / "component.h").write_text('''#pragma once
namespace esphome { class Component { public: virtual void setup() {} virtual void loop() {}
virtual void on_shutdown() {} void status_set_warning() {} void status_clear_warning() {} }; }
''')
            (core / "automation.h").write_text('''#pragma once
#include <functional>
#include <vector>
namespace esphome {
template<typename> class CallbackManager;
template<> class CallbackManager<void()> { std::vector<std::function<void()>> callbacks;
public: void add(std::function<void()> cb) { callbacks.push_back(cb); }
void call() { for (auto &cb:callbacks) cb(); } };
template<typename... T> class Trigger { public: void trigger(T...) {} };
}
''')
            (core / "hal.h").write_text('#pragma once\n#include <cstdint>\nnamespace esphome { uint32_t millis(); }\n')
            (core / "log.h").write_text('#pragma once\n#define ESP_LOGI(...) ((void)0)\n')
            (root / "test.cpp").write_text(PROGRAM)
            subprocess.run(['g++', '-std=c++17', '-DUSE_HOST', '-Wall', '-Wextra', '-Werror',
                            '-Wno-unused-variable', '-I', str(root), '-I', str(DRIVER),
                            str(root / 'test.cpp'), str(DRIVER / 'top_button.cpp'),
                            *['-Wl,--wrap='+n for n in ('open', 'close', 'read', 'ioctl', 'fstat')],
                            '-o', str(root / 'test')], check=True)
            subprocess.run([str(root / 'test')], check=True, timeout=5)

    def test_read_only_contract(self):
        source = (DRIVER / 'top_button.cpp').read_text()
        for forbidden in ('EVIOCGRAB', 'O_RDWR', 'O_WRONLY', 'system(', 'reboot(', '/sys/class/gpio',
                          'switch.toggle', 'homeassistant.action'):
            self.assertNotIn(forbidden, source)
        self.assertIn('O_RDONLY | O_NONBLOCK | O_CLOEXEC', source)
        self.assertIn('n < 64', source)


@unittest.skipIf(CORE is None, "ESPHome environment required")
class TopButtonConfigTests(unittest.TestCase):
    def load(self, vnc=False):
        CORE.reset()
        self.addCleanup(CORE.reset)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path = Path(temp.name) / 'panel.yaml'
        path.write_text((ROOT / 'esphome/tpp06-lvgl-modern.yaml').read_text())
        path.with_name('secrets.yaml').write_text(
            'tpp06_api_encryption_key: MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=\n'
            'tpp06_vnc_password: testonly\n')
        CORE.config_path = path
        config = yaml_util.load_yaml(path)
        source = config['external_components'][0]
        source['source'] = {'type': 'local', 'path': str(ROOT / 'esphome-components')}
        source['components'].append('tpp06_top_button')
        config['packages'] = {'top': yaml_util.load_yaml(ROOT / 'esphome/packages/top-button-settings.yaml')}
        if vnc:
            source['components'].append('tpp06_vnc_view')
            web = path.with_name('web.yaml')
            web.write_text((ROOT / 'esphome/packages/web-browser.yaml').read_text())
            config['packages']['web'] = yaml_util.load_yaml(web)
            config['substitutions'].update(top_button_vnc_active='id(tpp06_web_view).is_open()',
                                          top_button_close_overlay='id(tpp06_web_view).close();')
        return config

    def test_package_merge_and_confirmation(self):
        result = validate_config(self.load(), {})
        self.assertFalse(result.errors, str(result.errors))
        self.assertEqual(result['tpp06_top_button']['trigger_on'], 'press')
        pages = result['lvgl'][0]['pages']
        self.assertEqual(len([p for p in pages if p['id'].id == 'page_menu']), 1)
        confirm = next(p for p in pages if p['id'].id == 'page_device_restart')
        self.assertNotIn('button.press', str(confirm['on_load']))
        self.assertEqual(str(confirm).count('button.press'), 1)
        menu = next(p for p in pages if p['id'].id == 'page_menu')
        self.assertIn('mobile_device_restart_link', str(menu))
        self.assertIn('mobile_diagnostics_link', str(menu))
        self.assertNotIn('button.press', str(menu))
        self.assertNotIn('button.press', str(result['tpp06_top_button']))
        toggle = next(s for s in result['script'] if s['id'].id == 'tpp06_toggle_settings')
        self.assertIn('page_home', str(toggle))
        self.assertIn('page_menu', str(toggle))
        self.assertIn('lvgl.resume', str(toggle))
        self.assertNotIn('homeassistant.action', str(toggle))
        boot = str(result['esphome']['on_boot'])
        self.assertIn('lv_obj_set_hidden(id(mobile_nav_3), true)', boot)
        self.assertNotIn('button.press', boot)

    def test_vnc_can_close_before_local_navigation(self):
        config = self.load(vnc=True)
        config['substitutions']['top_button_trigger'] = 'change'
        result = validate_config(config, {})
        self.assertFalse(result.errors, str(result.errors))
        self.assertEqual(result['tpp06_top_button']['trigger_on'], 'change')
        toggle = next(s for s in result['script'] if s['id'].id == 'tpp06_toggle_settings')
        self.assertIn('id(tpp06_web_view).close()', str(toggle))
        self.assertIn('id(tpp06_web_view).is_open()', str(toggle))


PROGRAM = r'''
#include "top_button.h"
#include <cassert>
#include <cerrno>
#include <cstdarg>
#include <cstring>
#include <deque>
#include <fcntl.h>
#include <linux/input.h>
#include <sys/stat.h>
#include <unistd.h>
using namespace esphome::tpp06_top_button;
uint32_t now=1000;
namespace esphome { uint32_t millis() { return now; } }
std::deque<input_event> queue;
bool state=false, supported=true, disconnected=false, refuse=false;
int opens=0, closes=0;
extern "C" {
int __wrap_open(const char *path,int flags,...) {
  assert(std::strcmp(path,"/dev/input/event0")==0);
  assert(flags==(O_RDONLY|O_NONBLOCK|O_CLOEXEC|O_NOFOLLOW));
  ++opens;return refuse?-1:42;
}
int __wrap_close(int fd) {assert(fd==42);++closes;return 0;}
int __wrap_fstat(int fd,struct stat *st) {assert(fd==42);st->st_mode=S_IFCHR|0600;return 0;}
int __wrap_ioctl(int fd,unsigned long req,...) {
  assert(fd==42);va_list args;va_start(args,req);auto *data=va_arg(args,unsigned char*);va_end(args);
  constexpr size_t n=(SW_MAX+8)/8;
  assert(req==EVIOCGBIT(EV_SW,n)||req==EVIOCGSW(n));
  memset(data,0,n);
  if ((req==EVIOCGBIT(EV_SW,n)&&supported)||(req==EVIOCGSW(n)&&state))
    data[SW_MUTE_DEVICE/8]|=1U<<(SW_MUTE_DEVICE%8);
  return 0;
}
ssize_t __wrap_read(int fd,void *dst,size_t length) {
  assert(fd==42 && length>=sizeof(input_event));
  if(disconnected)return 0;
  if(queue.empty()){errno=EAGAIN;return -1;}
  memcpy(dst,&queue.front(),sizeof(input_event));queue.pop_front();return sizeof(input_event);
}
}
void event(int type,int code,int value,int ms) {
  input_event ev{};ev.type=type;ev.code=code;ev.value=value;
  ev.time.tv_sec=ms/1000;ev.time.tv_usec=(ms%1000)*1000;queue.push_back(ev);
}
void sw(int value,int ms) {event(EV_SW,SW_MUTE_DEVICE,value,ms);}
int main() {
  EdgeFilter edge;
  assert(!edge.event(1,0)); // No known baseline: not a press.
  assert(!edge.event(0,50));assert(edge.event(1,100));
  assert(!edge.event(1,500));assert(!edge.event(2,550));
  assert(!edge.event(0,110));assert(!edge.event(1,120)); // Bounce suppressed.
  assert(!edge.event(0,300));assert(edge.event(1,400));
  edge.baseline(true);assert(!edge.event(1,800));assert(!edge.event(0,900));
  assert(edge.event(1,1000));
  edge.baseline(false);assert(edge.event(1,0xffffff90));assert(!edge.event(0,0xfffffff0));
  assert(edge.event(1,100)); // uint32 rollover.
  edge.set_both_edges(true);edge.baseline(true);assert(edge.event(0,500));assert(edge.event(1,1000));

  int presses=0;
  TopButton button;button.add_on_press_callback([&](){++presses;});
  state=true;sw(1,100);button.setup();assert(presses==0 && queue.empty());
  sw(0,1100);sw(1,1300);sw(0,1340);button.loop();assert(presses==1); // Short tap retained.
  event(EV_KEY,KEY_F1,1,1600);event(EV_KEY,KEY_F2,1,1900);event(EV_KEY,KEY_F3,1,2200);
  event(EV_KEY,KEY_POWER,1,2500);button.loop();assert(presses==1);
  sw(1,2700);sw(1,2800);sw(0,2900);button.loop();assert(presses==2);
  event(EV_SYN,SYN_DROPPED,0,3000);sw(1,3300);event(EV_SYN,SYN_REPORT,0,3400);
  state=true;button.loop();assert(presses==2); // Resync, no phantom press.
  sw(0,3500);sw(1,3800);sw(0,3900);button.loop();assert(presses==3);
  disconnected=true;button.loop();assert(closes==1);
  now+=4999;button.loop();assert(opens==1);
  now++;disconnected=false;state=true;button.loop();assert(opens==2 && presses==3);
  sw(0,10000);sw(1,10300);button.loop();assert(presses==4);
  button.on_shutdown();assert(closes==2);
  supported=false;TopButton absent;absent.setup();assert(closes==3);
  refuse=true;absent.setup();assert(closes==3);
  refuse=false;supported=true;state=false;
  TopButton latched;latched.set_both_edges(true);
  latched.add_on_press_callback([&](){++presses;});latched.setup();
  sw(1,11000);sw(0,12000);latched.loop();assert(presses==6);
  // Bounded queue processing; only the upper switch can fire an action.
  for(int i=0;i<100;i++)event(EV_KEY,KEY_F1,1,13000+i);
  latched.loop();assert(queue.size()==36 && presses==6);latched.loop();assert(queue.empty());
  latched.on_shutdown();
}
'''
