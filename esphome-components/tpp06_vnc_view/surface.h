#pragma once
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include "damage.h"

namespace esphome::tpp06_vnc_view {
class Surface {
 public:
  static constexpr int WIDTH = 320;
  static constexpr int HEIGHT = 424;
  static constexpr size_t BYTES = WIDTH * HEIGHT * 2;
  ~Surface() { std::free(data_); }
  Surface() = default;
  Surface(const Surface &) = delete;
  Surface &operator=(const Surface &) = delete;
  bool allocate() {
    if (!data_) data_ = static_cast<uint8_t *>(std::calloc(1, BYTES));
    return data_ != nullptr;
  }
  // Opening the overlay itself invalidates it. No stale damage crosses sessions.
  void clear() { if (data_) std::memset(data_, 0, BYTES); damage_.clear(); }
  uint8_t *data() { return data_; }
  bool has_damage() const { return !damage_.empty(); }
  Damage::Batch take_damage() { return damage_.take(); }
  // Return acceptance, not difference: an all-black first frame is still valid.
  bool pixel(int x, int y, uint16_t value) {
    if (!data_ || x < 0 || x >= WIDTH || y < 0 || y >= HEIGHT) return false;
    size_t i = (size_t(y) * WIDTH + x) * 2;
    const uint8_t lo = value & 255, hi = value >> 8;
    if (data_[i] != lo || data_[i + 1] != hi) {
      data_[i] = lo;
      data_[i + 1] = hi;
      damage_.mark(x, y, x, y);
    }
    return true;
  }
  bool block(int x, int y, int w, int h, const uint8_t *src, bool big_endian,
             int x_offset, int y_offset, int pad) {
    // Reject malformed geometry before pointer arithmetic. VNC clips valid rectangles.
    if (!data_ || !src || x < 0 || y < 0 || w <= 0 || h <= 0 ||
        x >= WIDTH || y >= HEIGHT || w > WIDTH - x || h > HEIGHT - y ||
        x_offset < 0 || y_offset < 0 || pad < 0 ||
        x_offset > 65535 || y_offset > 65535 || pad > 65535) return false;
    size_t stride = size_t(x_offset) + w + pad;
    src += (size_t(y_offset) * stride + x_offset) * 2;
    for (int row = 0; row < h; ++row) {
      uint8_t *out = data_ + (size_t(y + row) * WIDTH + x) * 2;
      int first = w, last = -1;
      if (!big_endian) {
        if (std::memcmp(out, src, size_t(w) * 2) != 0) {
          first = 0; last = w - 1;
          while (out[first * 2] == src[first * 2] && out[first * 2 + 1] == src[first * 2 + 1]) ++first;
          while (out[last * 2] == src[last * 2] && out[last * 2 + 1] == src[last * 2 + 1]) --last;
          std::memcpy(out + first * 2, src + first * 2, size_t(last - first + 1) * 2);
        }
      } else for (int col = 0; col < w; ++col) {
        if (out[col * 2] != src[col * 2 + 1] || out[col * 2 + 1] != src[col * 2]) {
          if (first == w) first = col;
          last = col;
          out[col * 2] = src[col * 2 + 1];
          out[col * 2 + 1] = src[col * 2];
        }
      }
      if (last >= first) damage_.mark(x + first, y + row, x + last, y + row);
      src += stride * 2;
    }
    return true;
  }
 private:
  uint8_t *data_{nullptr};
  Damage damage_;
};
}  // namespace esphome::tpp06_vnc_view
