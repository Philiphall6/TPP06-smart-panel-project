#include "service_client.h"
#include <cerrno>
#include <cstring>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/un.h>
#include <unistd.h>

namespace esphome::tpp06_local_relays {
bool RelayServiceClient::service_available() const {
  return service_started_ && !service_stopped_ && trusted_ && !publishing_ &&
         !command_pending_ && uint32_t(now_ms_() - last_snapshot_) < FRESH_MS;
}

void RelayServiceClient::service_close_() {
  if (service_fd_ >= 0) close(service_fd_);
  service_fd_ = -1;
  command_pending_ = false;
}

void RelayServiceClient::service_report_(const std::string &message, bool warning) {
  service_diagnostic_ = message;
  on_service_diagnostic_(service_diagnostic_.c_str(), warning);
}

void RelayServiceClient::service_failure_(const char *message) {
  service_close_();
  trusted_ = false;
  service_report_(message, true);
}

void RelayServiceClient::service_setup() {
  if (service_started_) return;
  service_started_ = true;
  last_poll_ = now_ms_() - POLL_MS;
  service_report_("Waiting for Linux relay service", true);
  service_loop();
}

bool RelayServiceClient::service_request_(const char *packet, size_t length, bool command) {
  // Verify the fixed, private runtime endpoint before each connection. The
  // server peer is verified independently, including restart detection for SET.
  struct stat directory{}, endpoint{};
  if (lstat(tpp06_service::DIRECTORY, &directory) != 0 || !S_ISDIR(directory.st_mode) ||
      directory.st_uid != 0 || (directory.st_mode & 0777) != 0700 ||
      lstat(tpp06_service::SOCKET, &endpoint) != 0 || !S_ISSOCK(endpoint.st_mode) ||
      endpoint.st_uid != 0 || (endpoint.st_mode & 0777) != 0600) {
    service_failure_("Linux relay socket absent or unsafe"); return false;
  }
  service_fd_ = socket(AF_UNIX, SOCK_SEQPACKET | SOCK_NONBLOCK | SOCK_CLOEXEC, 0);
  if (service_fd_ < 0) { service_failure_("Linux relay socket unavailable"); return false; }
  sockaddr_un address{};
  address.sun_family = AF_UNIX;
  std::strcpy(address.sun_path, tpp06_service::SOCKET);
  // No delayed command queue: any incomplete connect/send is abandoned.
  if (connect(service_fd_, reinterpret_cast<sockaddr *>(&address), sizeof(address)) != 0) {
    service_failure_("Linux relay service unreachable"); return false;
  }
  ucred peer{};
  socklen_t size = sizeof(peer);
  if (getsockopt(service_fd_, SOL_SOCKET, SO_PEERCRED, &peer, &size) != 0 ||
      size != sizeof(peer) || peer.uid != 0 || peer.pid <= 0) {
    service_failure_("Linux relay service peer rejected"); return false;
  }
  if (command && peer.pid != snapshot_pid_) {
    service_failure_("Linux relay service restarted; refresh required"); return false;
  }
  request_pid_ = peer.pid;
  if (send(service_fd_, packet, length, MSG_DONTWAIT | MSG_NOSIGNAL) != ssize_t(length)) {
    service_failure_("Linux relay request not sent; no retry"); return false;
  }
  command_pending_ = command;
  requested_at_ = now_ms_();
  return true;  // Request sent, NOT proof of a successful relay write.
}

bool RelayServiceClient::service_command(uint8_t channel, bool value) {
  if (channel >= 3 || !service_available()) return false;
  // A pending read may be cancelled, never a pending SET.
  service_close_();
  uint64_t now;
  if (!tpp06_service::monotonic_ms(now) ||
      now > std::numeric_limits<uint64_t>::max() - tpp06_service::COMMAND_WINDOW_MS) {
    service_failure_("Linux relay command clock unavailable"); return false;
  }
  char packet[64];
  const int size = std::snprintf(packet, sizeof(packet), "V2 SET %u %u %llu",
      unsigned(channel + 1), unsigned(value),
      static_cast<unsigned long long>(now + tpp06_service::COMMAND_WINDOW_MS));
  return service_request_(packet, size_t(size), true);
}

void RelayServiceClient::service_loop() {
  if (!service_started_ || service_stopped_) return;
  const uint32_t now = now_ms_();
  if (trusted_ && uint32_t(now - last_snapshot_) >= FRESH_MS) {
    trusted_ = false;
    service_report_("Linux relay state expired", true);
  }
  if (service_fd_ >= 0) {
    // Check the deadline before reading: never apply a late reply after the UI
    // was stalled. The relay may have changed; only a new STATUS can tell us.
    if (uint32_t(now - requested_at_) >= REPLY_MS) {
      service_failure_(command_pending_ ? "Relay command outcome unknown; no retry" : "Linux relay service timeout");
    } else {
      char packet[tpp06_service::MAX_REPLY];
      const ssize_t count = recv(service_fd_, packet, sizeof(packet), MSG_DONTWAIT | MSG_TRUNC);
      if (count == -1 && (errno == EAGAIN || errno == EWOULDBLOCK || errno == EINTR)) return;
      tpp06_service::Reply reply;
      if (count <= 0 || count > ssize_t(sizeof(packet)) ||
          !tpp06_service::parse_reply({packet, size_t(count)}, reply) ||
          (!command_pending_ && !reply.accepted)) {
        service_failure_("Linux relay protocol or connection error");
      } else {
        service_close_();
        snapshot_pid_ = request_pid_; last_snapshot_ = now;
        trusted_ = reply.available && !reply.fault;
        publishing_ = true;
        on_service_snapshot_(reply);
        publishing_ = false;
        std::string message(reply.diagnostic);
        if (reply.ownership_errno) message += " (errno=" + std::to_string(reply.ownership_errno) + ")";
        if (!reply.accepted) message = "Relay command rejected: " + message;
        service_report_(message, !trusted_ || !reply.accepted);
        last_poll_ = now;
        return;
      }
    }
  }
  // Only harmless STATUS is retried; no previous write is retained anywhere.
  if (service_fd_ < 0 && uint32_t(now - last_poll_) >= POLL_MS) {
    last_poll_ = now;
    service_request_("V2 STATUS", 9, false);
  }
}

void RelayServiceClient::service_shutdown() {
  service_stopped_ = true;
  service_failure_("Linux relay client stopped; service unchanged");
}
}  // namespace esphome::tpp06_local_relays
