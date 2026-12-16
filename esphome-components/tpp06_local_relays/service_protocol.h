#pragma once
// Shared by the daemon and the ESPHome client. No ESPHome dependency.
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <limits>
#include <string_view>
#include <time.h>

namespace tpp06_service {
inline constexpr const char *DIRECTORY = "/var/run/tpp06-relays";
inline constexpr const char *SOCKET = "/var/run/tpp06-relays/control.sock";
inline constexpr size_t MAX_REPLY = 384;
inline constexpr uint64_t COMMAND_WINDOW_MS = 500;
enum class Operation { INVALID, STATUS, SET };
struct Request {
  Operation operation;
  unsigned channel{0};
  bool value{false};
  uint64_t deadline_ms{0};  // Absolute Linux CLOCK_MONOTONIC, shared across processes.
};

inline bool monotonic_ms(uint64_t &value) {
  timespec ts{};
  if (clock_gettime(CLOCK_MONOTONIC, &ts) != 0 || ts.tv_sec < 0 || ts.tv_nsec < 0 ||
      ts.tv_nsec >= 1000000000) return false;
  if (uint64_t(ts.tv_sec) > (std::numeric_limits<uint64_t>::max() - 999) / 1000) return false;
  value = uint64_t(ts.tv_sec) * 1000 + ts.tv_nsec / 1000000;
  return true;
}

inline Request parse(std::string_view packet) {
  if (packet == "V2 STATUS") return {Operation::STATUS};
  if (packet.size() >= 12 && packet.size() <= 31 && packet.substr(0, 7) == "V2 SET " &&
      packet[7] >= '1' && packet[7] <= '3' && packet[8] == ' ' &&
      (packet[9] == '0' || packet[9] == '1') && packet[10] == ' ' && packet[11] != '0') {
    uint64_t deadline = 0;
    for (char c : packet.substr(11)) {
      if (c < '0' || c > '9' || deadline > (std::numeric_limits<uint64_t>::max() - (c - '0')) / 10)
        return {Operation::INVALID};
      deadline = deadline * 10 + c - '0';
    }
    return {Operation::SET, unsigned(packet[7] - '1'), packet[9] == '1', deadline};
  }
  return {Operation::INVALID};
}

inline bool command_in_window(const Request &request, uint64_t now_ms) {
  return request.operation == Operation::SET && request.deadline_ms > now_ms &&
         request.deadline_ms - now_ms <= COMMAND_WINDOW_MS;
}

struct Reply {
  bool accepted{}, available{}, fault{};
  bool states[3]{};
  int mute{-1}, ownership_errno{0};
  std::string_view diagnostic;
};

inline bool parse_reply(std::string_view packet, Reply &reply) {
  if (packet.size() > MAX_REPLY || packet.substr(0, 3) != "V2 ") return false;
  packet.remove_prefix(3);
  int fields[8]{};
  for (unsigned i = 0; i < 8; ++i) {
    const auto end = packet.find(' ');
    if (end == std::string_view::npos || end == 0 || end > 4) return false;
    const auto token = packet.substr(0, end);
    if (i == 6 && token == "-1") fields[i] = -1;
    else {
      if (token.size() > 1 && token[0] == '0') return false;
      for (char c : token) {
        if (c < '0' || c > '9') return false;
        fields[i] = fields[i] * 10 + c - '0';
      }
      if (fields[i] > (i == 7 ? 4095 : 1)) return false;
    }
    packet.remove_prefix(end + 1);
  }
  if (packet.empty() || packet.size() > 192 || (fields[1] && fields[2])) return false;
  for (unsigned char c : packet) if (c < 32 || c > 126) return false;
  reply = {bool(fields[0]), bool(fields[1]), bool(fields[2]),
           {bool(fields[3]), bool(fields[4]), bool(fields[5])}, fields[6], fields[7], packet};
  return true;
}

inline int format_reply(char *out, size_t size, const Reply &reply) {
  if (reply.diagnostic.empty() || reply.diagnostic.size() > 192) return -1;
  for (unsigned char c : reply.diagnostic) if (c < 32 || c > 126) return -1;
  const int count = std::snprintf(out, size, "V2 %d %d %d %d %d %d %d %d %.*s",
      reply.accepted, reply.available, reply.fault, reply.states[0], reply.states[1], reply.states[2],
      reply.mute, reply.ownership_errno, int(reply.diagnostic.size()), reply.diagnostic.data());
  if (count <= 0 || size_t(count) >= size) return -1;
  Reply checked;
  return parse_reply({out, size_t(count)}, checked) ? count : -1;
}
}  // namespace tpp06_service
