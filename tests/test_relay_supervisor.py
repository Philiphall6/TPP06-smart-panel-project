"""Supervisor/boot-policy tests: mocked lifecycle, temporary files, no panel I/O."""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SERVICE = ROOT / "device/relay-service"
BOOT = ROOT / "device/tpp06-relay-start.sh"
MULTIBOOT = ROOT / "device/tpp06-multiboot.sh"

NATIVE = r'''
#include "supervisor.h"
#include <cassert>
#include <cstdarg>
#include <string>
#include <vector>
static volatile sig_atomic_t halted=0;
static bool lock_busy=false, unsafe=false, fork_fail=false, lost_child=false, hung=false, hard_stop=false;
static int forks=0, reaped=0, exit_status=0, interrupted=0, waits=0, term_sent=0, kill_sent=0;
static unsigned elapsed=0;
static std::vector<std::string> phases;
extern "C" int __wrap_open(const char *p,int flags,...) {
  assert(flags & O_NOFOLLOW);assert(flags & O_CLOEXEC);
  const std::string path(p);
  if(path=="/var/run/tpp06-relays/supervisor.lock")return 81;
  assert(path=="/var/run/tpp06-relays/supervisor.state");return 82;
}
extern "C" int __wrap_fstat(int fd,struct stat *st) {
  assert(fd==81 || fd==82);*st={};st->st_uid=unsafe?1000:0;
  st->st_mode=S_IFREG|0600;st->st_nlink=1;return 0;
}
extern "C" int __wrap_flock(int fd,int op) {
  assert(fd==81 && op==(LOCK_EX|LOCK_NB));return lock_busy?-1:0;
}
extern "C" int __wrap_close(int fd){assert(fd==81 || fd==82);return 0;}
extern "C" int __wrap_ftruncate(int fd,off_t size){assert(fd==82 && size==0);return 0;}
extern "C" ssize_t __wrap_write(int fd,const void *data,size_t size){
  assert(fd==82 && size<128);phases.emplace_back(static_cast<const char*>(data),size);return size;
}
extern "C" pid_t __wrap_fork(){++forks;return fork_fail?-1:100+forks;}
extern "C" pid_t __wrap_waitpid(pid_t child,int *status,int flags){
  assert(child==100+forks && child>0);assert(flags==WNOHANG || flags==0);++waits;
  if(interrupted){--interrupted;errno=EINTR;return -1;}
  if(lost_child){errno=ECHILD;return -1;}
  if(hung && !kill_sent && (!term_sent || hard_stop))return 0;
  *status=exit_status;++reaped;return child;
}
extern "C" int __wrap_poll(pollfd *fds,nfds_t count,int timeout){
  assert(fds==nullptr && count==0);assert(timeout==100 || timeout==1000);elapsed+=timeout;
  if(timeout==1000 || (hung && elapsed>=300))halted=1;
  return 0;
}
extern "C" int __wrap_kill(pid_t pid,int sig){
  assert(pid==100+forks && pid>0 && reaped==0 && !lost_child);
  if(sig==SIGTERM)++term_sent;else {assert(sig==SIGKILL);++kill_sent;}return 0;
}
static int forbidden_worker(){assert(false);return 1;} // fork child is simulated
static void reset(){
  halted=0;lock_busy=unsafe=fork_fail=lost_child=hung=hard_stop=false;
  forks=reaped=exit_status=interrupted=waits=term_sent=kill_sent=0;elapsed=0;phases.clear();
}
int main(){
  for(int status:{0,1<<8,SIGTERM,SIGINT}){
    reset();exit_status=status;
    assert(tpp06_service::supervise_worker(forbidden_worker,halted)==0);
    assert(forks==1 && reaped==1 && term_sent==0 && kill_sent==0);
    assert(phases[2].find("maintenance")!=std::string::npos);
  }
  reset();exit_status=SIGKILL;
  tpp06_service::supervise_worker(forbidden_worker,halted);
  assert(forks==4 && reaped==4 && elapsed==8000 && term_sent==0); // 1+2+4 s, then latched
  assert(phases[phases.size()-2].find("maintenance")!=std::string::npos);
  for(int failure=0;failure<2;++failure){
    reset();lock_busy=failure==0;unsafe=failure==1;
    assert(tpp06_service::supervise_worker(forbidden_worker,halted)==1);
    assert(forks==0 && phases.empty());
  }
  reset();fork_fail=true;tpp06_service::supervise_worker(forbidden_worker,halted);
  assert(forks==1 && term_sent==0 && phases[1].find("fork-failed")!=std::string::npos);
  reset();lost_child=true;tpp06_service::supervise_worker(forbidden_worker,halted);
  assert(forks==1 && term_sent==0 && kill_sent==0);
  reset();interrupted=2;tpp06_service::supervise_worker(forbidden_worker,halted);
  assert(forks==1 && waits==3 && reaped==1);
  for(int hard=0;hard<2;++hard){
    reset();hung=true;hard_stop=hard;tpp06_service::supervise_worker(forbidden_worker,halted);
    assert(forks==1 && term_sent==1 && kill_sent==hard && reaped==1);
  }
  // Once ownership is lost or a child has been reaped, cleanup sends no signal.
  reset();forks=1;lost_child=true;tpp06_service::stop_child(101);assert(term_sent==0);
  reset();forks=1;tpp06_service::stop_child(101);assert(term_sent==0 && reaped==1);
}
'''


@unittest.skipUnless(shutil.which("g++"), "native compiler required")
class RelaySupervisorNativeTests(unittest.TestCase):
    def test_bounded_restart_latch_lock_and_child_identity(self):
        with tempfile.TemporaryDirectory(prefix="tpp06-relay-supervisor-") as directory:
            root = Path(directory)
            source, binary = root/"test.cpp", root/"test"
            source.write_text(NATIVE)
            result = subprocess.run([
                "g++", "-std=c++17", "-Wall", "-Wextra", "-Werror", "-fsanitize=address,undefined",
                "-I"+str(SERVICE), str(source), "-o", str(binary),
                *["-Wl,--wrap="+name for name in ("open", "fstat", "flock", "close", "ftruncate",
                                               "write", "fork", "waitpid", "poll", "kill")]],
                capture_output=True, text=True, timeout=40)
            self.assertEqual(result.returncode, 0, result.stderr)
            result = subprocess.run([str(binary)], capture_output=True, text=True, timeout=5)
            self.assertEqual(result.returncode, 0, result.stderr)


class RelayBootTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="tpp06-relay-boot-")
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.relay = self.base/"relay-service"
        self.relay.mkdir(mode=0o700)
        self.env = {**os.environ, "TPP06_BASE": str(self.base), "TPP06_SESSION_SECONDS": "0"}
        self.boot = BOOT.read_text().rsplit('\ncase "${1:-status}" in', 1)[0]
        self.multi = MULTIBOOT.read_text().rsplit('\ncase "$1" in', 1)[0]
        for name, value in {"no_stock_fallback": "owner", "boot_policy": "persistent",
                            "network_mode": "isolated", "local_control_confirmed": "yes",
                            "persistent_confirmed": "yes", "mode": "esphome"}.items():
            (self.base/name).write_text(value+"\n")
        # Mock executable records invocations; NEVER run a real relay binary.
        self.binary = self.relay/"tpp06-relay-service"
        self.binary.write_text('''#!/bin/sh
echo "$1" >> "$TPP06_BASE/relay-calls"
case "$1" in
 --status) test -f "$TPP06_BASE/fake-ready" ;;
 --supervise-switch) test ! -f "$TPP06_BASE/fake-fail" && touch "$TPP06_BASE/fake-ready" ;;
 *) exit 97 ;;
esac
''')
        self.binary.chmod(0o700)
        self.marker = self.relay/"commissioned"
        self.marker.write_text("TPP06_RELAY_SERVICE_V2\n"+hashlib.sha256(self.binary.read_bytes()).hexdigest()+"\n")
        self.marker.chmod(0o600)

    def run_shell(self, functions, code):
        # File content/modes/hash are real temporary files; only ownership is
        # simulated so these offline tests also run as an unprivileged user.
        boundary = '''
id() { echo 0; }
relay_stat() { command stat "$@" | sed 's/^[0-9]*:/0:/'; }
sync() { :; }
sleep() { command sleep 0.01; }
'''
        return subprocess.run(["sh", "-c", functions+boundary+code, "policy-test"], env=self.env,
                              capture_output=True, text=True, timeout=8)

    def test_boot_start_then_idempotent_status_without_second_worker(self):
        result = self.run_shell(self.boot, "relay_start_commissioned && relay_start_commissioned")
        self.assertEqual(result.returncode, 0, result.stderr)
        calls = (self.base/"relay-calls").read_text().splitlines()
        self.assertEqual(calls.count("--supervise-switch"), 1)
        self.assertTrue(all(c in ("--status", "--supervise-switch") for c in calls))

    def test_bad_marker_hash_permissions_or_policy_never_executes_binary(self):
        original = self.marker.read_text()
        for failure in ("empty", "extra-line", "hash", "mode", "trial", "network", "confirmation", "no-owner"):
            with self.subTest(failure=failure):
                self.marker.write_text(original);self.marker.chmod(0o600)
                self.env["TPP06_SESSION_SECONDS"] = "0"
                (self.base/"network_mode").write_text("isolated\n")
                (self.base/"local_control_confirmed").write_text("yes\n")
                (self.base/"no_stock_fallback").write_text("owner\n")
                if failure=="empty": self.marker.write_text("")
                if failure=="extra-line": self.marker.write_text(original+"extra\n")
                if failure=="hash": self.marker.write_text("TPP06_RELAY_SERVICE_V2\n"+"0"*64+"\n")
                if failure=="mode": self.marker.chmod(0o666)
                if failure=="trial": self.env["TPP06_SESSION_SECONDS"]="60"
                if failure=="network": (self.base/"network_mode").write_text("learning\n")
                if failure=="confirmation": (self.base/"local_control_confirmed").write_text("no\n")
                if failure=="no-owner": (self.base/"no_stock_fallback").unlink()
                result = self.run_shell(self.boot, "relay_start_commissioned")
                self.assertNotEqual(result.returncode,0)
                self.assertFalse((self.base/"relay-calls").exists())

    def test_status_does_not_start_service_and_failed_start_is_bounded(self):
        result = self.run_shell(self.boot, 'relay_commission_valid && "$RELAY_BIN" --status')
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual((self.base/"relay-calls").read_text().strip(), "--status")
        (self.base/"fake-fail").touch()
        result = self.run_shell(self.boot, "relay_start_commissioned")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual((self.base/"relay-calls").read_text().splitlines().count("--supervise-switch"),1)

    def test_relay_service_starts_before_ui_lookup_and_network_failure(self):
        # Exercise the real integration function, with a temporary helper only.
        helper = self.base/"tpp06-relay-start.sh"
        helper.write_text('#!/bin/sh\necho relays >> "$TPP06_BASE/events"\n')
        helper.chmod(0o700)
        result = self.run_shell(self.multi, '''
start_management_ssh() { echo ssh >> "$BASE/events"; }
engine_command() { echo ui-lookup >> "$BASE/events"; return 1; }
start_rescue_service() { echo rescue >> "$BASE/events"; return 1; }
start_independent_network() { echo network-failed >> "$BASE/events"; return 1; }
stock_runtime_present() { return 1; }
supervise
''')
        self.assertEqual(result.returncode,0,result.stderr)
        events = (self.base/"events").read_text().splitlines()
        self.assertEqual(events[0],"relays")
        self.assertIn("ui-lookup",events);self.assertIn("network-failed",events)
        self.assertEqual((self.base/"active_mode").read_text().strip(),"esphome-maintenance")

    def test_marker_absence_leaves_legacy_and_corruption_never_launches_stock(self):
        self.marker.unlink()
        self.assertEqual(self.run_shell(self.multi,"start_independent_relays").returncode,0)
        (self.base/"no_stock_fallback").unlink()
        for content in ("", "invalid"):
            self.marker.write_text(content)
            self.assertNotEqual(self.run_shell(self.multi,"start_stock").returncode,0)
            self.assertNotEqual(self.run_shell(self.multi,"start_independent_relays").returncode,0)
            self.assertFalse((self.base/"relay-calls").exists())

    def test_ui_stop_never_signals_a_relay_pid_reused_from_engine(self):
        proc = self.base/"proc"
        (proc/"sys/kernel/random").mkdir(parents=True)
        (proc/"sys/kernel/random/boot_id").write_text("boot\n")
        (self.base/"supervisor.boot_id").write_text("boot\n")
        (self.base/"supervisor.pid").write_text("41\n")
        (self.base/"engine.pid").write_text("42\n")
        for pid in ("41", "42"): (proc/pid).mkdir()
        (proc/"41/cmdline").write_bytes(b"sh\0policy-test\0supervise\0")
        (proc/"42/cmdline").write_bytes(b"/data/tpp06-cutter/relay-service/tpp06-relay-service\0--supervise-switch\0")
        self.env["TPP06_PROC_ROOT"]=str(proc)
        result = self.run_shell(self.multi, '''
kill() { [ "$1" = -0 ] || echo "$1" >> "$BASE/killed"; }
stop_supervisor
''')
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual((self.base/"killed").read_text().splitlines(),["41"])
        self.assertEqual((self.base/"mode").read_text().strip(),"esphome")
        self.assertFalse((self.base/"relay-calls").exists())
