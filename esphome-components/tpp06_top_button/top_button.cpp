#include "top_button.h"
#ifdef USE_HOST
#include "esphome/core/hal.h"
#include "esphome/core/log.h"
#include <cerrno>
#include <fcntl.h>
#include <linux/input.h>
#include <sys/ioctl.h>
#include <sys/stat.h>
#include <unistd.h>

namespace esphome::tpp06_top_button {
static const char *const TAG = "tpp06_top_button";
static constexpr size_t SW_BYTES = (SW_MAX + 8) / 8;
static bool mute_bit(const unsigned char *bits) {
  return (bits[SW_MUTE_DEVICE / 8] & (1U << (SW_MUTE_DEVICE % 8))) != 0;
}

void TopButton::close_() {
  if (fd_ >= 0) ::close(fd_);
  fd_ = -1;
  dropped_ = false;
  edge_.reset();
  last_attempt_ = millis();
  status_set_warning();
}

bool TopButton::baseline_() {
  unsigned char state[SW_BYTES]{};
  if (ioctl(fd_, EVIOCGSW(sizeof(state)), state) < 0) return false;
  edge_.baseline(mute_bit(state));
  return true;
}

bool TopButton::open_() {
  last_attempt_ = millis();
  // Each evdev open gets its own queue: do not grab, write or steal relay keys.
  fd_ = ::open(input_device_.c_str(), O_RDONLY | O_NONBLOCK | O_CLOEXEC | O_NOFOLLOW);
  if (fd_ < 0) { status_set_warning(); return false; }
  struct stat st{};
  unsigned char supported[SW_BYTES]{};
  if (fstat(fd_, &st) != 0 || !S_ISCHR(st.st_mode) ||
      ioctl(fd_, EVIOCGBIT(EV_SW, sizeof(supported)), supported) < 0 || !mute_bit(supported)) {
    close_(); return false;
  }
  // Empty startup events before sampling state. A held key is not a new press.
  input_event events[32];
  bool drained = false;
  for (unsigned batch = 0; batch < 8; ++batch) {
    const auto size = ::read(fd_, events, sizeof(events));
    if (size < 0 && (errno == EAGAIN || errno == EWOULDBLOCK)) { drained = true; break; }
    if (size <= 0 || size % sizeof(input_event) != 0) break;
  }
  if (!drained || !baseline_()) { close_(); return false; }
  status_clear_warning();
  ESP_LOGI(TAG, "Upper switch observer ready (read-only)");
  return true;
}

void TopButton::setup() { open_(); }
void TopButton::on_shutdown() { close_(); }

void TopButton::loop() {
  if (fd_ < 0) {
    if (uint32_t(millis() - last_attempt_) >= 5000) open_();
    return;
  }
  // Bound work per loop so input bursts cannot starve the UI/API.
  for (unsigned n = 0; n < 64; ++n) {
    input_event event{};
    const auto size = ::read(fd_, &event, sizeof(event));
    if (size < 0 && (errno == EAGAIN || errno == EWOULDBLOCK)) return;
    if (size < 0 && errno == EINTR) continue;
    if (size != sizeof(event)) { close_(); return; }
    if (event.type == EV_SYN && event.code == SYN_DROPPED) {
      dropped_ = true; edge_.reset(); continue;
    }
    if (dropped_) {
      if (event.type == EV_SYN && event.code == SYN_REPORT) {
        if (!baseline_()) { close_(); return; }
        dropped_ = false;
      }
      continue;
    }
    if (event.type == EV_SW && event.code == SW_MUTE_DEVICE) {
      // Use event time, not processing time, for presses queued in one loop.
      const uint32_t time_ms = uint64_t(event.input_event_sec) * 1000 + event.input_event_usec / 1000;
      if (edge_.event(event.value, time_ms)) press_.call();
    }
  }
}
}  // namespace esphome::tpp06_top_button
#endif
