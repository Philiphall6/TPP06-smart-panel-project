"""Offline daemon builds/protocol tests. Never start --serve-switch."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from test_local_relays import PROGRAM

ROOT = Path(__file__).resolve().parents[1]
DRIVER = ROOT / "esphome-components/tpp06_local_relays"
SERVICE = ROOT / "device/relay-service"


@unittest.skipUnless(shutil.which("g++"), "native compiler required")
class RelayServiceTests(unittest.TestCase):
    def compile_run(self, source, extra=(), flags=()):
        with tempfile.TemporaryDirectory(prefix="tpp06-service-test-") as folder:
            source_file = Path(folder) / "test.cpp"
            source_file.write_text(source)
            binary = Path(folder) / "test"
            result = subprocess.run([
                "g++", "-std=c++17", "-Wall", "-Wextra", "-Werror",
                "-I"+str(DRIVER), "-I"+str(SERVICE), str(source_file),
                *map(str, extra), *flags, "-o", str(binary)],
                capture_output=True, text=True, timeout=40)
            self.assertEqual(result.returncode, 0, result.stderr)
            result = subprocess.run([str(binary)], capture_output=True, text=True, timeout=5)
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_daemon_build_and_help_only(self):
        # Rename real main, then call ONLY its default no-operation help branch.
        self.compile_run('#define main service_main\n#include "main.cpp"\n#undef main\n'
                         'int main(){char name[]="test";char *args[]={name,nullptr};'
                         'return service_main(1,args);}\n',
                         [DRIVER / "relay_engine.cpp", DRIVER / "service_client.cpp"])

    def test_compiled_mapping_applies_without_network_or_hardware(self):
        for mapping in ("123", "321", "231"):
            self.compile_run('#include "key_mapping.h"\n#include <cassert>\n'
                             'struct Fake {unsigned keys[3]; void set_key_channel(unsigned i,unsigned c){keys[i]=c;}};\n'
                             'int main(){Fake engine; tpp06_service::apply_key_map(engine);'
                             'for(unsigned i=0;i<3;++i) assert(engine.keys[i]==unsigned(tpp06_service::KEY_MAP[i]-\'1\'));}\n',
                             flags=['-DTPP06_SERVICE_KEY_MAP="'+mapping+'"'])

    def test_protocol_rejects_ambiguous_or_destructive_requests(self):
        self.compile_run(r'''
#include "protocol.h"
#include <cassert>
#include <string>
using namespace tpp06_service;
int main() {
  assert(parse("V2 STATUS").operation == Operation::STATUS);
  assert(parse("V2 SET 3 1 500").channel == 2 && parse("V2 SET 3 1 500").value);
  assert(command_in_window(parse("V2 SET 3 1 500"),0));
  assert(command_in_window(parse("V2 SET 3 1 500"),499));
  assert(!command_in_window(parse("V2 SET 3 1 500"),500));
  assert(!command_in_window(parse("V2 SET 3 1 1000"),0));
  for (auto packet : {"", "STATUS", "V1 STATUS", "V2 SET 0 1 500", "V2 SET 4 1 500",
                      "V2 SET 1 2 500", "V2 TOGGLE 1", "V2 SET 1 1 500\n", "V2 REBOOT",
                      "V2 SET 1 1 500;reboot", "V2 SET 1 1 500 V2 SET 2 0 500", "V2 SET 1 1",
                      "V2 SET 1 1 0", "V2 SET 1 1 0500", "V2 SET 1 1 -1", "V2 SET 1 1 +1",
                      "V2 SET 1 1 18446744073709551616"})
    assert(parse(packet).operation == Operation::INVALID);
  assert(parse(std::string("V2 STATUS\0",10)).operation == Operation::INVALID);
}
''')

    def test_ipc_peer_check_status_and_no_replay_without_hardware(self):
        self.compile_run(r'''
#define main service_main
#include "main.cpp"
#undef main
#include <cassert>
static bool root_peer=true;
extern "C" int __wrap_getsockopt(int, int level, int option, void *data, socklen_t *length) {
  assert(level==SOL_SOCKET && option==SO_PEERCRED && *length==sizeof(ucred));
  auto *peer=static_cast<ucred*>(data); *peer={}; peer->uid=root_peer?0:1000; return 0;
}
int main() {
  ServiceEngine engine; // No setup: must NEVER open real hardware.
  int pair[2]; assert(socketpair(AF_UNIX,SOCK_SEQPACKET|SOCK_NONBLOCK,0,pair)==0);
  char reply[512];
  handle_client(pair[1],engine); // silent peer does not wait or emit a command
  assert(recv(pair[0],reply,sizeof(reply),MSG_DONTWAIT)<0 && errno==EAGAIN);
  root_peer=false;
  assert(send(pair[0],"V2 STATUS",9,0)==9); handle_client(pair[1],engine);
  assert(recv(pair[0],reply,sizeof(reply),MSG_DONTWAIT)<0 && errno==EAGAIN);
  // Remove the refused packet; it is never replayed as a future request.
  assert(recv(pair[1],reply,sizeof(reply),MSG_DONTWAIT)==9);
  root_peer=true;
  assert(send(pair[0],"V2 STATUS",9,0)==9); handle_client(pair[1],engine);
  auto size=recv(pair[0],reply,sizeof(reply),MSG_DONTWAIT);
  assert(size>0 && std::string(reply,size)=="V2 1 0 0 0 0 0 -1 0 Not initialized");
  assert(send(pair[0],"V2 SET 1 1 500",14,0)==14); handle_client(pair[1],engine);
  size=recv(pair[0],reply,sizeof(reply),MSG_DONTWAIT);
  assert(size>0 && std::string(reply,size)=="V2 0 0 0 0 0 0 -1 0 Not initialized");
  assert(send(pair[0],"V2 REBOOT",9,0)==9); handle_client(pair[1],engine);
  size=recv(pair[0],reply,sizeof(reply),MSG_DONTWAIT);
  assert(size>0 && std::string(reply,size)=="V2 ERROR invalid_request");
  std::string huge(100,'x'); assert(send(pair[0],huge.data(),huge.size(),0)==100);
  handle_client(pair[1],engine);
  assert(recv(pair[0],reply,sizeof(reply),MSG_DONTWAIT)<0 && errno==EAGAIN);
  close(pair[0]); close(pair[1]);
}
''', [DRIVER / "relay_engine.cpp", DRIVER / "service_client.cpp"], ["-Wl,--wrap=getsockopt"])

    def test_reply_validation_and_formatting_bounds(self):
        self.compile_run(r'''
#include "protocol.h"
#include <cassert>
#include <string>
using namespace tpp06_service;
int main() {
  Reply reply;char out[MAX_REPLY];
  assert(parse_reply("V2 1 1 0 1 0 1 -1 0 Ready",reply));
  assert(reply.accepted && reply.available && !reply.fault && reply.states[0] &&
         !reply.states[1] && reply.states[2] && reply.mute==-1 && reply.diagnostic=="Ready");
  const int size=format_reply(out,sizeof(out),reply);
  assert(size>0 && std::string(out,size)=="V2 1 1 0 1 0 1 -1 0 Ready");
  assert(format_reply(out,8,reply)==-1);
  for (const auto &packet : {"", "V1 1 1 0 1 0 1 -1 0 Ready", "V2 1 1 1 1 0 1 -1 0 Ready",
       "V2 1 2 0 1 0 1 -1 0 Ready", "V2 1 1 0 -1 0 1 -1 0 Ready",
       "V2 1 1 0 1 0 1 -2 0 Ready", "V2 1 1 0 1 0 1 2 0 Ready",
       "V2 1 1 0 1 0 1 0 4096 Ready", "V2 1 1 0 1 0 1 -1 00 Ready",
       "V2 1 1 0 1 0 1 -1 0 ", "V2 1 1 0 1 0 1 -1 0 Ready\n",
       "V2 1 1 0 1 0 1 -1 0 \x1bReady", "V2 1 1 0 1 0 1 -1 0 Pr\xc3\xaat"}) {
    Reply unchanged=reply;assert(!parse_reply(packet,unchanged));assert(unchanged.diagnostic=="Ready");
  }
  std::string diagnostic(192,'x');reply.diagnostic=diagnostic;
  assert(format_reply(out,sizeof(out),reply)>0);
  diagnostic+='x';reply.diagnostic=diagnostic;assert(format_reply(out,sizeof(out),reply)==-1);
  diagnostic=std::string("Ready\0ignored",13);reply.diagnostic=diagnostic;
  assert(format_reply(out,sizeof(out),reply)==-1);
  std::string packet="V2 1 1 0 1 0 1 -1 0 Ready";packet+='\0';
  assert(!parse_reply(packet,reply));
  // Exercise every size through and beyond both parser bounds with arbitrary
  // bytes (including NUL), without any I/O or unchecked indexing.
  uint32_t state=0x74303036;
  for(unsigned length=0;length<512;++length) {
    std::string bytes(length,'\0');
    for(char &byte:bytes) {state=state*1664525+1013904223;byte=char(state>>24);}
    assert(parse(bytes).operation==Operation::INVALID);
    assert(!parse_reply(bytes,reply));
  }
}
''', flags=["-fsanitize=address,undefined", "-fno-omit-frame-pointer"])

    def test_hardware_suite_without_esphome_headers_or_runtime(self):
        # The SAME fault/event/readback scenarios, compiled against only the
        # independent engine and a state observer, with all hardware syscalls mocked.
        observer = r'''
#include "relay_engine.h"
namespace esphome::text_sensor {
struct TextSensor { std::string state; };
}
namespace esphome { uint32_t millis(); }
namespace esphome::tpp06_local_relays {
class LocalRelays;
struct RelaySwitch {
  LocalRelays *parent{}; unsigned channel{}; bool state{};
  void turn_on(); void turn_off();
};
class LocalRelays : public RelayEngine {
 public:
  RelaySwitch *relays[3]{};
  text_sensor::TextSensor *sensor{};
  bool warning{};
  void set_relay(unsigned n, RelaySwitch *r) { relays[n]=r; r->parent=this; r->channel=n; }
  void set_mute_sensor(text_sensor::TextSensor *s) { sensor=s; }
 protected:
  uint32_t now_ms_() const override { return esphome::millis(); }
  void on_relay_(uint8_t n, bool v) override { relays[n]->state=v; }
  void on_mute_(const char *v) override { if(sensor) sensor->state=v; }
  void on_diagnostic_(const char *, bool w) override { warning=w; }
};
void RelaySwitch::turn_on() { parent->command(channel,true); }
void RelaySwitch::turn_off() { parent->command(channel,false); }
}
'''
        program = PROGRAM.replace('#include "local_relays.h"', observer).replace(
            '#include "esphome/components/text_sensor/text_sensor.h"', '')
        flags = ["-Wl,--wrap="+name for name in (
            "uname", "opendir", "readdir", "closedir", "open", "close", "flock", "read", "write", "ioctl", "syscall")]
        self.compile_run(program, [DRIVER / "relay_engine.cpp"], flags)
