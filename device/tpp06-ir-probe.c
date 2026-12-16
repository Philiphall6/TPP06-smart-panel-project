/* Query-only candidate. No emission, carrier change, module loading or GPIO IO.
 * Requires an explicit argument; do not run against unknown hardware by default.
 */
#include <fcntl.h>
#include <linux/lirc.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/stat.h>
#include <unistd.h>

int main(int argc, char **argv) {
  if (argc != 2 || strcmp(argv[1], "--query-features") != 0) {
    puts("TPP06 IR probe: --query-features reads /dev/lirc0 capabilities only; no transmission.");
    return argc == 1 || (argc == 2 && strcmp(argv[1], "--help") == 0) ? 0 : 2;
  }
  int fd = open("/dev/lirc0", O_RDONLY | O_NONBLOCK | O_CLOEXEC | O_NOFOLLOW);
  struct stat st;
  uint32_t features = 0;
  if (fd < 0) { puts("IR_QUERY=unavailable"); return 1; }
  if (fstat(fd, &st) != 0 || !S_ISCHR(st.st_mode) ||
      ioctl(fd, LIRC_GET_FEATURES, &features) < 0) {
    close(fd); puts("IR_QUERY=unavailable"); return 1;
  }
  close(fd);
  puts("IR_QUERY=reported");
  printf("IR_SEND_PULSE=%s\n", features & LIRC_CAN_SEND_PULSE ? "reported" : "not_reported");
  printf("IR_SET_CARRIER=%s\n", features & LIRC_CAN_SET_SEND_CARRIER ? "reported" : "not_reported");
  printf("IR_RECEIVE_MODE2=%s\n", features & LIRC_CAN_REC_MODE2 ? "reported" : "not_reported");
  puts("IR_OPTICAL_TEST=not_performed");
  return 0;
}
