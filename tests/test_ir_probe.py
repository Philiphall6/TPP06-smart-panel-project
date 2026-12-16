"""Compile/query a mocked LIRC device. No real IR device opened or written."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class IRProbeTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("gcc"), "native compiler required")
    def test_only_get_features_on_a_read_only_character_device(self):
        source = r'''
#define main probe_main
#include "tpp06-ir-probe.c"
#undef main
#include <assert.h>
#include <stdarg.h>
static int opens=0, queries=0, closes=0, character=1, query_error=0;
int __wrap_open(const char *path, int flags, ...) {
  assert(!strcmp(path,"/dev/lirc0"));
  assert(flags == (O_RDONLY|O_NONBLOCK|O_CLOEXEC|O_NOFOLLOW)); ++opens; return 42;
}
int __wrap_fstat(int fd, struct stat *st) {
  assert(fd==42); memset(st,0,sizeof(*st)); st->st_mode=character?S_IFCHR:S_IFREG; return 0;
}
int __wrap_ioctl(int fd, unsigned long request, ...) {
  assert(fd==42 && request==LIRC_GET_FEATURES); ++queries;
  va_list args; va_start(args,request); uint32_t *value=va_arg(args,uint32_t*); va_end(args);
  *value=LIRC_CAN_SEND_PULSE|LIRC_CAN_SET_SEND_CARRIER; return query_error?-1:0;
}
int __wrap_close(int fd) { assert(fd==42); ++closes; return 0; }
int main(void) {
  char name[]="test", query[]="--query-features", invalid[]="--send";
  char *args[]={name,query,NULL};
  assert(probe_main(1,args)==0 && opens==0);
  assert(probe_main(2,args)==0 && opens==1 && queries==1 && closes==1);
  character=0;
  assert(probe_main(2,args)==1 && queries==1 && closes==2);
  character=1; query_error=1;
  assert(probe_main(2,args)==1 && queries==2 && closes==3);
  args[1]=invalid; assert(probe_main(2,args)==2 && opens==3);
}
'''
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            (folder / "test.c").write_text(source)
            binary = folder / "test"
            result = subprocess.run([
                "gcc", "-std=c11", "-D_GNU_SOURCE", "-Wall", "-Wextra", "-Werror",
                "-I"+str(ROOT / "device"), str(folder / "test.c"), "-o", str(binary),
                *["-Wl,--wrap="+name for name in ("open", "close", "ioctl", "fstat")]],
                capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr)
            result = subprocess.run([str(binary)], capture_output=True, text=True, timeout=5)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("IR_SEND_PULSE=reported", result.stdout)
            self.assertIn("IR_RECEIVE_MODE2=not_reported", result.stdout)
            self.assertIn("IR_OPTICAL_TEST=not_performed", result.stdout)
