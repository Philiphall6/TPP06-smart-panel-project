// Candidate foreground daemon. Not installed or started by the build/test.
// Shares the real driver and lock with the current direct ESPHome adapter.
#include "relay_engine.h"
#include "service_client.h"
#include "protocol.h"
#include "supervisor.h"
#include "client_contract.h"
#include "key_mapping.h"
#include "../../esphome-components/host/runtime_preflight.h"
#include <array>
#include <cerrno>
#include <csignal>
#include <cstdio>
#include <cstring>
#include <poll.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/un.h>
#include <time.h>
#include <unistd.h>

using esphome::tpp06_local_relays::RelayEngine;
static volatile sig_atomic_t stopped = 0;
static void stop(int) { stopped = 1; }
using tpp06_service::DIRECTORY;
using tpp06_service::SOCKET;
static const char service_build_contract[] __attribute__((used, section(".tpp06.service"))) =
    "TPP06_RELAY_SERVICE_V2:switch3";
static const char service_key_map[] __attribute__((used, section(".tpp06.keymap"))) =
    "TPP06_RELAY_KEY_MAP_V1:" TPP06_SERVICE_KEY_MAP;

class ServiceEngine final : public RelayEngine {
 public:
  uint32_t now_ms_() const override {
    timespec ts{};
    if (clock_gettime(CLOCK_MONOTONIC, &ts) != 0) return 0;
    return uint32_t(uint64_t(ts.tv_sec) * 1000 + ts.tv_nsec / 1000000);
  }
  void on_diagnostic_(const char *message, bool) override {
    if (last_ == message) return;
    std::fprintf(stderr, "relays: %s\n", message);
    last_ = message;
    if (fault_recorded_ && last_ == "Stopped") return; // Preserve the setup fault, not just its shutdown.
    char line[256];
    const int size = std::snprintf(line, sizeof(line), "V1 fault=%d errno=%d %s\n",
                                   faulted(), ownership_errno(), message);
    if (size > 0 && size_t(size) < sizeof(line))
      tpp06_service::runtime_state("/var/run/tpp06-relays/worker.state", line, size_t(size));
    fault_recorded_ = faulted();
  }
  std::string last_;
  bool fault_recorded_{false};
};

static bool runtime_directory() {
  if (mkdir(DIRECTORY, 0700) != 0 && errno != EEXIST) return false;
  struct stat st{};
  return lstat(DIRECTORY, &st) == 0 && S_ISDIR(st.st_mode) &&
         st.st_uid == 0 && (st.st_mode & 0777) == 0700;
}

static int listen_local() {
  if (!runtime_directory()) return -1;
  struct stat st{};
  // Called only AFTER acquiring the driver's exclusive lock. A leftover socket
  // may be removed, never a symlink, ordinary file or a different owner's node.
  if (lstat(SOCKET, &st) == 0) {
    if (!S_ISSOCK(st.st_mode) || st.st_uid != 0 || unlink(SOCKET) != 0) return -1;
  } else if (errno != ENOENT) return -1;
  int fd = socket(AF_UNIX, SOCK_SEQPACKET | SOCK_NONBLOCK | SOCK_CLOEXEC, 0);
  if (fd < 0) return -1;
  sockaddr_un address{};
  address.sun_family = AF_UNIX;
  std::strcpy(address.sun_path, SOCKET);
  if (bind(fd, reinterpret_cast<sockaddr *>(&address), sizeof(address)) != 0) {
    close(fd); return -1;
  }
  if (chmod(SOCKET, 0600) != 0 || listen(fd, 4) != 0) {
    close(fd); unlink(SOCKET); return -1;
  }
  return fd;
}

static void handle_client(int fd, RelayEngine &engine) {
  ucred credentials{};
  socklen_t length = sizeof(credentials);
  if (getsockopt(fd, SOL_SOCKET, SO_PEERCRED, &credentials, &length) != 0 ||
      length != sizeof(credentials) || credentials.uid != 0) return;
  char packet[64];
  // A silent client must never block local keys. No delayed write/replay: a
  // client sends one packet and observes the reply or queries STATUS later.
  ssize_t size = recv(fd, packet, sizeof(packet), MSG_DONTWAIT | MSG_TRUNC);
  if (size <= 0 || size > static_cast<ssize_t>(sizeof(packet))) return;
  auto request = tpp06_service::parse({packet, size_t(size)});
  if (request.operation == tpp06_service::Operation::INVALID) {
    const char error[] = "V2 ERROR invalid_request";
    (void) send(fd, error, sizeof(error) - 1, MSG_DONTWAIT | MSG_NOSIGNAL);
    return;
  }
  uint64_t now;
  // A SET left in the socket backlog must not take effect after the caller's
  // deadline, even if this process was paused before accept(). Both processes
  // use the same Linux monotonic clock, not ESPHome's relative uptime.
  bool accepted = request.operation == tpp06_service::Operation::STATUS ||
                  (tpp06_service::monotonic_ms(now) && tpp06_service::command_in_window(request, now) &&
                   engine.command(request.channel, request.value));
  char reply[tpp06_service::MAX_REPLY];
  const int mute = std::strcmp(engine.mute_state(), "Actif") == 0 ? 1 :
                   std::strcmp(engine.mute_state(), "Inactif") == 0 ? 0 : -1;
  const int count = tpp06_service::format_reply(reply, sizeof(reply), {
      accepted, engine.control_available(), engine.faulted(),
      {engine.relay_state(0), engine.relay_state(1), engine.relay_state(2)},
      mute, engine.ownership_errno(), engine.diagnostic()});
  if (count > 0 && size_t(count) < sizeof(reply))
    (void) send(fd, reply, size_t(count), MSG_DONTWAIT | MSG_NOSIGNAL);
}

static int serve_switch() {
  if (stopped) return 0;
  ServiceEngine engine;
  tpp06_service::apply_key_map(engine);
  engine.set_control_enabled(true);
  engine.setup();
  if (!engine.ready()) { engine.on_shutdown(); return 1; }
  const int listener = listen_local();
  if (listener < 0) { engine.on_shutdown(); std::fputs("Local socket unavailable\n", stderr); return 1; }
  std::array<pollfd, 5> pending{};
  std::array<uint32_t, 5> accepted_at{};
  for (auto &item : pending) { item.fd = -1; item.events = POLLIN; }
  pending[0].fd = listener;
  while (!stopped) {
    engine.loop();
    int result = poll(pending.data(), pending.size(), 10);
    if (result < 0 && errno != EINTR) break;
    if (result < 0) continue;
    const uint32_t now = engine.now_ms_();
    // Four bounded, non-blocking client slots. A client can send after connect;
    // silence expires after 250 ms without stalling the physical input loop.
    for (size_t i = 1; i < pending.size() && !stopped; ++i) {
      if (pending[i].fd < 0) continue;
      const bool expired = uint32_t(now - accepted_at[i]) >= 250;
      if (!expired && !pending[i].revents) continue;
      if (!expired && (pending[i].revents & POLLIN)) handle_client(pending[i].fd, engine);
      close(pending[i].fd); pending[i].fd = -1;
      engine.loop();
    }
    if (pending[0].revents & POLLIN) {
      for (size_t i = 1; i < pending.size(); ++i) {
        if (pending[i].fd >= 0) continue;
        const int client = accept4(listener, nullptr, nullptr, SOCK_NONBLOCK | SOCK_CLOEXEC);
        if (client < 0) break;
        pending[i] = {client, POLLIN, 0}; accepted_at[i] = engine.now_ms_();
      }
    }
  }
  for (size_t i = 1; i < pending.size(); ++i) if (pending[i].fd >= 0) close(pending[i].fd);
  close(listener);
  unlink(SOCKET);
  engine.on_shutdown();  // Leaves relay levels unchanged.
  return 0;
}

class StatusProbe : public esphome::tpp06_local_relays::RelayServiceClient {
 public:
  bool received{false};
 protected:
  uint32_t now_ms_() const override {
    uint64_t now = 0;
    (void) tpp06_service::monotonic_ms(now);
    return uint32_t(now);
  }
  void on_service_snapshot_(const tpp06_service::Reply &reply) override {
    char packet[tpp06_service::MAX_REPLY];
    const int size = tpp06_service::format_reply(packet, sizeof(packet), reply);
    if (size > 0) std::puts(packet);
    received = true;
  }
};

static int probe_status() {
  StatusProbe client;
  client.service_setup();
  // Fixed number of polls also bounds this read-only probe on clock failure.
  for (unsigned i = 0; i < 50 && !client.received; ++i) {
    (void) poll(nullptr, 0, 10);
    client.service_loop();
  }
  const bool ready = client.received && client.service_available();
  if (!client.received) std::fputs("relay-status: unavailable\n", stderr);
  client.service_shutdown();
  return ready ? 0 : 1;
}

int main(int argc, char **argv) {
  if (argc == 2 && std::strcmp(argv[1], "--key-map") == 0) {
    std::puts(service_key_map);  // Read only, no root or hardware needed.
    return 0;
  }
  if (argc > 1 && std::strcmp(argv[1], "--tpp06-runtime-preflight") == 0)
    return argc == 4 ? tpp06_runtime::preflight(argv[2], argv[3]) : 2;
  if (argc == 3 && std::strcmp(argv[1], "--check-client") == 0) {
    const bool compatible = tpp06_service::check_client_contract(argv[2]);
    std::puts(compatible ? "relay-client: compatible V2" : "relay-client: incompatible or unverified");
    return compatible ? 0 : 1;
  }
  if (argc != 2 || (std::strcmp(argv[1], "--serve-switch") != 0 &&
                    std::strcmp(argv[1], "--supervise-switch") != 0 &&
                    std::strcmp(argv[1], "--status") != 0)) {
    std::puts(service_build_contract);
    std::puts(service_key_map);
    std::puts("TPP06 relay service candidate. Requires root to control hardware; not an installer.\n"
              "--tpp06-runtime-preflight DIR FILE: read-only libc/kernel checks; no hardware.\n"
              "--check-client FILE: read-only ELF client contract (no execution).\n"
              "--status: read-only local status (no hardware open, start or write).\n"
              "--key-map: compiled F1/F2/F3 mapping, read only.\n"
              "--serve-switch: compiled key mapping; foreground worker.\n"
              "--supervise-switch: independent worker, at most 3 crash retries.\n"
              "No HA/network dependency, stock launch, hardware-fault reset or output reset.");
    return argc == 1 || (argc == 2 && std::strcmp(argv[1], "--help") == 0) ? 0 : 2;
  }
  if (geteuid() != 0) { std::fputs("Root required\n", stderr); return 1; }
  if (std::strcmp(argv[1], "--status") == 0) return probe_status();
  umask(0077);
  std::signal(SIGINT, stop); std::signal(SIGTERM, stop);
  std::signal(SIGHUP, SIG_IGN); std::signal(SIGCHLD, SIG_DFL);
  if (std::strcmp(argv[1], "--supervise-switch") == 0) {
    if (!runtime_directory()) return 1;
    return tpp06_service::supervise_worker(serve_switch, stopped);
  }
  return serve_switch();
}
