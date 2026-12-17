"""No hardware access: metadata/IPC faults and early entry-point dispatch."""
from pathlib import Path
import importlib.util
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(shutil.which("g++"), "native compiler required")
class RuntimePreflightTests(unittest.TestCase):
    @unittest.skipUnless(importlib.util.find_spec("elftools"), "pyelftools required")
    def test_capability_survives_release_linker_garbage_collection_and_stripping(self):
        from elftools.elf.elffile import ELFFile
        with tempfile.TemporaryDirectory() as temp:
            cpp, executable = Path(temp) / "test.cpp", Path(temp) / "test"
            cpp.write_text('#include "runtime_preflight.h"\nint main(){return 0;}\n')
            other = Path(temp) / "other.cpp"
            # ESPHome's generated esphome.h includes component headers too:
            # multiple translation units must not duplicate the ELF marker.
            other.write_text('#include "runtime_preflight.h"\nint other(){return 1;}\n')
            subprocess.run(["g++", "-std=c++17", "-Os", "-ffunction-sections", "-fdata-sections",
                            "-Wl,--gc-sections", "-Wl,--strip-all",
                            "-I" + str(ROOT / "esphome-components/host"), str(cpp), str(other), "-o", str(executable)],
                           capture_output=True, check=True, timeout=40)
            with executable.open("rb") as stream:
                section = ELFFile(stream).get_section_by_name(".tpp06.preflight")
                self.assertIsNotNone(section)
                self.assertIn(section.header.sh_flags, (2, 0x200002))
                self.assertEqual(section.data(), b"TPP06_RUNTIME_PREFLIGHT_V1:readonly\0")

    def test_checks_and_enosys_fail_closed_without_hardware_or_file_writes(self):
        source = r'''
#include "runtime_preflight.h"
#include <cassert>
#include <string>
static std::string fault;
static int opened=0, closed=0;
static bool fail(const char *step) { if(fault==step) {errno=ENOSYS;return true;} return false; }
static void metadata(struct stat *st, bool directory) {
  *st={}; st->st_mode=(directory?S_IFDIR|0700:S_IFREG|0600);
  st->st_uid=0;st->st_nlink=1;st->st_size=4;st->st_ino=directory?1:2;
}
extern "C" int __wrap_lstat(const char *path, struct stat *st) {
  assert(std::string(path)=="/probe-dir" || std::string(path)=="/probe-elf");
  bool dir=std::string(path)=="/probe-dir";
  if(fail(dir?"lstat-directory":"lstat-file")) return -1;
  metadata(st,dir);
  if(fault=="symlink" && !dir) st->st_mode=S_IFLNK|0700;
  if(fault=="directory-permissions" && dir) st->st_mode=S_IFDIR|0777;
  if(fault=="file-permissions" && !dir) st->st_mode=S_IFREG|0666;
  if(fault=="owner") st->st_uid=1000;
  if(fault=="hardlink" && !dir) st->st_nlink=2;
  return 0;
}
extern "C" int __wrap_open(const char *path,int flags,...) {
  assert(std::string(path)=="/probe-dir" || std::string(path)=="/probe-elf");
  assert((flags & O_ACCMODE)==O_RDONLY && !(flags & (O_CREAT|O_TRUNC)));
  assert((flags & (O_CLOEXEC|O_NOFOLLOW))==(O_CLOEXEC|O_NOFOLLOW));
  bool dir=std::string(path)=="/probe-dir";
  if(fail(dir?"open-directory":"open-file")) return -1;
  ++opened;return dir?10:11;
}
extern "C" int __wrap_fstat(int fd,struct stat *st) {
  assert(fd==10 || fd==11);
  if(fail(fd==10?"fstat-directory":"fstat-file")) return -1;
  metadata(st,fd==10);
  if(fault==(fd==10?"directory-changed":"file-changed")) ++st->st_ino;
  return 0;
}
extern "C" int __wrap_close(int fd) { assert(fd==10 || fd==11 || fd==20 || fd==21); ++closed;return 0; }
extern "C" ssize_t __wrap_pread(int fd,void *data,size_t size,off_t offset) {
  assert(fd==11 && size==4 && offset==0);
  if(fail("pread-elf")) return -1;
  std::memcpy(data,fault=="bad-elf"?"bad!":"\177ELF",4);return 4;
}
extern "C" int __wrap_clock_gettime(clockid_t clock,timespec *now) {
  assert(clock==CLOCK_MONOTONIC);if(fail("clock")) return -1;
  *now={1,0};if(fault=="clock-value") now->tv_nsec=1000000000L;return 0;
}
extern "C" int __wrap_poll(pollfd *fds,nfds_t count,int timeout) {
  assert(fds==nullptr && count==0 && timeout==0);return fail("poll")?-1:0;
}
extern "C" int __wrap_socketpair(int domain,int type,int protocol,int *pair) {
  assert(domain==AF_UNIX && type==(SOCK_SEQPACKET|SOCK_CLOEXEC|SOCK_NONBLOCK) && protocol==0);
  if(fail("socketpair")) return -1;opened+=2;pair[0]=20;pair[1]=21;return 0;
}
extern "C" int __wrap_getsockopt(int fd,int level,int option,void *data,socklen_t *size) {
  assert(fd==20 && level==SOL_SOCKET && option==SO_PEERCRED && *size==sizeof(ucred));
  if(fail("peer")) return -1;
  *static_cast<ucred*>(data)={};static_cast<ucred*>(data)->uid=geteuid()+(fault=="bad-peer");return 0;
}
extern "C" ssize_t __wrap_send(int fd,const void *data,size_t size,int flags) {
  assert(fd==20 && size==1 && *static_cast<const char*>(data)=='P' && flags==(MSG_DONTWAIT|MSG_NOSIGNAL));
  return fail("send")?-1:1;
}
extern "C" ssize_t __wrap_recv(int fd,void *data,size_t size,int flags) {
  assert(fd==21 && size==1 && flags==MSG_DONTWAIT);
  if(fail("recv")) return -1;*static_cast<char*>(data)=fault=="bad-reply"?'X':'P';return 1;
}
int main() {
  for(const auto *scenario : {"", "lstat-directory", "fstat-directory", "directory-permissions", "owner",
      "open-directory", "directory-changed", "lstat-file", "open-file", "fstat-file", "file-changed",
      "symlink", "file-permissions", "hardlink", "pread-elf", "bad-elf", "clock", "clock-value",
      "poll", "socketpair", "peer", "bad-peer", "send", "recv", "bad-reply"}) {
    fault=scenario;opened=closed=0;
    assert(tpp06_runtime::preflight("/probe-dir","/probe-elf")== (fault.empty()?0:1));
    assert(opened==closed);
  }
}
'''
        wrappers = ("lstat", "open", "fstat", "close", "pread", "clock_gettime", "poll",
                    "socketpair", "getsockopt", "send", "recv")
        with tempfile.TemporaryDirectory() as temp:
            cpp, executable = Path(temp) / "test.cpp", Path(temp) / "test"
            cpp.write_text(source)
            built = subprocess.run(["g++", "-std=c++17", "-Wall", "-Wextra", "-Werror",
                                    "-Wno-misleading-indentation", "-fsanitize=address,undefined",
                                    "-I" + str(ROOT / "esphome-components/host"), str(cpp),
                                    *["-Wl,--wrap=" + name for name in wrappers], "-o", str(executable)],
                                   capture_output=True, text=True, timeout=40)
            self.assertEqual(built.returncode, 0, built.stderr)
            result = subprocess.run([str(executable)], capture_output=True, text=True, timeout=5)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout.strip(), "TPP06_RUNTIME_PREFLIGHT_V1 OK")
            self.assertIn("FAIL lstat-directory errno=38", result.stderr)
            self.assertIn("FAIL fstat-file errno=38", result.stderr)

    def test_both_entry_points_dispatch_before_any_initialization(self):
        for path in (ROOT / "esphome-components/host/core.cpp", ROOT / "device/relay-service/main.cpp"):
            body = path.read_text().split("int main(int argc, char **argv) {", 1)[1]
            first = body.index('std::strcmp(argv[1], "--tpp06-runtime-preflight")')
            end = body.index("return argc == 4 ? tpp06_runtime::preflight(argv[2], argv[3]) : 2;")
            self.assertLess(first, end)
            for operation in ("setup_preferences();", "setup();", "serve_switch();", "runtime_directory()"):
                if operation in body:
                    self.assertGreater(body.index(operation), end)
