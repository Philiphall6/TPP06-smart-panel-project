#pragma once
// Local lifecycle only. Never consult HA, networking, UI health or saved PIDs.
#include <cerrno>
#include <csignal>
#include <cstdio>
#include <fcntl.h>
#include <poll.h>
#include <sys/file.h>
#include <sys/prctl.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <unistd.h>

namespace tpp06_service {
class RestartBudget {
 public:
  // Only an unexpected signal permits a retry. An orderly stop, a setup error
  // or an in-process hardware fault must not be cleared by a restart loop.
  unsigned delay_ms(int status) {
    if (!WIFSIGNALED(status) || WTERMSIG(status) == SIGTERM || WTERMSIG(status) == SIGINT ||
        attempts_ >= 3) return 0;
    return 1000U << attempts_++;
  }
 private:
  unsigned attempts_{0};
};

inline void runtime_state(const char *path, const char *line, size_t size) {
  // Fixed-size last lifecycle state in tmpfs, not an ever-growing flash log.
  // Diagnostic failure must not kill a healthy lighting worker.
  if (size == 0 || size > 384) return;
  const int fd = open(path,
                      O_CREAT | O_WRONLY | O_CLOEXEC | O_NOFOLLOW, 0600);
  if (fd < 0) return;
  struct stat st{};
  if (fstat(fd, &st) == 0 && S_ISREG(st.st_mode) && st.st_uid == 0 &&
      st.st_nlink == 1 && (st.st_mode & 0777) == 0600 && ftruncate(fd, 0) == 0) {
    (void) write(fd, line, size);
  }
  close(fd);
}

inline void supervisor_state(const char *phase, pid_t child, int status) {
  char line[128];
  const int size = std::snprintf(line, sizeof(line), "V1 %s worker=%ld wait_status=%d\n",
                                 phase, static_cast<long>(child), status);
  if (size > 0 && size_t(size) < sizeof(line))
    runtime_state("/var/run/tpp06-relays/supervisor.state", line, size_t(size));
}

inline int supervisor_lock() {
  const int fd = open("/var/run/tpp06-relays/supervisor.lock",
                      O_CREAT | O_RDWR | O_CLOEXEC | O_NOFOLLOW, 0600);
  if (fd < 0) return -1;
  struct stat st{};
  if (fstat(fd, &st) != 0 || !S_ISREG(st.st_mode) || st.st_uid != 0 ||
      st.st_nlink != 1 || (st.st_mode & 0777) != 0600 || flock(fd, LOCK_EX | LOCK_NB) != 0) {
    close(fd); return -1;
  }
  return fd;
}

inline void stop_child(pid_t child) {
  // An unreaped child cannot have its PID reused. Never signal a stored PID or
  // a process group; an ECHILD result forbids any further signal.
  int status;
  pid_t result;
  do { result = waitpid(child, &status, WNOHANG); } while (result < 0 && errno == EINTR);
  if (result != 0) return;
  (void) kill(child, SIGTERM);
  for (unsigned i = 0; i < 20; ++i) {
    do { result = waitpid(child, &status, WNOHANG); } while (result < 0 && errno == EINTR);
    if (result != 0) return;
    (void) poll(nullptr, 0, 100);
  }
  (void) kill(child, SIGKILL);
  do { result = waitpid(child, &status, 0); } while (result < 0 && errno == EINTR);
}

inline int supervise_worker(int (*worker)(), volatile sig_atomic_t &stopped) {
  const int lock = supervisor_lock();
  if (lock < 0) { std::fputs("relay-supervisor: lock unavailable; no worker started\n", stderr); return 1; }
  RestartBudget budget;
  pid_t child = -1;
  unsigned delay = 0;
  bool latched = false;
  supervisor_state("starting", -1, 0);
  while (!stopped) {
    if (latched) {
      // Keep the lock until an explicit maintenance stop, including after a
      // failed setup. Restarting the UI must never reset this restart budget.
      (void) poll(nullptr, 0, 1000);
      continue;
    }
    while (delay && !stopped) {
      (void) poll(nullptr, 0, 100);
      delay -= 100;
    }
    if (stopped) break;
    const pid_t parent = getpid();
    child = fork();
    if (child == 0) {
      close(lock); // Only the supervisor owns this lock; worker owns GPIO lock.
      if (prctl(PR_SET_PDEATHSIG, SIGTERM) != 0 || getppid() != parent || stopped) _exit(1);
      _exit(worker());
    }
    if (child < 0) {
      std::fputs("relay-supervisor: fork failed; maintenance required\n", stderr);
      supervisor_state("fork-failed", -1, errno);
      latched = true; continue;
    }
    supervisor_state("worker-started", child, 0); // Not a readiness assertion.
    int status = 0;
    pid_t result = 0;
    while (!stopped) {
      result = waitpid(child, &status, WNOHANG);
      if (result == child || (result < 0 && errno != EINTR)) break;
      (void) poll(nullptr, 0, 100);
    }
    if (stopped) { stop_child(child); child = -1; break; }
    child = -1; // Reaped or ownership unknown: never signal this PID again.
    delay = result > 0 ? budget.delay_ms(status) : 0;
    latched = delay == 0;
    supervisor_state(latched ? "maintenance" : "crash-retry", -1, status);
    std::fprintf(stderr, "relay-supervisor: worker ended; %s\n",
                 latched ? "maintenance required (no automatic retry)" : "bounded crash retry scheduled");
  }
  supervisor_state("stopped", -1, 0);
  close(lock);
  return 0;
}
}  // namespace tpp06_service
