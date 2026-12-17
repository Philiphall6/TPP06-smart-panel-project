"""Real client + server handler + driver, with fake hardware and local socketpairs.

Never bind the production socket, start a daemon, contact a panel or open a GPIO.
"""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from test_local_relays import COMPONENT, PROGRAM, SWITCH

ROOT = Path(__file__).resolve().parents[1]
DRIVER = ROOT / "esphome-components/tpp06_local_relays"

TRANSPORT = r'''
#define main service_main
#include "main.cpp"
#undef main
#include "esphome/components/binary_sensor/binary_sensor.h"
#include <vector>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/un.h>
static int server_fd=-1, root_pid=100, hardware_opens=0;
static bool path_safe=true, peer_safe=true, connect_ok=true, short_send=false;
static std::vector<std::string> sent_requests;
extern "C" int __wrap_poll(pollfd *fds,nfds_t count,int timeout) {
  // Only the read-only CLI probe is run; never a production server loop.
  assert(fds==nullptr && count==0 && timeout==10);now+=timeout;return 0;
}
extern "C" int __wrap_clock_gettime(clockid_t clock, timespec *ts) {
  assert(clock==CLOCK_MONOTONIC);ts->tv_sec=now/1000;ts->tv_nsec=(now%1000)*1000000;return 0;
}
extern "C" int __real_socket(int, int, int);
extern "C" ssize_t __real_send(int,const void *,size_t,int);
extern "C" int __wrap_socket(int domain,int type,int protocol) {
  assert(domain==AF_UNIX && type==(SOCK_SEQPACKET|SOCK_NONBLOCK|SOCK_CLOEXEC) && protocol==0);
  return __real_socket(domain,type,protocol);
}
extern "C" int __wrap_lstat(const char *path,struct stat *st) {
  *st={}; st->st_uid=path_safe?0:1000;
  if(std::string(path)==tpp06_service::DIRECTORY) st->st_mode=S_IFDIR|0700;
  else {assert(std::string(path)==tpp06_service::SOCKET);st->st_mode=S_IFSOCK|0600;}
  return 0;
}
extern "C" int __wrap_connect(int fd,const sockaddr *address,socklen_t length) {
  assert(length==sizeof(sockaddr_un) && address->sa_family==AF_UNIX);
  assert(std::string(reinterpret_cast<const sockaddr_un*>(address)->sun_path)==tpp06_service::SOCKET);
  if(!connect_ok){errno=ECONNREFUSED;return -1;}
  assert(server_fd==-1); // Every previous connection must have been consumed/closed.
  int pair[2];assert(socketpair(AF_UNIX,SOCK_SEQPACKET|SOCK_NONBLOCK|SOCK_CLOEXEC,0,pair)==0);
  assert(dup2(pair[0],fd)==fd); __real_close(pair[0]);server_fd=pair[1];return 0;
}
extern "C" int __wrap_getsockopt(int,int level,int option,void *data,socklen_t *size) {
  assert(level==SOL_SOCKET && option==SO_PEERCRED && *size==sizeof(ucred));
  auto *peer=static_cast<ucred*>(data); *peer={};peer->uid=peer_safe?0:1000;peer->pid=root_pid;return 0;
}
extern "C" ssize_t __wrap_send(int fd,const void *data,size_t count,int flags) {
  const std::string packet(static_cast<const char*>(data),count);
  if(packet=="V2 STATUS" || packet.rfind("V2 SET ",0)==0){
    assert(flags==(MSG_DONTWAIT|MSG_NOSIGNAL));sent_requests.push_back(packet);
    if(short_send && packet.rfind("V2 SET ",0)==0)return count-1;
  }
  return __real_send(fd,data,count,flags);
}
static void drop_server() {if(server_fd>=0){__real_close(server_fd);server_fd=-1;}}
static void deliver(Fixture &hardware,Fixture &client) {
  assert(server_fd>=0);handle_client(server_fd,hardware.hub);drop_server();client.hub.loop();
}
static void inject(const std::string &packet) {
  assert(server_fd>=0);assert(__real_send(server_fd,packet.data(),packet.size(),MSG_NOSIGNAL)==ssize_t(packet.size()));
  drop_server();
}
static void reset_transport() {
  drop_server();reset();root_pid=100;path_safe=peer_safe=connect_ok=true;short_send=false;
  sent_requests.clear();hardware_opens=0;
}
'''

SCENARIOS = r'''
int main() {
  reset_transport();connect_ok=false;
  assert(probe_status()==1 && hardware_opens==0 && writes==0 && led_writes==0);
  // An absent/untrusted endpoint never falls back to any hardware node.
  for(int mode=0;mode<3;++mode) {
    reset_transport();Fixture c;
    if(mode==0)path_safe=false;if(mode==1)connect_ok=false;if(mode==2)peer_safe=false;
    c.hub.set_service_backend(true);c.hub.setup();
    assert(hardware_opens==0 && writes==0 && led_writes==0 && sent_requests.empty());
    assert(!c.hub.control_available());c.relay[0].turn_on();assert(writes==0);
    drop_server();
  }
  reset_transport();
  {
    Fixture hardware;hardware.hub.setup();const int initial_opens=hardware_opens;
    fs[value_path(1)]="1\n";now=1000;hardware.hub.loop();
    esphome::text_sensor::TextSensor diagnostic,mute;
    esphome::binary_sensor::BinarySensor available;
    Fixture c; // Observers must outlive shutdown callbacks, as they do in ESPHome.
    c.hub.set_diagnostic_sensor(&diagnostic);c.hub.set_mute_sensor(&mute);c.hub.set_available_sensor(&available);
    const int before_client=hardware_opens;
    c.hub.set_service_backend(true);c.hub.setup();
    assert(hardware_opens==before_client && initial_opens>0 && writes==0);
    assert(c.relay[0].publications==0 && !c.hub.control_available() && !available.state);
    deliver(hardware,c);
    assert(c.hub.control_available() && available.state && c.relay[1].state && !c.relay[0].state);
    assert(diagnostic.state=="Ready" && mute.state=="Inactif");
    const int before=c.relay[0].publications;
    assert(c.hub.command(0,true));assert(!c.hub.control_available() && !available.state);
    assert(!c.hub.command(1,true)); // no second pending SET
    assert(!c.relay[0].state && c.relay[0].publications==before && writes==0);
    deliver(hardware,c);assert(writes==1 && c.relay[0].state && c.hub.control_available());
    // Physical input changes the backend even while the UI client is stopped.
    c.hub.on_shutdown();assert(writes==1 && !available.state);
    hardware.event(KEY_F1,1);assert(writes==2 && !hardware.relay[0].state);
    hardware.event(KEY_F2,1);assert(writes==3 && !hardware.relay[1].state);
    hardware.event(KEY_F3,1);assert(writes==4 && hardware.relay[2].state);
    c.hub.loop();c.relay[0].turn_on();assert(writes==4 && server_fd==-1);
    Fixture replacement;replacement.hub.set_service_backend(true);replacement.hub.setup();
    deliver(hardware,replacement);
    assert(writes==4 && replacement.relay[2].state && !replacement.relay[0].state);
  }
  reset_transport();
  {
    Fixture hardware;hardware.hub.setup();Fixture c;c.hub.set_service_backend(true);c.hub.setup();deliver(hardware,c);
    assert(c.hub.command(0,true));
    handle_client(server_fd,hardware.hub); // Write succeeds, but caller loses the acknowledgement.
    assert(writes==1);
    char lost[512];assert(recv(server_fd,lost,sizeof(lost),MSG_DONTWAIT)<0); // request consumed
    // Client runs late: even a valid queued reply must not be applied after its deadline.
    drop_server();now=501;c.hub.loop();assert(!c.hub.control_available() && !c.relay[0].state);
    assert(sent_requests.back()=="V2 STATUS");deliver(hardware,c);
    assert(c.relay[0].state && writes==1 && c.hub.control_available());
    assert(std::count_if(sent_requests.begin(),sent_requests.end(),[](const auto &s){
      return s.rfind("V2 SET 1 1 ",0)==0;})==1);
    // Restarted server: refuse SET until a fresh read from the new PID.
    root_pid=101;assert(!c.hub.command(0,false));drop_server();
    assert(writes==1 && !c.hub.control_available());now+=500;c.hub.loop();deliver(hardware,c);
    assert(writes==1 && c.hub.control_available());assert(c.hub.command(0,false));deliver(hardware,c);assert(writes==2);
    now+=1500;assert(!c.hub.control_available()); // stale even before loop runs
    assert(!c.hub.command(1,true));c.hub.loop();deliver(hardware,c);assert(writes==2);
  }
  reset_transport();
  {
    Fixture hardware;hardware.hub.setup();Fixture c;c.hub.set_service_backend(true);c.hub.setup();deliver(hardware,c);
    assert(c.hub.command(0,true));
    // Simulate a stopped service, including a request queued before accept().
    now=501;handle_client(server_fd,hardware.hub);drop_server();
    assert(writes==0);c.hub.loop();deliver(hardware,c);
    assert(writes==0 && !c.relay[0].state && c.hub.control_available());
  }
  reset_transport();
  {
    Fixture hardware;hardware.hub.setup();Fixture c(false);c.hub.set_service_backend(true);c.hub.setup();deliver(hardware,c);
    assert(!c.hub.control_available());c.relay[0].turn_on();assert(writes==0);
    hardware.event(KEY_F1,1);assert(writes==1);now+=500;c.hub.loop();deliver(hardware,c);
    assert(c.relay[0].state && !c.hub.control_available() && writes==1); // observing doesn't disable physical control
  }
  for(const auto &packet : {"V1 1 1 0 1 0 0 0 Ready", "V2 1 1 1 1 0 0 -1 0 Ready",
                            "V2 1 1 0 1 0 0 -1 0 Ready\n", "V2 ERROR invalid_request"}) {
    reset_transport();Fixture c;c.hub.set_service_backend(true);c.hub.setup();inject(packet);c.hub.loop();
    assert(!c.hub.control_available() && c.relay[0].publications==0 && hardware_opens==0);
  }
  reset_transport();
  {
    Fixture hardware;hardware.hub.setup();Fixture c;c.hub.set_service_backend(true);c.hub.setup();deliver(hardware,c);
    short_send=true;assert(!c.hub.command(0,true));drop_server();short_send=false;
    assert(writes==0 && !c.hub.control_available());now+=500;c.hub.loop();deliver(hardware,c);
    assert(writes==0 && c.hub.control_available() && sent_requests.back()=="V2 STATUS");
    // A pending STATUS can be replaced by an explicit SET, not queued behind it.
    now+=500;c.hub.loop();drop_server();assert(c.hub.command(0,true));deliver(hardware,c);assert(writes==1);
    // Hardware fault: keep the last verified level, publish unavailable and reason.
    stock=true;now+=1000;hardware.hub.loop();c.hub.loop();deliver(hardware,c);
    assert(!c.hub.control_available() && c.relay[0].state && writes==1);
    assert(std::string(c.hub.diagnostic()).find("Stock controller")!=std::string::npos);
  }
  reset_transport();now=0xffffff00;
  {
    Fixture hardware;hardware.hub.setup();Fixture c;c.hub.set_service_backend(true);c.hub.setup();deliver(hardware,c);
    now=100;assert(c.hub.control_available());now=1300;assert(!c.hub.control_available());
    c.hub.loop();deliver(hardware,c);assert(c.hub.control_available() && writes==0);
  }
  drop_server();
}
'''


@unittest.skipUnless(shutil.which("g++"), "native compiler required")
class RelayClientTests(unittest.TestCase):
    def test_real_client_server_and_hardware_driver_with_isolated_io(self):
        self.check_driver()

    def test_client_driver_memory_and_undefined_behavior(self):
        self.check_driver(("-fsanitize=address,undefined", "-fno-omit-frame-pointer", "-g"))

    def check_driver(self, extra_flags=()):
        prefix = PROGRAM.split("int main() {", 1)[0]
        prefix = prefix.replace('extern "C" int __wrap_close(int fd) { files.erase(fd); return 0; }',
                                'extern "C" int __real_close(int);\n'
                                'extern "C" int __wrap_close(int fd) {'
                                'if(fd==80 || fd==81 || files.count(fd)){files.erase(fd);return 0;}'
                                'return __real_close(fd);}')
        prefix = prefix.replace('extern "C" int __wrap_open(const char *p, int flags, ...) {',
                                'static int hardware_opens=0;\n'
                                'extern "C" int __wrap_open(const char *p, int flags, ...) {++hardware_opens;')
        transport = TRANSPORT.replace('root_pid=100, hardware_opens=0', 'root_pid=100')
        with tempfile.TemporaryDirectory(prefix="tpp06-relay-bridge-") as directory:
            root = Path(directory)
            for name, source in {
                "esphome/core/component.h": COMPONENT,
                "esphome/components/switch/switch.h": SWITCH,
                "esphome/components/text_sensor/text_sensor.h": '#pragma once\n#include <string>\nnamespace esphome::text_sensor {struct TextSensor {std::string state;void publish_state(const std::string &v){state=v;}};}\n',
                "esphome/components/binary_sensor/binary_sensor.h": '#pragma once\nnamespace esphome::binary_sensor {struct BinarySensor {bool state=false;void publish_state(bool v){state=v;}};}\n',
                "esphome/core/hal.h": '#include <cstdint>\nnamespace esphome {uint32_t millis();}\n',
                "esphome/core/log.h": '\n'.join('#define '+macro+'(...) ((void)0)' for macro in
                    ("ESP_LOGE", "ESP_LOGW", "ESP_LOGI", "ESP_LOGCONFIG"))+'\n',
                "main.cpp": prefix + transport + SCENARIOS,
            }.items():
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(source)
            binary = root / "test"
            # The harness is named main.cpp, so include the service by absolute
            # path rather than recursively including this harness.
            harness = root / "main.cpp"
            harness.write_text(harness.read_text().replace('#include "main.cpp"',
                               '#include "'+str(ROOT / 'device/relay-service/main.cpp')+'"'))
            command = ["g++", "-std=c++17", "-Wall", "-Wextra", "-Werror", "-Wno-misleading-indentation", *extra_flags,
                       "-DUSE_HOST", "-DUSE_TPP06_MUTE_INPUT", "-DUSE_TPP06_RELAY_DIAGNOSTIC",
                       "-DUSE_TPP06_RELAY_AVAILABILITY", "-I"+str(root), "-I"+str(DRIVER),
                       str(harness), *[str(DRIVER / name) for name in
                                      ("local_relays.cpp", "relay_engine.cpp", "service_client.cpp")],
                       "-o", str(binary)]
            command += ["-Wl,--wrap="+name for name in (
                "uname", "opendir", "readdir", "closedir", "open", "close", "flock", "read", "write", "ioctl",
                "socket", "connect", "lstat", "getsockopt", "send", "clock_gettime", "poll")]
            result = subprocess.run(command, capture_output=True, text=True, timeout=40)
            self.assertEqual(result.returncode, 0, result.stderr)
            result = subprocess.run([str(binary)], capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)
