"""Old-kernel directory compatibility; mocked syscalls, no device access."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

DRIVER = Path(__file__).resolve().parents[1] / 'esphome-components/tpp06_local_relays'
PROGRAM = r'''
#include "proc_directory.h"
#include <cassert>
#include <cstdarg>
#include <string>
using esphome::tpp06_local_relays::ProcDirectory;
static int libc_error=ENOSYS, open_error=0, syscall_error=0;
static int closes=0, opens=0, reads=0, interruptions=0, malformed=0;
static bool legacy=false, stream_error=false;
extern "C" DIR *__wrap_opendir(const char *path) {
 assert(std::string(path)=="/proc");
 if(libc_error) {errno=libc_error;return nullptr;}
 return reinterpret_cast<DIR*>(1);
}
extern "C" dirent *__wrap_readdir(DIR*) {
 errno=stream_error?ENOSYS:0;return nullptr;
}
extern "C" int __wrap_closedir(DIR*) {return 0;}
extern "C" int __wrap_open(const char *path,int flags,...) {
 assert(std::string(path)=="/proc" && (flags&O_DIRECTORY) && (flags&O_CLOEXEC));
 assert((flags&O_ACCMODE)==O_RDONLY);++opens;
 if(open_error) {errno=open_error;return -1;}return 123;
}
extern "C" int __wrap_close(int fd) {assert(fd==123);++closes;return 0;}
extern "C" long __wrap_syscall(long call,...) {
 va_list ap;va_start(ap,call);assert(va_arg(ap,int)==123);
 auto *data=va_arg(ap,char*);const size_t capacity=va_arg(ap,size_t);va_end(ap);
 if(interruptions>0) {--interruptions;errno=EINTR;return -1;}
 if(syscall_error) {errno=syscall_error;return -1;}
 if(call==SYS_getdents64 && legacy) {errno=ENOSYS;return -1;}
 assert(call==SYS_getdents64 || call==SYS_getdents);
 if(++reads>1) return 0;
 assert(capacity>=64);std::memset(data,0,64);
 const size_t field=call==SYS_getdents64?16:2*sizeof(unsigned long);
 const size_t name=field+2+(call==SYS_getdents64?1:0);
 uint16_t length=32;
 if(malformed==1) length=0;
 if(malformed==2) length=64;
 std::memcpy(data+field,&length,2);std::memcpy(data+name,"123",4);
 if(malformed==3) std::memset(data+name,'x',32-name);
 if(malformed==4) return name;
 if(malformed==5) return capacity+1;
 return 32;
}
static void reset() {
 libc_error=ENOSYS;open_error=syscall_error=closes=opens=reads=interruptions=malformed=0;
 legacy=stream_error=false;
}
int main() {
 for(bool old : {false,true}) {
  reset();legacy=old;
  {ProcDirectory dir;assert(dir.open());assert(std::string(dir.next())=="123");
   assert(dir.next()==nullptr && dir.error()==0);}
  assert(opens==1 && closes==1);
 }
 reset();libc_error=EACCES;
 {ProcDirectory dir;assert(!dir.open() && dir.error()==EACCES);}assert(opens==0);
 reset();open_error=EACCES;
 {ProcDirectory dir;assert(!dir.open() && dir.error()==EACCES);}assert(closes==0);
 for(int err : {EIO,EACCES,ENOSYS}) {
  reset();syscall_error=err;
  {ProcDirectory dir;assert(dir.open() && !dir.next() && dir.error()==err);}
  assert(closes==1);
 }
 for(bool old : {false,true}) for(int bad=1;bad<=5;++bad) {
  reset();legacy=old;malformed=bad;
  {ProcDirectory dir;assert(dir.open() && !dir.next() && dir.error()==EIO);}
  assert(closes==1);
 }
 reset();interruptions=2;
 {ProcDirectory dir;assert(dir.open() && std::string(dir.next())=="123" && dir.error()==0);}
 reset();interruptions=100;
 {ProcDirectory dir;assert(dir.open() && !dir.next() && dir.error()==EINTR);}
 reset();libc_error=0;stream_error=true;
 {ProcDirectory dir;assert(dir.open() && std::string(dir.next())=="123");}
 assert(opens==1 && closes==1);
 reset();libc_error=0;
 {ProcDirectory dir;assert(dir.open() && !dir.next() && dir.error()==0);}
 assert(opens==0 && closes==0);
}
'''


class ProcDirectoryTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which('g++'), 'native compiler required')
    def test_libc_fallback_legacy_records_errors_and_cleanup(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source, binary = root / 'test.cpp', root / 'test'
            source.write_text(PROGRAM)
            command = ['g++', '-std=c++17', '-Wall', '-Wextra', '-Werror',
                       '-fsanitize=address,undefined', '-I'+str(DRIVER), str(source), '-o', str(binary)]
            command += ['-Wl,--wrap='+name for name in
                        ('opendir', 'readdir', 'closedir', 'open', 'close', 'syscall')]
            result = subprocess.run(command, capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr)
            result = subprocess.run([str(binary)], capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)
