#pragma once
#ifdef __linux__
// Read-only libc/kernel smoke test. Never initialize ESPHome, GPIO, evdev,
// preferences, network connections, a daemon, or a persistent socket/lock.
#include <cerrno>
#include <cstdio>
#include <cstring>
#include <fcntl.h>
#include <poll.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

namespace tpp06_runtime {
// A trusted build's capability declaration, NOT an authenticity signature.
// Installers must inspect this ELF section before invoking an otherwise
// possibly unsupported option (a legacy UI could ignore it and start normally).
inline constexpr char preflight_contract[] __attribute__((used, retain, section(".tpp06.preflight"))) =
    "TPP06_RUNTIME_PREFLIGHT_V1:readonly";

inline int failure(const char *step, int error) {
  std::fprintf(stderr, "TPP06_RUNTIME_PREFLIGHT_V1 FAIL %s errno=%d\n", step, error);
  return 1;
}

inline bool same_node(const struct stat &a, const struct stat &b) {
  return a.st_dev == b.st_dev && a.st_ino == b.st_ino && a.st_mode == b.st_mode &&
         a.st_uid == b.st_uid && a.st_nlink == b.st_nlink && a.st_size == b.st_size;
}

inline int preflight(const char *directory, const char *regular) {
  struct stat path_info{}, fd_info{};
  errno = 0;
  if (lstat(directory, &path_info) != 0) return failure("lstat-directory", errno);
  if (!S_ISDIR(path_info.st_mode) || path_info.st_uid != 0 ||
      (path_info.st_mode & 07777) != 0700) return failure("directory-permissions", 0);
  int fd = open(directory, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
  if (fd < 0) return failure("open-directory", errno);
  const int dir_result = fstat(fd, &fd_info), dir_errno = errno;
  close(fd);
  if (dir_result != 0) return failure("fstat-directory", dir_errno);
  if (!same_node(path_info, fd_info)) return failure("directory-changed", 0);

  if (lstat(regular, &path_info) != 0) return failure("lstat-file", errno);
  if (!S_ISREG(path_info.st_mode) || path_info.st_uid != 0 || path_info.st_nlink != 1 ||
      (path_info.st_mode & 07077) != 0 || path_info.st_size < 4)
    return failure("file-permissions", 0);
  fd = open(regular, O_RDONLY | O_NOFOLLOW | O_CLOEXEC | O_NONBLOCK);
  if (fd < 0) return failure("open-file", errno);
  const int file_result = fstat(fd, &fd_info), file_errno = errno;
  if (file_result != 0 || !same_node(path_info, fd_info)) {
    close(fd);
    return failure(file_result != 0 ? "fstat-file" : "file-changed", file_result != 0 ? file_errno : 0);
  }
  char magic[4]{};
  const ssize_t count = pread(fd, magic, sizeof(magic), 0);
  const int read_errno = errno;
  close(fd);
  if (count != sizeof(magic) || std::memcmp(magic, "\177ELF", sizeof(magic)) != 0)
    return failure("pread-elf", count < 0 ? read_errno : 0);

  timespec now{};
  if (clock_gettime(CLOCK_MONOTONIC, &now) != 0) return failure("clock-monotonic", errno);
  if (now.tv_sec < 0 || now.tv_nsec < 0 || now.tv_nsec >= 1000000000L)
    return failure("clock-value", 0);
  if (poll(nullptr, 0, 0) != 0) return failure("poll", errno);
  int pair[2];
  if (socketpair(AF_UNIX, SOCK_SEQPACKET | SOCK_CLOEXEC | SOCK_NONBLOCK, 0, pair) != 0)
    return failure("socketpair", errno);
  ucred peer{};
  socklen_t length = sizeof(peer);
  char response = 0;
  const bool ipc_ok = getsockopt(pair[0], SOL_SOCKET, SO_PEERCRED, &peer, &length) == 0 &&
      length == sizeof(peer) && peer.uid == geteuid() &&
      send(pair[0], "P", 1, MSG_DONTWAIT | MSG_NOSIGNAL) == 1 &&
      recv(pair[1], &response, 1, MSG_DONTWAIT) == 1 && response == 'P';
  const int ipc_errno = errno;
  close(pair[0]); close(pair[1]);
  if (!ipc_ok) return failure("local-ipc", ipc_errno);
  std::puts("TPP06_RUNTIME_PREFLIGHT_V1 OK");
  return 0;
}
}  // namespace tpp06_runtime
#endif  // __linux__
